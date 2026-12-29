"""Silero TTS provider backed by cached v4_ru/v5_6_ru package models."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np

from orthogonal.audio_level import clear_output_envelope, publish_output_envelope, wav_envelope
from orthogonal.config import default_config_path
from orthogonal.errors import TtsError
from orthogonal.tts.russian import normalize_for_silero
from orthogonal.tts.text import clean_for_speech

log = logging.getLogger(__name__)

SAMPLE_RATE = 48000
_MODEL_URLS = {
    # models.silero.ai is unreachable here; Hugging Face mirrors the official v4 package.
    "v4_ru": "https://huggingface.co/Derur/silero-models/resolve/main/tts/ru/ru_v4/v4_ru.pt",
    "v5_6_ru": "https://models.silero.ai/models/tts/ru/v5_6_ru.pt",
}
_VOICES = ("aidar", "baya", "kseniya", "xenia", "eugene", "random")
_MODEL_VOICES = {
    "v4_ru": _VOICES,
    "v5_6_ru": ("aidar", "baya", "kseniya", "xenia", "eugene"),
}
_MODEL_CACHE: dict[str, Any] = {}
_MODEL_LOCK = threading.Lock()


def model_path(model: str) -> Path:
    return default_config_path().parent / "models" / "silero" / f"{model}.pt"


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    clipped = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)


class SileroTts:
    name = "silero"

    def __init__(self, model: str = "v4_ru", voice: str = "aidar") -> None:
        self._model_name = model or "v4_ru"
        self._voice = voice or "aidar"
        self._stop_event: asyncio.Event | None = None

    def _ensure_model_file(self, path: Path, url: str) -> None:
        if path.exists() and path.stat().st_size > 1_000_000:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".part")
        try:
            with urllib.request.urlopen(url, timeout=60) as response, temp.open("wb") as target:
                while chunk := response.read(1 << 20):
                    target.write(chunk)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    def _load_model(self) -> Any:
        with _MODEL_LOCK:
            cached = _MODEL_CACHE.get(self._model_name)
            if cached is not None:
                return cached
            url = _MODEL_URLS.get(self._model_name)
            if url is None:
                supported = ", ".join(sorted(_MODEL_URLS))
                raise TtsError(f"Модель Silero {self._model_name!r} не поддерживается ({supported})")
            try:
                from torch import package
            except Exception as err:  # noqa: BLE001 - optional runtime may be missing
                raise TtsError("Для Silero TTS нужен PyTorch (pip install torch)") from err
            path = model_path(self._model_name)
            try:
                self._ensure_model_file(path, url)
                model = package.PackageImporter(str(path)).load_pickle("tts_models", "model")
            except Exception as err:  # noqa: BLE001 - translate model load/download failures
                raise TtsError(f"Не удалось загрузить Silero TTS: {err}") from err
            _MODEL_CACHE[self._model_name] = model
            return model

    async def warmup(self) -> None:
        try:
            for _ in range(3):
                await asyncio.to_thread(self._synthesize, "Орто")
        except Exception as err:  # noqa: BLE001 - warmup must not break sidecar startup
            log.warning("Silero warmup skipped: %s", err)

    def _synthesize(self, text: str) -> tuple[np.ndarray, int]:
        voices = _MODEL_VOICES.get(self._model_name, _VOICES)
        if self._voice not in voices:
            raise TtsError(f"Неизвестный голос Silero {self._voice!r} ({', '.join(voices)})")
        model = self._load_model()
        import torch

        speakable = normalize_for_silero(text)
        if not speakable:
            raise TtsError("Silero TTS: пустой текст после нормализации")
        kwargs: dict[str, Any] = {"text": speakable, "speaker": self._voice, "sample_rate": SAMPLE_RATE}
        if self._model_name.startswith("v5_"):
            kwargs.update(put_accent=True, put_yo=True, put_stress_homo=True, put_yo_homo=True)
        with torch.no_grad():
            audio = model.apply_tts(**kwargs)
        if hasattr(audio, "detach"):
            samples = audio.detach().cpu().numpy()
        else:
            samples = np.asarray(audio, dtype=np.float32)
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if samples.size == 0:
            raise TtsError("Silero не вернул аудио")
        return np.clip(samples, -1.0, 1.0), SAMPLE_RATE

    @staticmethod
    def _start_playback(path: Path) -> None:
        if sys.platform != "win32":
            raise TtsError("Воспроизведение Silero поддержано только в Windows")
        try:
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as err:  # noqa: BLE001 - playback boundary
            raise TtsError(f"Не удалось воспроизвести речь: {err}") from err

    @staticmethod
    def _stop_playback() -> None:
        if sys.platform != "win32":
            return
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception as err:  # noqa: BLE001 - playback may not be active
            log.debug("Silero playback stop failed: %s", err)

    async def speak(self, text: str) -> None:
        cleaned = clean_for_speech(text)
        if not cleaned:
            return
        stop_event = asyncio.Event()
        self._stop_event = stop_event
        wav_path: Path | None = None
        try:
            try:
                samples, rate = await asyncio.to_thread(self._synthesize, cleaned)
            except TtsError:
                raise
            except Exception as err:  # noqa: BLE001 - TTS boundary translates unknown errors
                raise TtsError(f"Silero TTS: {err}") from err
            if stop_event.is_set():
                return
            fd, name = tempfile.mkstemp(prefix="orthogonal-silero-", suffix=".wav")
            os.close(fd)
            wav_path = Path(name)
            write_wav(wav_path, samples, rate)
            levels, duration = wav_envelope(wav_path)
            self._start_playback(wav_path)
            publish_output_envelope(levels)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=max(0.0, duration + 0.08))
            except asyncio.TimeoutError:
                pass
        finally:
            clear_output_envelope()
            self._stop_playback()
            if wav_path is not None:
                wav_path.unlink(missing_ok=True)
            if self._stop_event is stop_event:
                self._stop_event = None

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        clear_output_envelope()
        self._stop_playback()


__all__ = ["SAMPLE_RATE", "SileroTts", "model_path", "write_wav"]
