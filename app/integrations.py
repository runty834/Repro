"""Extras que reaccionan a lo que suena: panel multimedia de Windows, ListenBrainz y letras."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

import aiohttp

from . import APP_NAME, APP_VERSION
from .config import Config
from .lookup import normalize
from .lyrics import Lyrics
from .tracker import Tracker

log = logging.getLogger("extras")

PLAYING_STATES = ("sonando", "reconociendo")


# ---------------------------------------------------------------------------
# Panel multimedia de Windows (SMTC)
# ---------------------------------------------------------------------------
class MediaPanel:
    """Publica la canción en el panel que sale al subir/bajar el volumen."""

    def __init__(self) -> None:
        self.ok = False
        try:
            from winrt.windows.foundation import Uri
            from winrt.windows.media import (
                MediaPlaybackStatus,
                MediaPlaybackType,
                SystemMediaTransportControlsTimelineProperties,
            )
            from winrt.windows.media.playback import MediaPlayer
            from winrt.windows.storage.streams import RandomAccessStreamReference
        except Exception as exc:  # p. ej. fuera de Windows
            log.warning("Panel multimedia no disponible: %s", exc)
            return
        self._Uri, self._Status, self._Type = Uri, MediaPlaybackStatus, MediaPlaybackType
        self._Timeline, self._StreamRef = SystemMediaTransportControlsTimelineProperties, RandomAccessStreamReference
        self._player = MediaPlayer()  # hay que mantenerlo vivo
        self._player.command_manager.is_enabled = False
        self._smtc = self._player.system_media_transport_controls
        self._smtc.is_play_enabled = True
        self._smtc.is_pause_enabled = True
        self._smtc.is_enabled = False
        self._last_key = None
        self._last_status = None
        self._last_timeline = 0.0
        self.ok = True

    def update(self, s: dict) -> None:
        if not self.ok:
            return
        t = s["track"]
        if not t or s["status"] in ("esperando", "sin_señal"):
            if self._smtc.is_enabled:
                self._smtc.is_enabled = False
                self._last_key = self._last_status = None
            return

        key = (t["title"], t["artist"], t.get("album"), t.get("cover"))
        if key != self._last_key:
            self._last_key = key
            u = self._smtc.display_updater
            u.type = self._Type.MUSIC
            u.music_properties.title = t["title"]
            u.music_properties.artist = t["artist"]
            u.music_properties.album_title = t.get("album") or ""
            cover = t.get("cover") or (s["album"] or {}).get("cover")
            u.thumbnail = self._StreamRef.create_from_uri(self._Uri(cover)) if cover else None
            u.update()
            self._smtc.is_enabled = True
            self._last_timeline = 0.0

        status = self._Status.PLAYING if s["status"] in PLAYING_STATES else self._Status.PAUSED
        if status != self._last_status:
            self._smtc.playback_status = status
            self._last_status = status
            self._last_timeline = 0.0

        now = time.monotonic()
        if s["duration"] and s["position"] is not None and now - self._last_timeline > 5:
            self._last_timeline = now
            tl = self._Timeline()
            tl.start_time = tl.min_seek_time = timedelta(0)
            tl.end_time = tl.max_seek_time = timedelta(seconds=s["duration"])
            tl.position = timedelta(seconds=min(s["position"], s["duration"]))
            self._smtc.update_timeline_properties(tl)

    def close(self) -> None:
        if self.ok:
            self._smtc.is_enabled = False


# ---------------------------------------------------------------------------
# ListenBrainz
# ---------------------------------------------------------------------------
class ListenBrainz:
    """Registra lo que escuchas en ListenBrainz con las reglas habituales:
    la canción dura más de 30 s y la escuchaste la mitad o 4 minutos."""

    API = "https://api.listenbrainz.org/1"
    TOKEN_PAGE = "https://listenbrainz.org/settings/"

    def __init__(self, config: Config) -> None:
        self.config = config
        self.cfg = config.section("listenbrainz")
        self._session: aiohttp.ClientSession | None = None
        self.last_error: str | None = None
        self.last_listen: dict | None = None
        # Estado de la canción actual
        self._play_id = None
        self._meta: dict | None = None
        self._now_playing_sent = False
        self._submitted = False

    # -- conexión -----------------------------------------------------------
    @property
    def connected(self) -> bool:
        return bool(self.cfg.get("token") and self.cfg.get("username"))

    def status(self) -> dict:
        return {
            "connected": self.connected,
            "username": self.cfg.get("username"),
            "enabled": self.cfg.get("enabled", True),
            "last_listen": self.last_listen,
            "error": self.last_error,
        }

    async def _request(self, method: str, path: str, token: str, payload: dict | None = None) -> dict:
        if self._session is None:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        headers = {"Authorization": f"Token {token}"}
        async with self._session.request(method, f"{self.API}/{path}", headers=headers, json=payload) as r:
            data = await r.json(content_type=None)
            if r.status >= 400:
                raise RuntimeError(data.get("error") or f"HTTP {r.status}")
            return data

    async def connect(self, token: str) -> None:
        token = token.strip()
        if not token:
            raise RuntimeError("missing_token")  # la interfaz lo traduce
        data = await self._request("GET", "validate-token", token)
        if not data.get("valid"):
            raise RuntimeError("invalid_token")
        self.cfg.update(token=token, username=data.get("user_name"), enabled=True)
        self.config.save()
        self.last_error = None

    def disconnect(self) -> None:
        self.cfg.pop("token", None)
        self.cfg.pop("username", None)
        self.config.save()

    def set_enabled(self, enabled: bool) -> None:
        self.cfg["enabled"] = enabled
        self.config.save()

    # -- seguimiento ----------------------------------------------------------
    async def update(self, s: dict, dt: float) -> None:
        t = s["track"]
        if not t:
            return
        if s["play_id"] != self._play_id:
            self._play_id = s["play_id"]
            self._now_playing_sent = self._submitted = False
        self._meta = self._metadata(s)

        if not (self.connected and self.cfg.get("enabled", True)):
            return
        # Solo con canciones confirmadas por Shazam o deducidas de la lista del disco.
        if not (s["confirmed"] or s["track_index"] is not None):
            return
        if not self._now_playing_sent and s["status"] in PLAYING_STATES:
            self._now_playing_sent = True
            await self._submit("playing_now", {"track_metadata": self._meta})

        # La regla (mitad o 4 min) la aplica el tracker: la misma decide el historial.
        if not self._submitted and s["counted"]:
            self._submitted = True
            listen = {"listened_at": int(s["listen_started"]), "track_metadata": self._meta}
            if await self._submit("single", listen):
                self.last_listen = {"title": t["title"], "artist": t["artist"], "at": time.time()}
                log.info("ListenBrainz: registrado %s - %s", t["artist"], t["title"])

    @staticmethod
    def _metadata(s: dict) -> dict:
        t, album = s["track"], s["album"]
        info = {"media_player": "CD", "submission_client": APP_NAME,
                "submission_client_version": APP_VERSION}
        if s["duration"]:
            info["duration_ms"] = int(s["duration"] * 1000)
        if album and album.get("mbid"):
            info["release_mbid"] = album["mbid"]
            if s["track_index"] is not None:
                info["tracknumber"] = album["tracks"][s["track_index"]]["number"]
        meta = {"artist_name": t["artist"], "track_name": t["title"], "additional_info": info}
        release = (album or {}).get("title") or t.get("album")
        if release:
            meta["release_name"] = release
        return meta

    async def _submit(self, listen_type: str, listen: dict) -> bool:
        try:
            await self._request("POST", "submit-listens", self.cfg["token"],
                                {"listen_type": listen_type, "payload": [listen]})
            self.last_error = None
            return True
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("ListenBrainz: %s", self.last_error)
            return False

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()


# ---------------------------------------------------------------------------
# Orquestador
# ---------------------------------------------------------------------------
class Extras:
    def __init__(self, tracker: Tracker, config: Config) -> None:
        self.tracker = tracker
        self.panel = MediaPanel()
        self.listenbrainz = ListenBrainz(config)
        self.lyrics_client = Lyrics()
        self.lyrics: dict | None = None
        self._lyrics_for: tuple | None = None
        self._lyrics_task: asyncio.Task | None = None

    async def run(self) -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(1.0)
            now = time.monotonic()
            dt, last = now - last, now
            s = self.tracker.snapshot()
            try:
                self.panel.update(s)
            except Exception:
                log.exception("Panel multimedia")
            try:
                await self.listenbrainz.update(s, dt)
            except Exception:
                log.exception("ListenBrainz")
            self._maybe_fetch_lyrics(s)

    def _maybe_fetch_lyrics(self, s: dict) -> None:
        t = s["track"]
        if not t:
            return
        # Esperamos a tener la duración (de MusicBrainz) para afinar, salvo que no llegue.
        key = (t["title"], t["artist"])
        if self._lyrics_for and tuple(map(normalize, key)) == tuple(map(normalize, self._lyrics_for)):
            return  # misma canción (quizá solo cambió la ortografía del título)
        self._lyrics_for = key
        self.lyrics = {"for": list(key), "loading": True}
        if self._lyrics_task:
            self._lyrics_task.cancel()
        self._lyrics_task = asyncio.create_task(
            self._fetch_lyrics(key, t.get("album"), s["duration"])
        )

    async def _fetch_lyrics(self, key: tuple, album: str | None, duration: float | None) -> None:
        try:
            if duration is None:
                await asyncio.sleep(3)  # da tiempo a que llegue la lista del disco
                tr = self.tracker.track
                if tr and (normalize(tr.title), normalize(tr.artist)) == tuple(map(normalize, key)):
                    duration = self.tracker.snapshot()["duration"]
            found = await self.lyrics_client.find(key[0], key[1], album, duration)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Letras: %s", exc)
            found = None
        if self._lyrics_for == key:
            self.lyrics = {"for": list(key), "loading": False, **(found or {"synced": None, "plain": None})}

    def snapshot(self) -> dict:
        return {"lyrics": self.lyrics, "listenbrainz": self.listenbrainz.status()}

    async def close(self) -> None:
        self.panel.close()
        await self.lyrics_client.close()
        await self.listenbrainz.close()
