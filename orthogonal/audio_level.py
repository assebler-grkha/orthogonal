"""Microphone loudness monitor for voice-reactive pill animations."""

from __future__ import annotations

import logging
import math
import threading
from typing import Any

log = logging.getLogger(__name__)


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


__all__ = ["MicLevelMonitor", "normalize_level"]
