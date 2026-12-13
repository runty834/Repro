"""Reconocimiento con Shazam y búsqueda del álbum completo en MusicBrainz."""

from __future__ import annotations

import asyncio
import json
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

import aiohttp
from shazamio import Shazam

from . import USER_AGENT  # MusicBrainz y LRCLIB piden identificar la app

# MusicBrainz pide un User-Agent que identifique la app (sin datos personales).
MB_API = "https://musicbrainz.org/ws/2"


@dataclass
class Recognition:
    title: str
    artist: str
    album: str | None
    year: str | None
    cover: str | None
    offset: float | None  # segundo de la canción donde empieza la muestra
    shazam_url: str | None = None


@dataclass
class AlbumTrack:
    number: int
    title: str
    duration: float | None  # segundos


@dataclass
class Album:
    title: str
    artist: str
    year: str | None
    mbid: str | None
    cover: str | None
    tracks: list[AlbumTrack] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Utilidades de texto
# ---------------------------------------------------------------------------
def normalize(text: str) -> str:
    """Minúsculas, sin acentos, sin paréntesis ni sufijos tipo "- Remastered"."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower()
    text = re.sub(r"[\(\[].*?[\)\]]", " ", text)
    text = re.sub(r"\s-\s.*(remaster|version|edit|mix|live|mono|stereo).*$", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


def clean_album_name(name: str) -> str:
    return re.sub(r"\s-\s(Single|EP)$", "", name).strip()


def hd_cover(url: str | None, size: int = 2000) -> str | None:
    """Pide la carátula en alta resolución.

    Las de Shazam vienen de mzstatic (Apple) con el tamaño en la URL ("400x400cc.jpg");
    Apple sirve hasta el tamaño original (normalmente 1400–3000 px).
    """
    if url and "mzstatic.com" in url:
        return re.sub(r"/\d+x\d+[a-z]*(-\d+)?\.(jpg|png|webp)$", f"/{size}x{size}bb.jpg", url)
    return url


def _lucene(text: str) -> str:
    return re.sub(r'[+\-!(){}\[\]^"~*?:\\/]|&&|\|\|', " ", text).strip()


# ---------------------------------------------------------------------------
# Shazam
# ---------------------------------------------------------------------------
class Recognizer:
    def __init__(self) -> None:
        # En inglés las claves de metadatos son estables ("Album", "Released").
        self._shazam = Shazam(language="en-US", endpoint_country="ES")

    async def recognize(self, wav: bytes) -> Recognition | None:
        # El CD suena a velocidad exacta: rechazar coincidencias desfasadas evita
        # la mayoría de respuestas equivocadas.
        res = await self._shazam.recognize(wav, max_skew=1e-3)
        track = res.get("track")
        if not track:
            return None
        matches = res.get("matches") or []
        offset = matches[0].get("offset") if matches else None

        album = year = None
        for section in track.get("sections") or []:
            for meta in section.get("metadata") or []:
                key = (meta.get("title") or "").lower()
                if key in ("album", "álbum"):
                    album = meta.get("text")
                elif key in ("released", "lanzamiento", "publicado"):
                    year = meta.get("text")
        images = track.get("images") or {}
        return Recognition(
            title=track.get("title", "?"),
            artist=track.get("subtitle", "?"),
            album=album,
            year=year,
            cover=hd_cover(images.get("coverarthq") or images.get("coverart")),
            offset=float(offset) if offset is not None else None,
            shazam_url=track.get("url"),
        )

    async def close(self) -> None:
        await self._shazam.close()


# ---------------------------------------------------------------------------
# MusicBrainz
# ---------------------------------------------------------------------------
class AlbumLookup:
    """Busca la lista de canciones del disco y la guarda en caché en disco."""

    def __init__(self, cache_file: Path) -> None:
        self._cache_file = cache_file
        self._cache: dict[str, dict | None] = {}
        if cache_file.exists():
            try:
                self._cache = json.loads(cache_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._cache = {}
        self._session: aiohttp.ClientSession | None = None
        self._last_request = 0.0

    async def _get(self, path: str, params: dict) -> dict:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=15),
            )
        # MusicBrainz responde 503 a menudo cuando está saturado: reintentamos con calma.
        attempts = 7
        for attempt in range(attempts):
            # Límite de MusicBrainz: 1 petición por segundo.
            wait = 1.1 - (time.monotonic() - self._last_request)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request = time.monotonic()
            async with self._session.get(f"{MB_API}/{path}", params={**params, "fmt": "json"}) as r:
                if r.status == 503 and attempt < attempts - 1:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                r.raise_for_status()
                return await r.json()
        raise RuntimeError("MusicBrainz no respondió")

    async def find(self, rec: Recognition) -> Album | None:
        if not rec.album:
            return None
        album_name = clean_album_name(rec.album)
        key = f"{normalize(rec.artist)}|{normalize(album_name)}|{normalize(rec.title)}"
        if key in self._cache:
            data = self._cache[key]
            return _album_from_dict(data) if data else None

        album = await self._search(rec, album_name)
        self._cache[key] = asdict(album) if album else None
        self._cache_file.parent.mkdir(parents=True, exist_ok=True)
        self._cache_file.write_text(json.dumps(self._cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return album

    async def _search(self, rec: Recognition, album_name: str) -> Album | None:
        query = f'release:"{_lucene(album_name)}" AND artist:"{_lucene(rec.artist)}"'
        data = await self._get("release", {"query": query, "limit": 10})
        releases = [r for r in data.get("releases", []) if int(r.get("score", 0)) >= 80]
        if not releases:
            return None

        # Preferimos ediciones en CD: es lo que suena en el reproductor.
        def rank(r: dict) -> tuple:
            formats = [m.get("format") or "" for m in r.get("media", [])]
            return (-int(r.get("score", 0)), 0 if any("CD" in f for f in formats) else 1)

        releases.sort(key=rank)
        wanted = normalize(rec.title)
        fallback: Album | None = None
        for rel in releases[:4]:
            full = await self._get(f"release/{rel['id']}", {"inc": "recordings artist-credits"})
            for medium in full.get("media", []):
                tracks = [
                    AlbumTrack(
                        number=int(t.get("position") or i + 1),
                        title=t.get("title", "?"),
                        duration=(t.get("length") or 0) / 1000 or None,
                    )
                    for i, t in enumerate(medium.get("tracks", []))
                ]
                album = Album(
                    title=full.get("title", album_name),
                    artist=_artist_credit(full) or rec.artist,
                    # Shazam suele dar el año original; MusicBrainz, el de esa edición.
                    year=rec.year or (full.get("date") or "")[:4] or None,
                    mbid=full.get("id"),
                    cover=f"https://coverartarchive.org/release/{full.get('id')}/front-1200"
                    if full.get("cover-art-archive", {}).get("front")
                    else None,
                    tracks=tracks,
                )
                if any(normalize(t.title) == wanted for t in tracks):
                    return album
                fallback = fallback or album
        return fallback

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()


def _artist_credit(release: dict) -> str | None:
    credit = release.get("artist-credit") or []
    if not credit:
        return None
    return "".join(c.get("name", "") + c.get("joinphrase", "") for c in credit)


def _album_from_dict(data: dict) -> Album:
    tracks = [AlbumTrack(**t) for t in data.get("tracks", [])]
    cover = data.get("cover")
    if cover and cover.endswith("/front-500"):  # entradas guardadas antes de la versión HD
        cover = cover[: -len("500")] + "1200"
    return Album(**{**data, "cover": cover, "tracks": tracks})
