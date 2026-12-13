"""Sigue lo que suena: detecta silencios/cambios de pista y decide cuándo reconocer."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import asdict
from pathlib import Path

from .audio import LineIn
from .lookup import Album, AlbumLookup, Recognition, Recognizer, normalize

log = logging.getLogger("tracker")

SAMPLE_SECONDS = 12.0      # muestra máxima que se manda a Shazam (su ventana es de 12 s)
FAST_STEPS = (4.0, 7.0, 11.0)  # primeros intentos: s de música nueva acumulada
LOUD_HOLD = 0.3            # s por encima del umbral para considerar "suena"
QUIET_HOLD = 0.5           # s por debajo del umbral para considerar "silencio"
TRACK_GAP = 0.8            # silencio mínimo que puede ser un cambio de pista
PAUSE_AFTER = 4.0          # silencio que ya cuenta como pausa / disco parado
VERIFY_EVERY = 90.0        # re-confirmar la canción cada X s
RETRY_AFTER = (15.0, 30.0, 60.0)  # reintentos si no se reconoce
HISTORY_MAX = 200          # canciones que se guardan en el historial
PLAYING = ("sonando", "reconociendo")


def listen_needed(duration: float | None) -> float | None:
    """Segundos de escucha para que una canción cuente (regla de ListenBrainz/Last.fm):
    la mitad de la canción o 4 minutos, lo que llegue antes. Las de 30 s o menos no cuentan."""
    if duration is not None and duration <= 30:
        return None
    return min(240.0, duration / 2) if duration else 240.0


class Tracker:
    def __init__(self, audio: LineIn, threshold_db: float, cache_dir: Path) -> None:
        self.audio = audio
        self.threshold_db = threshold_db
        self.recognizer = Recognizer()
        self.albums = AlbumLookup(cache_dir / "musicbrainz.json")

        # Detección de señal
        self._loud = False
        self._above_since: float | None = None
        self._below_since: float | None = None
        self._segment_start: float | None = None  # inicio del audio continuo actual
        self._silence_start: float | None = None

        # Estado de reconocimiento
        self._need_recognition = True
        self._recognizing = False
        self._last_attempt = 0.0
        self._fails = 0
        self._fast_attempts = 0  # intentos rápidos hechos en el tramo actual
        self.last_error: str | None = None
        self.play_id = 0         # cambia cada vez que empieza otra canción

        # Lo que suena
        self.track: Recognition | None = None
        self.album: Album | None = None
        self.track_index: int | None = None  # índice en album.tracks
        self.confirmed = False                # False = deducido (siguiente pista)
        self._pos_base = 0.0                  # posición en la canción en _pos_time
        self._pos_time: float | None = None
        self._frozen = False                  # en pausa: la posición no avanza
        self._history_file = cache_dir / "history.json"
        # Escucha de la canción actual: cuenta (historial y ListenBrainz) al pasar listen_needed().
        self._listen_play = 0
        self._listened = 0.0
        self._listen_started = 0.0   # hora real en que empezó la canción
        self._last_tick: float | None = None
        self.counted_play_id: int | None = None
        self.history: list[dict] = self._load_history()

    # ------------------------------------------------------------- historial
    def _load_history(self) -> list[dict]:
        try:
            data = json.loads(self._history_file.read_text(encoding="utf-8"))
            return [h for h in data if isinstance(h, dict) and "title" in h][:HISTORY_MAX]
        except FileNotFoundError:
            return []
        except Exception as exc:  # archivo dañado: empezamos de cero sin romper la app
            log.warning("No pude leer el historial: %s", exc)
            return []

    def _save_history(self) -> None:
        try:
            self._history_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._history_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.history, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._history_file)
        except Exception as exc:
            log.warning("No pude guardar el historial: %s", exc)

    def _count_listen(self, now: float) -> None:
        dt = now - self._last_tick if self._last_tick else 0.0
        self._last_tick = now
        if not self.track:
            return
        if self.play_id != self._listen_play:
            self._listen_play, self._listened = self.play_id, 0.0
            self._listen_started = time.time() - (self._now_position(now) or 0.0)
        if self.status() in PLAYING:
            self._listened += min(dt, 1.0)
        if self.counted_play_id == self.play_id:
            return
        # Solo canciones confirmadas por Shazam o deducidas de la lista del disco.
        if not (self.confirmed or self.track_index is not None):
            return
        needed = listen_needed(self._duration())
        if needed is None or self._listened < needed:
            return
        self.counted_play_id = self.play_id
        t = self.track
        self.history.insert(0, {"title": t.title, "artist": t.artist, "album": t.album,
                                "cover": t.cover, "at": self._listen_started})
        del self.history[HISTORY_MAX:]
        self._save_history()
        log.info("Escuchada: %s - %s (%.0f s)", t.artist, t.title, self._listened)

    def clear_history(self) -> None:
        self.history.clear()
        self._save_history()
        log.info("Historial borrado")

    # ------------------------------------------------------------------ util
    def _now_position(self, now: float | None = None) -> float | None:
        if self._pos_time is None:
            return None
        if self._frozen:
            return self._pos_base
        now = now or time.monotonic()
        return self._pos_base + (now - self._pos_time)

    def _set_position(self, seconds: float, at: float) -> None:
        self._pos_base, self._pos_time = max(0.0, seconds), at
        self._frozen = False

    def _duration(self) -> float | None:
        if self.album and self.track_index is not None:
            return self.album.tracks[self.track_index].duration
        return None

    def status(self) -> str:
        if self.audio.level_db() <= -119:
            return "sin_señal"
        if self._recognizing:
            return "reconociendo"
        if self._loud:
            return "sonando"
        if self.track is None or self._silence_start is None:
            return "esperando"
        if self._below_since and time.monotonic() - self._below_since >= PAUSE_AFTER:
            return "pausa"
        return "sonando"  # silencio corto entre pistas

    # ------------------------------------------------------------- bucle
    async def run(self) -> None:
        log.info("Escuchando '%s' a %d Hz (umbral %.0f dB)",
                 self.audio.device_name, self.audio.samplerate, self.threshold_db)
        while True:
            await asyncio.sleep(0.1)
            try:
                now = time.monotonic()
                self._tick(now)
                self._count_listen(now)
            except Exception:  # el bucle no debe morir nunca
                log.exception("Error en el bucle")

    def _tick(self, now: float) -> None:
        level = self.audio.level_db()
        above = level > self.threshold_db

        # --- histéresis sonando / silencio
        if above:
            self._below_since = None
            self._above_since = self._above_since or now
            if not self._loud and now - self._above_since >= LOUD_HOLD:
                self._on_music_start(now, self._above_since)
        else:
            self._above_since = None
            self._below_since = self._below_since or now
            if self._loud and now - self._below_since >= QUIET_HOLD:
                self._loud = False
                self._silence_start = self._below_since

        if not self._loud:
            paused = self._below_since is not None and now - self._below_since >= PAUSE_AFTER
            if paused and self._pos_time is not None and not self._frozen:
                # Congelamos la barra en el punto donde empezó el silencio.
                self._pos_base = self._now_position(self._below_since) or 0.0
                self._frozen = True
            return

        # --- pista sin pausa (discos "gapless"): pasó la duración esperada
        dur = self._duration()
        pos = self._now_position(now)
        if dur and pos is not None and pos > dur + 2.0:
            boundary = now - (pos - dur)
            self._advance_to_next(boundary)
            self._segment_start = boundary  # reconocer solo audio de la pista nueva
            self._request_recognition()

        # --- ¿toca reconocer?
        if self._recognizing:
            return
        continuous = now - (self._segment_start or now)
        since_attempt = now - self._last_attempt
        sample = min(continuous, SAMPLE_SECONDS)
        if self._need_recognition:
            if self._fast_attempts < len(FAST_STEPS):
                # Intentos rápidos con lo que haya: a los 4, 7 y 11 s.
                if continuous >= FAST_STEPS[self._fast_attempts]:
                    self._fast_attempts += 1
                    self._start_recognition(now, sample)
            else:
                slow = max(0, self._fails - len(FAST_STEPS))
                retry = RETRY_AFTER[min(slow, len(RETRY_AFTER) - 1)]
                if since_attempt >= retry and continuous >= SAMPLE_SECONDS:
                    self._start_recognition(now, SAMPLE_SECONDS)
        elif self.confirmed and since_attempt >= VERIFY_EVERY and continuous >= SAMPLE_SECONDS:
            self._start_recognition(now, SAMPLE_SECONDS)

    def _request_recognition(self) -> None:
        """Pide reconocer el tramo nuevo, empezando por los intentos rápidos."""
        self._need_recognition = True
        self._fast_attempts = 0
        self._fails = 0

    def _on_music_start(self, now: float, started: float) -> None:
        silence = self._silence_start
        gap = (started - silence) if silence else None
        self._loud = True
        self._segment_start = started

        if gap is None:  # primera vez que suena algo
            self._request_recognition()
            return
        if gap >= PAUSE_AFTER:
            # Vuelve tras una pausa larga: puede ser otro disco u otra pista.
            self._request_recognition()
            if self._pos_time is not None and self._frozen:
                # Reanudamos desde donde se congeló.
                self._pos_time, self._frozen = started, False
            return
        if gap >= TRACK_GAP:
            dur, pos = self._duration(), self._now_position(started)
            if dur and pos is not None and pos >= dur - 15:
                # Silencio cerca del final de la canción: casi seguro es la siguiente.
                self._advance_to_next(started)
            # Si no, puede ser un pasaje suave o que saltaste de pista: confirmamos.
            self._request_recognition()

    def _advance_to_next(self, at: float) -> None:
        if not self.album or self.track_index is None:
            self._pos_time = None
            return
        nxt = self.track_index + 1
        if nxt >= len(self.album.tracks):
            self._pos_time = None
            return
        t = self.album.tracks[nxt]
        self.track_index = nxt
        self.confirmed = False
        self.track = Recognition(
            title=t.title, artist=self.album.artist, album=self.album.title,
            year=self.album.year, cover=(self.track.cover if self.track else None) or self.album.cover,
            offset=None,
        )
        self._set_position(0.0, at)
        self.play_id += 1
        log.info("Siguiente pista (deducida): %d. %s", t.number, t.title)

    # ------------------------------------------------------- reconocimiento
    def _start_recognition(self, now: float, seconds: float) -> None:
        self._recognizing = True
        self._last_attempt = now
        wav = self.audio.last_seconds_wav(seconds)
        sample_start = time.monotonic() - seconds
        log.info("Reconociendo con %.1f s de audio", seconds)
        asyncio.create_task(self._recognize(wav, sample_start))

    async def _recognize(self, wav: bytes, sample_start: float) -> None:
        try:
            rec = await self.recognizer.recognize(wav)
            if rec is None:
                self._fails += 1
                log.info("Sin coincidencia (intento %d)", self._fails)
                return
            self._fails = 0
            self._need_recognition = False
            self.last_error = None
            await self._apply(rec, sample_start)
        except Exception as exc:
            self._fails += 1
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("Error reconociendo: %s", self.last_error)
        finally:
            self._recognizing = False

    async def _apply(self, rec: Recognition, sample_start: float) -> None:
        same = (
            self.track is not None
            and normalize(self.track.title) == normalize(rec.title)
            and normalize(self.track.artist) == normalize(rec.artist)
        )
        if rec.offset is not None:
            self._set_position(rec.offset, sample_start)
        elif not same:
            self._set_position(0.0, sample_start)  # sin dato: suponemos que empezó con la muestra

        if not same:
            self.play_id += 1
            log.info("Reconocido: %s - %s (%s)", rec.artist, rec.title, rec.album)
        elif self.track and not rec.cover:
            rec.cover = self.track.cover
        self.track = rec
        self.confirmed = True

        # ¿Sigue siendo el mismo disco? Si no, buscamos la lista sin bloquear el reconocimiento.
        self.track_index = self._index_in_album(self.album, rec)
        if self.track_index is None:
            asyncio.create_task(self._load_album(rec))
        else:
            self._use_album_spelling()

    async def _load_album(self, rec: Recognition) -> None:
        try:
            album = await self.albums.find(rec)
        except Exception as exc:
            log.warning("MusicBrainz falló: %s", exc)
            return
        if not self.track or normalize(self.track.title) != normalize(rec.title):
            return  # mientras tanto cambió la canción
        self.album = album
        self.track_index = self._index_in_album(album, rec)
        if album:
            log.info("Disco: %s - %s (%d pistas)", album.artist, album.title, len(album.tracks))
        self._use_album_spelling()

    def _use_album_spelling(self) -> None:
        """Usa los títulos de MusicBrainz, que están revisados a mano: los de Shazam a veces
        traen faltas (p. ej. "Movímiento"). Solo si la canción está en la lista del disco."""
        if not (self.track and self.album and self.track_index is not None):
            return
        t, album = self.track, self.album
        old_title = t.title
        t.title = album.tracks[self.track_index].title
        t.album = album.title
        if normalize(album.artist) == normalize(t.artist):
            t.artist = album.artist
        # Si ya contaba como escuchada, corregimos también su entrada en el historial.
        for h in self.history[:1] if self.counted_play_id == self.play_id else []:
            if normalize(h["title"]) == normalize(old_title):
                h.update(title=t.title, artist=t.artist, album=t.album)
                self._save_history()
                break

    @staticmethod
    def _index_in_album(album: Album | None, rec: Recognition) -> int | None:
        if not album:
            return None
        wanted = normalize(rec.title)
        for i, t in enumerate(album.tracks):
            if normalize(t.title) == wanted:
                return i
        return None

    # ------------------------------------------------------------- estado
    def snapshot(self) -> dict:
        now = time.monotonic()
        pos = self._now_position(now)
        dur = self._duration()
        if pos is not None and dur:
            pos = min(pos, dur)
        playing = self._loud
        return {
            "status": self.status(),
            "level_db": round(self.audio.level_db(), 1),
            "threshold_db": self.threshold_db,
            "device": self.audio.device_name,
            "track": asdict(self.track) if self.track else None,
            "confirmed": self.confirmed,
            "play_id": self.play_id,
            "counted": self.counted_play_id == self.play_id,  # ya cuenta como escuchada
            "listen_started": self._listen_started,
            "position": round(pos, 2) if pos is not None else None,
            "duration": dur,
            "advancing": playing and pos is not None and not self._frozen,
            "album": asdict(self.album) if self.album else None,
            "track_index": self.track_index,
            "history": self.history,
            "error": self.last_error,
        }

    async def close(self) -> None:
        await self.recognizer.close()
        await self.albums.close()
