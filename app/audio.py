"""Captura continua de la entrada de línea (Line In) en un búfer circular."""

from __future__ import annotations

import io
import threading
import time
import wave

import numpy as np
import sounddevice as sd


def find_input_device(name_hint: str) -> tuple[int, dict]:
    """Busca un dispositivo de entrada cuyo nombre contenga `name_hint`.

    Prefiere WASAPI (el más estable en Windows) y si no, el primero que encuentre.
    """
    hint = name_hint.lower()
    candidates = []
    for idx, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0 and hint in dev["name"].lower():
            api = sd.query_hostapis(dev["hostapi"])["name"]
            candidates.append((0 if "WASAPI" in api else 1, idx, dev))
    if not candidates:
        names = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]
        raise RuntimeError(
            f"No encontré un dispositivo de entrada que contenga '{name_hint}'. "
            f"Disponibles: {sorted(set(names))}"
        )
    candidates.sort(key=lambda c: c[0])
    _, idx, dev = candidates[0]
    return idx, dev


class LineIn:
    """Lee el audio de la entrada y guarda los últimos `buffer_seconds` en mono."""

    def __init__(self, name_hint: str = "Line In", buffer_seconds: float = 30.0) -> None:
        self.device_index, dev = find_input_device(name_hint)
        self.device_name = dev["name"]
        self.samplerate = int(dev["default_samplerate"])
        self.channels = min(2, dev["max_input_channels"])
        self._size = int(buffer_seconds * self.samplerate)
        self._buf = np.zeros(self._size, dtype=np.float32)
        self._pos = 0  # siguiente posición de escritura
        self._filled = 0
        self._lock = threading.Lock()
        self._level_db = -120.0
        self._last_callback = 0.0
        self._stream: sd.InputStream | None = None

    # -- ciclo de vida -------------------------------------------------------
    def start(self) -> None:
        self._stream = sd.InputStream(
            device=self.device_index,
            samplerate=self.samplerate,
            channels=self.channels,
            dtype="float32",
            blocksize=int(self.samplerate * 0.05),  # bloques de 50 ms
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    # -- callback de audio (hilo de sounddevice) -----------------------------
    def _callback(self, indata, frames, _time_info, _status) -> None:
        mono = indata.mean(axis=1) if indata.shape[1] > 1 else indata[:, 0]
        rms = float(np.sqrt(np.mean(mono * mono))) if len(mono) else 0.0
        level = 20 * np.log10(rms) if rms > 1e-9 else -120.0
        with self._lock:
            n = len(mono)
            end = self._pos + n
            if end <= self._size:
                self._buf[self._pos:end] = mono
            else:
                first = self._size - self._pos
                self._buf[self._pos:] = mono[:first]
                self._buf[: n - first] = mono[first:]
            self._pos = end % self._size
            self._filled = min(self._size, self._filled + n)
            self._level_db = level
            self._last_callback = time.monotonic()

    # -- lectura -------------------------------------------------------------
    def level_db(self) -> float:
        """Nivel RMS (dBFS) del último bloque de 50 ms."""
        with self._lock:
            if time.monotonic() - self._last_callback > 1.0:
                return -120.0
            return self._level_db

    def last_seconds(self, seconds: float) -> np.ndarray:
        """Devuelve los últimos `seconds` de audio mono (o menos si aún no hay)."""
        with self._lock:
            n = min(int(seconds * self.samplerate), self._filled)
            start = (self._pos - n) % self._size
            if start + n <= self._size:
                return self._buf[start:start + n].copy()
            return np.concatenate((self._buf[start:], self._buf[: (start + n) - self._size]))

    def last_seconds_wav(self, seconds: float) -> bytes:
        """Los últimos `seconds` como un WAV mono de 16 bits en memoria."""
        samples = self.last_seconds(seconds)
        pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.samplerate)
            w.writeframes(pcm.tobytes())
        return out.getvalue()
