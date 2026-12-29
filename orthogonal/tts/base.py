"""Text-to-speech provider interface."""

from __future__ import annotations

from typing import Protocol


class TtsProvider(Protocol):
    name: str

    async def speak(self, text: str) -> None: ...
    async def stop(self) -> None: ...


class NullTts:
    name = "none"

    async def speak(self, text: str) -> None:
        return None

    async def stop(self) -> None:
        return None
