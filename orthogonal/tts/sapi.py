"""Windows SAPI TTS provider via PowerShell System.Speech."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys

from orthogonal.errors import TtsError
from orthogonal.tts.text import clean_for_speech

_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "if ($env:ORTHOGONAL_TTS_VOICE) { try { $s.SelectVoice($env:ORTHOGONAL_TTS_VOICE) } catch {} } "
    # English SAPI voices skip Cyrillic, so auto-pick a Russian voice when none is set.
    "elseif ($s.Voice.Culture.Name -notlike 'ru*') { try { $ru = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'ru*' } | Select-Object -First 1; if ($ru) { $s.SelectVoice($ru.VoiceInfo.Name) } } catch {} }; "
    "$s.Rate = [int]$env:ORTHOGONAL_TTS_RATE; "
    "$s.Speak($env:ORTHOGONAL_TTS_TEXT)"
)


def _powershell() -> str:
    if sys.platform == "win32":
        return "powershell.exe"
    return "pwsh"


class SapiTts:
    name = "sapi"

    def __init__(self, voice: str = "", rate: int = 0) -> None:
        self._voice = voice
        self._rate = max(-10, min(10, int(rate)))
        self._proc: asyncio.subprocess.Process | None = None

    async def speak(self, text: str) -> None:
        cleaned = clean_for_speech(text)
        if not cleaned:
            return
        env = os.environ.copy()
        env["ORTHOGONAL_TTS_TEXT"] = cleaned
        env["ORTHOGONAL_TTS_VOICE"] = self._voice
        env["ORTHOGONAL_TTS_RATE"] = str(self._rate)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                _powershell(),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                _PS_SCRIPT,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                creationflags=creationflags,
            )
        except FileNotFoundError as err:
            raise TtsError("PowerShell недоступен для SAPI") from err
        _, stderr = await self._proc.communicate()
        self._proc = None
        if stderr:
            message = stderr.decode("utf-8", errors="replace").strip()
            if message:
                raise TtsError(message.splitlines()[-1])

    async def stop(self) -> None:
        proc = self._proc
        self._proc = None
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=2)
            except asyncio.TimeoutError:
                proc.kill()


__all__ = ["SapiTts", "_powershell", "clean_for_speech"]
