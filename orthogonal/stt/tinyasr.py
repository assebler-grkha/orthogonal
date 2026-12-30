"""Offline TinyASR provider via the audio.cpp CLI (no Hex, no OpenCode)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from orthogonal.config import default_config_path
from orthogonal.errors import SttError

log = logging.getLogger(__name__)

TINYASR_MODEL_NAME = "tinyasr-en-ru-uk-q4_0.gguf"


@dataclass
class CommandResult:
    code: int
    stdout: str = ""
    stderr: str = ""


CommandRunner = Callable[[list[str], float], Awaitable[CommandResult]]


def _default_model_path() -> Path:
    configured = os.environ.get("ORTHOGONAL_TINYASR_MODEL", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / "Downloads" / TINYASR_MODEL_NAME


def _default_cli_path() -> Path:
    configured = os.environ.get("ORTHOGONAL_AUDIOCPP_CLI", "").strip()
    if configured:
        return Path(configured).expanduser()
    return default_config_path().parent / "runtime" / "audiocpp" / "audiocpp_cli.exe"


def find_tinyasr_model(explicit: str = "") -> Path:
    if explicit.strip():
        return Path(explicit.strip()).expanduser()
    candidates = [
        os.environ.get("ORTHOGONAL_TINYASR_MODEL", "").strip(),
        str(Path.home() / "Downloads" / TINYASR_MODEL_NAME),
        str(default_config_path().parent / "models" / "tinyasr" / TINYASR_MODEL_NAME),
    ]
    for raw in candidates:
        if not raw:
            continue
        path = Path(raw).expanduser()
        if path.is_file():
            return path
    return _default_model_path()


def find_audiocpp_cli(explicit: str = "") -> Path:
    if explicit.strip():
        return Path(explicit.strip()).expanduser()
    candidates = [
        os.environ.get("ORTHOGONAL_AUDIOCPP_CLI", "").strip(),
        shutil.which("audiocpp_cli") or "",
        str(default_config_path().parent / "runtime" / "audiocpp" / "audiocpp_cli.exe"),
    ]
    for raw in candidates:
        if not raw:
            continue
        path = Path(raw).expanduser()
        if path.is_file():
            return path
    return _default_cli_path()


async def run_subprocess(args: list[str], timeout: float) -> CommandResult:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=creationflags,
        )
    except FileNotFoundError as err:
        raise SttError(f"audio.cpp CLI не найден: {args[0]}") from err
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError as err:
        proc.kill()
        await proc.wait()
        raise SttError("TinyASR не ответил вовремя") from err
    return CommandResult(
        code=proc.returncode if proc.returncode is not None else -1,
        stdout=stdout.decode("utf-8", errors="replace"),
        stderr=stderr.decode("utf-8", errors="replace"),
    )


def parse_tinyasr_output(stdout: str, stderr: str = "") -> str:
    result = ""
    for line in stdout.splitlines():
        text = line.strip()
        if text.startswith("text_output="):
            value = text[len("text_output=") :].strip()
            if value:
                result = value
        elif text.startswith("speech_segments="):
            raw = text[len("speech_segments=") :].strip()
            try:
                segments = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(segments, list):
                joined = " ".join(
                    str(item.get("text") or "").strip()
                    for item in segments
                    if isinstance(item, dict) and str(item.get("text") or "").strip()
                )
                if joined:
                    result = joined
    if result:
        return result
    structured = ("family=", "task=", "mode=", "speech_segments=", "text_output=", "text_out=")
    if any(marker in stdout for marker in structured):
        return ""
    raw = (stdout or stderr).strip()
    return raw


class TinyAsrStt:
    """Transcribes captured WAV files with TinyASR through audio.cpp CLI."""

    def __init__(
        self,
        model_path: str = "",
        cli_path: str = "",
        language: str = "ru",
        backend: str = "cpu",
        threads: int = 4,
        runner: CommandRunner | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._model_path = find_tinyasr_model(model_path)
        self._cli_path = find_audiocpp_cli(cli_path)
        self._language = language or "ru"
        self._backend = backend or "cpu"
        self._threads = max(1, int(threads))
        self._runner = runner or run_subprocess
        self._timeout = timeout
        self._last_text = ""

    def _validate(self, audio: Path | None = None) -> None:
        if not self._model_path.is_file():
            raise SttError(f"Модель TinyASR не найдена: {self._model_path}")
        if not self._cli_path.is_file():
            raise SttError(f"audio.cpp CLI не найден: {self._cli_path}")
        if audio is not None and not audio.is_file():
            raise SttError(f"Аудиофайл не найден: {audio}")

    async def transcribe_file(self, path: Path) -> str:
        self._validate(path)
        args = [
            str(self._cli_path),
            "--task",
            "asr",
            "--family",
            "tinyasr",
            "--model",
            str(self._model_path),
            "--backend",
            self._backend,
            "--threads",
            str(self._threads),
            "--audio",
            str(path),
            "--language",
            self._language,
        ]
        result = await self._runner(args, self._timeout)
        if result.code != 0:
            detail = (result.stderr or result.stdout).strip()[-500:]
            raise SttError(f"TinyASR завершился с кодом {result.code}: {detail}")
        text = parse_tinyasr_output(result.stdout, result.stderr)
        self._last_text = text.strip()
        log.info("TinyASR transcript (%s chars): %s", len(self._last_text), self._last_text[:200])
        return self._last_text

    async def start_dictation(self) -> None:
        raise SttError("TinyASR не поддерживает поточную диктовку; используется запись SpeechCapture")

    async def stop_dictation(self) -> str:
        return self._last_text

    async def cancel_dictation(self) -> None:
        return None


__all__ = [
    "CommandResult",
    "TINYASR_MODEL_NAME",
    "TinyAsrStt",
    "find_audiocpp_cli",
    "find_tinyasr_model",
    "parse_tinyasr_output",
    "run_subprocess",
]
