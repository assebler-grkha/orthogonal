"""Hex CLI speech-to-text provider."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orthogonal.errors import SttError

log = logging.getLogger(__name__)

CommandRunner = Callable[[list[str]], Awaitable["CommandResult"]]


@dataclass
class CommandResult:
    code: int
    stdout: str = ""
    stderr: str = ""


async def run_subprocess(args: list[str]) -> CommandResult:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=creationflags,
        )
    except FileNotFoundError as err:
        raise SttError(f"Hex не найден: {args[0]}") from err
    stdout, stderr = await proc.communicate()
    return CommandResult(
        code=proc.returncode if proc.returncode is not None else -1,
        stdout=stdout.decode("utf-8", errors="replace"),
        stderr=stderr.decode("utf-8", errors="replace"),
    )


class HexStt:
    """Uses `hex dictation` for push-to-talk and `hex transcribe` for recorded audio."""

    def __init__(self, hex_path: str, runner: CommandRunner | None = None) -> None:
        self._hex_path = hex_path
        self._runner = runner or run_subprocess

    async def _run(self, *args: str) -> CommandResult:
        return await self._runner([self._hex_path, *args])

    def _error_text(self, result: CommandResult) -> str:
        raw = f"{result.stderr} {result.stdout}".strip()
        payload = _parse_json(raw)
        if isinstance(payload, dict):
            for key in ("message", "error"):
                value = payload.get(key)
                if value:
                    return str(value)
        if result.code == 3:
            return "Hex не запущен"
        return raw or f"Hex завершился с кодом {result.code}"

    async def start_dictation(self) -> None:
        result = await self._run("dictation", "start", "--json")
        if result.code != 0:
            raise SttError(self._error_text(result))

    async def stop_dictation(self) -> str:
        result = await self._run("dictation", "stop", "--print", "--json")
        if result.code == 4:
            return ""
        if result.code != 0:
            raise SttError(self._error_text(result))
        return _extract_text(result.stdout, result.stderr)

    async def cancel_dictation(self) -> None:
        result = await self._run("dictation", "cancel", "--json")
        if result.code not in (0, 3, 4):
            log.warning("Hex dictation cancel failed: %s", self._error_text(result))

    async def transcribe_file(self, path: Path) -> str:
        result = await self._run("transcribe", str(path), "--json")
        if result.code == 4:
            return ""
        if result.code != 0:
            raise SttError(self._error_text(result))
        return _extract_text(result.stdout, result.stderr)


def _parse_json(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None


def _extract_text(stdout: str, stderr: str = "") -> str:
    for raw in (stdout, stderr):
        payload = _parse_json(raw)
        if payload is not None:
            found = _find_text(payload)
            if found is not None:
                return found
    raw = stdout.strip() or stderr.strip()
    if not raw:
        return ""
    return raw


def _find_text(value: Any, depth: int = 0) -> str | None:
    if depth > 4:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("text", "transcript", "final_text", "result", "data"):
            if key in value:
                found = _find_text(value[key], depth + 1)
                if found is not None:
                    return found
    return None
