"""Letras sincronizadas desde LRCLIB (lrclib.net, gratis y sin clave)."""

from __future__ import annotations

import logging
import re

import aiohttp

from . import USER_AGENT  # MusicBrainz y LRCLIB piden identificar la app

log = logging.getLogger("lyrics")
API = "https://lrclib.net/api"
_LRC_LINE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text: str) -> list[dict]:
    """Convierte LRC en [{"t": segundos, "text": línea}, ...] ordenado."""
    lines = []
    for raw in text.splitlines():
        stamps = _LRC_LINE.findall(raw)
        if not stamps:
            continue
        lyric = _LRC_LINE.sub("", raw).strip()
        for m, s in stamps:
            lines.append({"t": int(m) * 60 + float(s), "text": lyric})
    lines.sort(key=lambda x: x["t"])
    return lines


class Lyrics:
    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None
        self._cache: dict[tuple, dict | None] = {}

    async def _json(self, path: str, params: dict):
        if self._session is None:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": USER_AGENT},
                timeout=aiohttp.ClientTimeout(total=12),
            )
        async with self._session.get(f"{API}/{path}", params=params) as r:
            if r.status == 404:
                return None
            r.raise_for_status()
            return await r.json()

    async def find(self, title: str, artist: str, album: str | None, duration: float | None) -> dict | None:
        """Devuelve {"synced": [...] | None, "plain": str | None} o None si no hay letra."""
        key = (title.lower(), artist.lower())
        if key in self._cache:
            return self._cache[key]

        item = None
        if duration:
            params = {"track_name": title, "artist_name": artist, "duration": int(round(duration))}
            if album:
                params["album_name"] = album
            item = await self._json("get", params)
        if not item or not item.get("syncedLyrics"):
            # Búsqueda más flexible: preferimos un resultado con letra sincronizada.
            results = await self._json("search", {"track_name": title, "artist_name": artist}) or []
            synced = [r for r in results if r.get("syncedLyrics")]
            if duration and synced:
                synced.sort(key=lambda r: abs((r.get("duration") or 0) - duration))
            if synced:
                item = synced[0]
            elif results and not item:
                item = results[0]

        result = None
        if item and (item.get("syncedLyrics") or item.get("plainLyrics")):
            result = {
                "synced": parse_lrc(item["syncedLyrics"]) if item.get("syncedLyrics") else None,
                "plain": item.get("plainLyrics"),
                "instrumental": bool(item.get("instrumental")),
            }
        elif item and item.get("instrumental"):
            result = {"synced": None, "plain": None, "instrumental": True}
        self._cache[key] = result
        return result

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
