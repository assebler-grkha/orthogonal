"""Piper TTS provider: local VITS ONNX voices."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import tempfile
from pathlib import Path

from orthogonal.errors import TtsError
from orthogonal.tts.text import clean_for_speech

log = logging.getLogger(__name__)


class PiperTts:
    name = "piper"

    def __init__(self, piper_path: str = "", model_path: str = "") -> None:
        self._piper_path = piper_path
        self._model_path = model_path
        self._proc: asyncio.subprocess.Process | None = None

    async def speak(self, text: str) -> None:
        cleaned = clean_for_speech(text)
        if not cleaned:
            return
        if not self._piper_path or not Path(self._piper_path).exists():
            raise TtsError("Piper не настроен: укажите piper_path и piper_model в настройках")
        if not self._model_path or not Path(self._model_path).exists():
            raise TtsError("Модель Piper не найдена: укажите piper_model в настройках")
        with tempfile.TemporaryDirectory(prefix="orthogonal-piper-") as tmp:
            out = Path(tmp) / "speech.wav"
            proc = await asyncio.create_subprocess_exec(
                self._piper_path,
                "--model",
                self._model_path,
                "--output_file",
                str(out),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._proc = proc
            _, stderr = await proc.communicate(cleaned.encode("utf-8"))
            self._proc = None
            if proc.returncode != 0:
                raise TtsError(
                    stderr.decode("utf-8", errors="replace").strip() or "Piper завершился с ошибкой"
                )
            if not out.exists():
                raise TtsError("Piper не создал аудиофайл")
            await asyncio.to_thread(_play_wav, out)

    async def stop(self) -> None:
        proc = self._proc
        self._proc = None
        if proc and proc.returncode is None:
            proc.terminate()
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception as err:  # noqa: BLE001 - audio backend may be unavailable
            log.debug("winsound purge failed: %s", err)


def _play_wav(path: Path) -> None:
    try:
        import winsound

        winsound.PlaySound(str(path), winsound.SND_FILENAME)
    except Exception as err:  # noqa: BLE001 - propagate as TTS error
        raise TtsError(f"Не удалось воспроизвести аудио: {err}") from err
