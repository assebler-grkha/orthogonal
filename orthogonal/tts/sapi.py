"""Windows SAPI TTS provider via PowerShell System.Speech."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from orthogonal.audio_level import clear_output_envelope, publish_output_envelope, wav_envelope
from orthogonal.errors import TtsError
from orthogonal.tts.text import clean_for_speech

log = logging.getLogger(__name__)

_VOICE_SETUP = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "if ($env:ORTHOGONAL_TTS_VOICE) { try { $s.SelectVoice($env:ORTHOGONAL_TTS_VOICE) } catch {} } "
    # English SAPI voices skip Cyrillic, so auto-pick a Russian voice when none is set.
    "elseif ($s.Voice.Culture.Name -notlike 'ru*') { try { $ru = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'ru*' } | Select-Object -First 1; if ($ru) { $s.SelectVoice($ru.VoiceInfo.Name) } } catch {} }; "
)
_PS_SCRIPT = (
    _VOICE_SETUP + "$s.Rate = [int]$env:ORTHOGONAL_TTS_RATE; $s.Speak($env:ORTHOGONAL_TTS_TEXT); $s.Dispose()"
)
_PS_WAV_SCRIPT = (
    _VOICE_SETUP + "$s.Rate = [int]$env:ORTHOGONAL_TTS_RATE; "
    "$s.SetOutputToWaveFile($env:ORTHOGONAL_TTS_WAV); "
    "$s.Speak($env:ORTHOGONAL_TTS_TEXT); $s.SetOutputToNull(); $s.Dispose()"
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
        self._stop_event: asyncio.Event | None = None

    def _env(self, text: str) -> dict[str, str]:
        env = os.environ.copy()
        env["ORTHOGONAL_TTS_TEXT"] = text
        env["ORTHOGONAL_TTS_VOICE"] = self._voice
        env["ORTHOGONAL_TTS_RATE"] = str(self._rate)
        return env

    async def _run_script(self, script: str, env: dict[str, str]) -> None:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                _powershell(),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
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

    async def _speak_direct(self, text: str) -> None:
        await self._run_script(_PS_SCRIPT, self._env(text))

    async def _synthesize_wav(self, text: str, path: Path) -> bool:
        env = self._env(text)
        env["ORTHOGONAL_TTS_WAV"] = str(path)
        try:
            await self._run_script(_PS_WAV_SCRIPT, env)
        except TtsError:
            if self._stop_event is not None and self._stop_event.is_set():
                return False
            raise
        if self._stop_event is not None and self._stop_event.is_set():
            return False
        if not path.exists() or path.stat().st_size == 0:
            raise TtsError("SAPI не создал аудиофайл")
        return True

    async def speak(self, text: str) -> None:
        cleaned = clean_for_speech(text)
        if not cleaned:
            return
        stop_event = asyncio.Event()
        self._stop_event = stop_event
        fd, name = tempfile.mkstemp(prefix="orthogonal-tts-", suffix=".wav")
        os.close(fd)
        wav_path = Path(name)
        wav_path.unlink(missing_ok=True)
        try:
            if not await self._synthesize_wav(cleaned, wav_path):
                return
            levels, duration = wav_envelope(wav_path)
            try:
                if sys.platform != "win32":
                    raise RuntimeError("SAPI playback is Windows-only")
                import winsound

                winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            except Exception as err:  # noqa: BLE001 - fall back to direct SAPI speech
                log.warning("SAPI wave playback failed, using direct speech: %s", err)
                await self._speak_direct(cleaned)
                return
            publish_output_envelope(levels)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=max(0.0, duration + 0.08))
            except asyncio.TimeoutError:
                pass
        finally:
            clear_output_envelope()
            if sys.platform == "win32":
                try:
                    import winsound

                    winsound.PlaySound(None, winsound.SND_PURGE)
                except Exception as err:  # noqa: BLE001 - playback may already be stopped
                    log.debug("SAPI playback stop failed: %s", err)
            wav_path.unlink(missing_ok=True)
            self._stop_event = None

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception as err:  # noqa: BLE001 - playback may not be active
                log.debug("SAPI playback stop failed: %s", err)
        clear_output_envelope()
        proc = self._proc
        self._proc = None
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=2)
            except asyncio.TimeoutError:
                proc.kill()


__all__ = ["SapiTts", "_PS_SCRIPT", "_PS_WAV_SCRIPT", "_powershell", "clean_for_speech"]
