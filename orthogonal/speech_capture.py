"""Continuous microphone capture with simple speech/pause detection."""

from __future__ import annotations

import logging
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

FRAME_SECONDS = 0.05
SPEECH_RMS = 0.012
LOUD_FRAMES = 3


class SpeechCapture:
    """Records mono PCM audio and tracks when the user last spoke."""

    def __init__(self, speech_rms: float = SPEECH_RMS, loud_frames: int = LOUD_FRAMES) -> None:
        self._speech_rms = speech_rms
        self._loud_frames = max(1, loud_frames)
        self._lock = threading.Lock()
        self._audio = bytearray()
        self._rate = 44100
        self._stream: Any = None
        self._consecutive_loud = 0
        self._speech_seen = False
        self._last_loud = 0.0

    def start(self) -> None:
        import sounddevice as sd

        device = sd.query_devices(kind="input")
        rate = int(float(device.get("default_samplerate") or 44100))
        stream = sd.InputStream(
            samplerate=rate,
            channels=1,
            dtype="float32",
            blocksize=max(1, int(rate * FRAME_SECONDS)),
            callback=self._callback,
        )
        stream.start()
        self._rate = rate
        self._stream = stream
        log.info("Speech capture started at %s Hz", rate)

    def stop(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is None:
            return
        try:
            stream.stop()
            stream.close()
        except Exception as err:  # noqa: BLE001 - stream may already be closed
            log.debug("Speech capture close failed: %s", err)

    def _callback(self, indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
        try:
            samples = np.asarray(indata[:, 0], dtype=np.float32)
            rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
            pcm = np.clip(samples * 32767.0, -32768, 32767).astype("<i2").tobytes()
            with self._lock:
                self._audio.extend(pcm)
                if rms >= self._speech_rms:
                    self._consecutive_loud += 1
                    if self._consecutive_loud >= self._loud_frames:
                        self._speech_seen = True
                    if self._speech_seen:
                        self._last_loud = time.monotonic()
                else:
                    self._consecutive_loud = 0
        except Exception as err:  # noqa: BLE001 - audio callback must not raise
            log.debug("Speech capture callback failed: %s", err)

    def activity(self) -> tuple[bool, float]:
        with self._lock:
            return self._speech_seen, self._last_loud

    def set_speech_rms(self, speech_rms: float) -> None:
        with self._lock:
            self._speech_rms = max(0.001, speech_rms)

    def reset(self, keep_seconds: float = 0.0) -> None:
        with self._lock:
            self._trim_locked(keep_seconds)
            self._consecutive_loud = 0
            self._speech_seen = False
            self._last_loud = 0.0

    def trim(self, keep_seconds: float = 0.35) -> None:
        with self._lock:
            self._trim_locked(keep_seconds)
            self._speech_seen = True
            self._last_loud = time.monotonic()

    def _trim_locked(self, keep_seconds: float) -> None:
        if keep_seconds > 0:
            limit = max(1, int(self._rate * keep_seconds)) * 2
            if len(self._audio) > limit:
                self._audio = bytearray(self._audio[-limit:])
        else:
            self._audio.clear()

    def write_wav(self, path: Path) -> None:
        with self._lock:
            data = bytes(self._audio)
            rate = self._rate
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes(data)


__all__ = ["FRAME_SECONDS", "LOUD_FRAMES", "SPEECH_RMS", "SpeechCapture"]
