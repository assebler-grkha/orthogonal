"""Always-on microphone listener for the trained «Орто» wake word."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from orthogonal.wakeword.base import WakeCallback
from orthogonal.wakeword.features import SAMPLE_RATE, WINDOW_SAMPLES, resample
from orthogonal.wakeword.model import WakeWordModel

log = logging.getLogger(__name__)


def _write_wake_event(path: Path, samples: np.ndarray, rate: int) -> None:
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())


class OrthogonalWakeWordDetector:
    def __init__(
        self,
        model: WakeWordModel | None = None,
        threshold: float | None = None,
        consecutive: int = 5,
        cooldown: float = 2.5,
        min_rms: float = 0.003,
        clear_rms: float = 0.006,
        quiet_score: float = 0.98,
        event_dir: Path | None = None,
    ) -> None:
        self._model = model or WakeWordModel(threshold=threshold)
        self._consecutive = max(1, consecutive)
        self._cooldown = cooldown
        self._min_rms = min_rms
        self._clear_rms = clear_rms
        self._quiet_score = quiet_score
        self._event_dir = event_dir
        self._history = np.zeros(0, dtype=np.float32)
        self._buffer = np.zeros(0, dtype=np.float32)
        self._hits = 0
        self._last_wake = -1e9
        self._stream: Any = None
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._on_wake: WakeCallback | None = None
        self._rate = SAMPLE_RATE

    async def start(self, on_wake: WakeCallback) -> None:
        self._on_wake = on_wake
        self._loop = asyncio.get_running_loop()
        try:
            import sounddevice as sd
        except Exception as err:  # noqa: BLE001 - optional audio stack may be missing
            log.warning("Wake word disabled: %s", err)
            return
        try:
            device = sd.query_devices(kind="input")
            self._rate = int(float(device.get("default_samplerate") or SAMPLE_RATE))
            window = max(1, int(self._rate * (WINDOW_SAMPLES / SAMPLE_RATE)))
            block = max(1, int(self._rate * 0.05))
            self._buffer = np.zeros(0, dtype=np.float32)
            self._history = np.zeros(0, dtype=np.float32)
            stream = sd.InputStream(
                samplerate=self._rate,
                channels=1,
                dtype="float32",
                blocksize=block,
                callback=self._callback,
            )
            stream.start()
            self._stream = stream
            log.info("Wake word listener started at %s Hz (window %s samples)", self._rate, window)
        except Exception as err:  # noqa: BLE001 - microphone may be busy or absent
            log.warning("Wake word listener failed: %s", err)
            self._stream = None

    async def stop(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as err:  # noqa: BLE001 - stream may already be closed
                log.debug("Wake word stream close failed: %s", err)
        self._buffer = np.zeros(0, dtype=np.float32)
        self._history = np.zeros(0, dtype=np.float32)
        self._hits = 0

    def _spawn_event_save(self, samples: np.ndarray, rate: int) -> None:
        if self._event_dir is None:
            return
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = self._event_dir / f"wake-{timestamp}.wav"
        try:
            _write_wake_event(path, samples.copy(), rate)
            events = sorted(self._event_dir.glob("wake-*.wav"))
            for old in events[:-40]:
                old.unlink(missing_ok=True)
            log.info("Wake word trigger saved: %s", path)
        except OSError as err:
            log.debug("Wake event save failed: %s", err)

    def _callback(self, indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
        try:
            chunk = np.asarray(indata[:, 0], dtype=np.float32).copy()
            with self._lock:
                self._history = np.concatenate([self._history, chunk])[-int(self._rate * 2.5) :]
                self._buffer = np.concatenate([self._buffer, chunk])
                window_raw = int(self._rate * (WINDOW_SAMPLES / SAMPLE_RATE))
                if len(self._buffer) > window_raw * 2:
                    self._buffer = self._buffer[-window_raw * 2 :]
                if len(self._buffer) < window_raw:
                    return
                window = self._buffer[-window_raw:]
                history = self._history
            audio = resample(window, self._rate, SAMPLE_RATE)
            triggered = self._evaluate(audio, time.monotonic())
            if triggered:
                threading.Thread(
                    target=self._spawn_event_save, args=(history, self._rate), daemon=True
                ).start()
                if self._on_wake is not None and self._loop is not None:
                    asyncio.run_coroutine_threadsafe(self._wake(), self._loop)
        except Exception as err:  # noqa: BLE001 - audio callback must not raise
            log.debug("Wake word callback failed: %s", err)

    def score(self, audio_16k: np.ndarray) -> float:
        return self._model.predict(audio_16k)

    def evaluate(self, audio_16k: np.ndarray, now: float) -> bool:
        """Test one 0.8 s 16 kHz window; returns True when the wake trigger fires."""
        return self._evaluate(audio_16k, now)

    def _evaluate(self, audio_16k: np.ndarray, now: float) -> bool:
        samples = np.asarray(audio_16k, dtype=np.float32)
        rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
        if rms < self._min_rms:
            self._hits = 0
            return False
        score = self.score(samples)
        log.debug("Wake score %.4f rms %.4f", score, rms)
        threshold = (
            self._model.threshold if rms >= self._clear_rms else max(self._model.threshold, self._quiet_score)
        )
        if score >= threshold:
            self._hits += 1
        else:
            self._hits = 0
        if self._hits >= self._consecutive and now - self._last_wake >= self._cooldown:
            self._last_wake = now
            self._hits = 0
            log.info("Wake word trigger (score %.4f rms %.4f)", score, rms)
            return True
        return False

    async def _wake(self) -> None:
        callback = self._on_wake
        if callback is None:
            return
        try:
            await callback()
        except Exception as err:  # noqa: BLE001 - wake callback must not kill listener
            log.warning("Wake word callback failed: %s", err)


__all__ = ["OrthogonalWakeWordDetector"]
