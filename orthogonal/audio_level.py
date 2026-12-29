"""Microphone loudness monitor for voice-reactive pill animations."""

from __future__ import annotations

import logging
import math
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_output_lock = threading.Lock()
_output_envelope: list[float] = []
_output_hop = 0.05
_output_start = 0.0


def normalize_level(rms: float) -> float:
    """Map microphone RMS to 0..1 loudness with a small noise floor."""
    return max(0.0, min(1.0, (rms - 0.005) * 9.0))


class MicLevelMonitor:
    """Captures input loudness while listening; falls back to silence on errors."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._level = 0.0
        self._stream: Any = None

    def start(self) -> bool:
        if self._stream is not None:
            return True
        try:
            import sounddevice as sd
        except Exception as err:  # noqa: BLE001 - optional audio stack may be missing
            log.debug("Mic level unavailable: %s", err)
            return False
        try:
            device = sd.query_devices(kind="input")
            samplerate = int(float(device.get("default_samplerate") or 48000))
            stream = sd.InputStream(
                samplerate=samplerate,
                channels=1,
                dtype="float32",
                blocksize=1024,
                callback=self._callback,
            )
            stream.start()
        except Exception as err:  # noqa: BLE001 - mic may be busy or absent
            log.debug("Mic level stream failed: %s", err)
            return False
        self._stream = stream
        log.debug("Mic level monitor started at %s Hz", samplerate)
        return True

    def _callback(self, indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
        try:
            data = indata[:, 0]
            rms = math.sqrt(float((data * data).mean()))
            self._feed_rms(rms)
        except Exception as err:  # noqa: BLE001 - audio callback must not raise
            log.debug("Mic level callback failed: %s", err)

    def _feed_rms(self, rms: float) -> None:
        target = normalize_level(rms)
        with self._lock:
            decayed = self._level * 0.82
            self._level = min(1.0, max(target, decayed))

    def level(self) -> float:
        with self._lock:
            return self._level

    def stop(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as err:  # noqa: BLE001 - stream may already be closed
                log.debug("Mic level stream close failed: %s", err)
        with self._lock:
            self._level = 0.0


def wav_envelope(path: str | Path, hop_seconds: float = 0.05) -> tuple[list[float], float]:
    """Read a 16-bit WAV and return smoothed loudness samples plus duration."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        frames = wav.getnframes()
        raw = wav.readframes(frames)
    if width != 2 or frames <= 0 or rate <= 0:
        return [], frames / rate if rate else 0.0
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        usable = len(data) - len(data) % channels
        data = data[:usable].reshape(-1, channels).mean(axis=1)
    hop = max(1, int(rate * hop_seconds))
    levels: list[float] = []
    previous = 0.0
    for start in range(0, len(data), hop):
        block = data[start : start + hop]
        if not len(block):
            break
        rms = float(np.sqrt(np.mean(block * block)))
        smoothed = max(normalize_level(rms), previous * 0.75)
        previous = smoothed
        levels.append(smoothed)
    return levels, frames / rate


def publish_output_envelope(levels: list[float], hop_seconds: float = 0.05) -> None:
    """Start tracking the envelope of currently playing assistant speech."""
    global _output_envelope, _output_hop, _output_start
    with _output_lock:
        _output_envelope = list(levels)
        _output_hop = hop_seconds
        _output_start = time.monotonic()


def clear_output_envelope() -> None:
    global _output_envelope
    with _output_lock:
        _output_envelope = []


def output_level() -> float:
    """Return the assistant speech level at the current playback time (0..1)."""
    with _output_lock:
        if not _output_envelope:
            return 0.0
        elapsed = time.monotonic() - _output_start
        index = int(elapsed / _output_hop)
        if index < 0 or index >= len(_output_envelope):
            return 0.0
        return _output_envelope[index]


__all__ = [
    "MicLevelMonitor",
    "clear_output_envelope",
    "normalize_level",
    "output_level",
    "publish_output_envelope",
    "wav_envelope",
]
