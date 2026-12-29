"""Pluggable TTS provider registry."""

from __future__ import annotations

from collections.abc import Callable

from orthogonal.config import Settings
from orthogonal.tts.base import NullTts, TtsProvider
from orthogonal.tts.piper import PiperTts
from orthogonal.tts.sapi import SapiTts
from orthogonal.tts.silero import SileroTts

TtsFactory = Callable[[Settings], TtsProvider]

_FACTORIES: dict[str, TtsFactory] = {
    "none": lambda _settings: NullTts(),
    "sapi": lambda settings: SapiTts(voice=settings.tts_voice, rate=settings.tts_rate),
    "piper": lambda settings: PiperTts(piper_path=settings.piper_path, model_path=settings.piper_model),
    "silero": lambda settings: SileroTts(model=settings.silero_model, voice=settings.silero_voice),
}


def register_tts(name: str, factory: TtsFactory) -> None:
    _FACTORIES[name] = factory


def available_tts() -> list[str]:
    return sorted(_FACTORIES)


def build_tts(settings: Settings) -> TtsProvider:
    factory = _FACTORIES.get(settings.tts_provider)
    if factory is None:
        factory = _FACTORIES["silero"]
    return factory(settings)
