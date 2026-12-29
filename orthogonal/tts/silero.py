"""Silero TTS provider placeholder (model/runtime installed in a later phase)."""

from __future__ import annotations

from orthogonal.errors import TtsError


class SileroTts:
    name = "silero"

    def __init__(self, model: str = "v4_ru", voice: str = "baya") -> None:
        self._model = model
        self._voice = voice

    async def speak(self, text: str) -> None:
        # AGENT:STUB [tts]: Silero runtime/model install is phase 7; interface is ready.
        raise TtsError("Silero TTS ещё не установлен (модель/рантайм подключаются на этапе TTS)")

    async def stop(self) -> None:
        return None
