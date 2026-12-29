from __future__ import annotations

import wave

import numpy as np
import pytest

from orthogonal.config import Settings
from orthogonal.errors import TtsError
from orthogonal.tts.base import NullTts
from orthogonal.tts.piper import PiperTts
from orthogonal.tts.registry import available_tts, build_tts, register_tts
from orthogonal.tts.sapi import _PS_SCRIPT, _PS_WAV_SCRIPT, SapiTts
from orthogonal.tts.silero import SileroTts
from orthogonal.tts.text import clean_for_speech, split_for_speech


def test_clean_for_speech() -> None:
    text = "**Привет** [ссылка](https://x.y) `код` ```py\nprint(1)\n``` конец"
    cleaned = clean_for_speech(text)
    assert "Привет" in cleaned
    assert "ссылка" in cleaned
    assert "https" not in cleaned
    assert "print" not in cleaned
    assert "**" not in cleaned
    assert "  " not in cleaned


def test_split_for_speech_by_sentences() -> None:
    assert split_for_speech("Первое предложение. Второе! Третье?") == [
        "Первое предложение.",
        "Второе!",
        "Третье?",
    ]
    assert split_for_speech("**Одно** без знака") == ["Одно без знака"]
    assert split_for_speech("   ") == []


def test_registry_builds_builtin_providers() -> None:
    assert {"sapi", "piper", "silero", "none"} <= set(available_tts())
    assert isinstance(build_tts(Settings(tts_provider="none")), NullTts)
    assert isinstance(build_tts(Settings(tts_provider="sapi")), SapiTts)
    assert isinstance(build_tts(Settings(tts_provider="piper")), PiperTts)
    assert isinstance(build_tts(Settings(tts_provider="silero")), SileroTts)


def test_registry_allows_custom_provider() -> None:
    class CustomTts(NullTts):
        name = "custom"

    register_tts("custom", lambda _settings: CustomTts())
    provider = build_tts(Settings(tts_provider="custom"))
    assert provider.name == "custom"


def test_sapi_auto_picks_russian_voice() -> None:
    assert "VoiceInfo.Culture.Name -like 'ru*'" in _PS_SCRIPT
    assert "SelectVoice($ru.VoiceInfo.Name)" in _PS_SCRIPT
    assert "SetOutputToWaveFile($env:ORTHOGONAL_TTS_WAV)" in _PS_WAV_SCRIPT
    assert "SelectVoice($ru.VoiceInfo.Name)" in _PS_WAV_SCRIPT


@pytest.mark.asyncio
async def test_piper_without_paths_raises() -> None:
    with pytest.raises(TtsError):
        await PiperTts().speak("привет")


def test_silero_synthesizes_audio_with_fake_model(monkeypatch, tmp_path) -> None:
    tts = SileroTts()
    calls: list[tuple[str, str, int]] = []

    class FakeModel:
        def apply_tts(self, *, text: str, speaker: str, sample_rate: int) -> np.ndarray:
            calls.append((text, speaker, sample_rate))
            return np.ones(4800, dtype=np.float32) * 0.25

    monkeypatch.setattr(tts, "_load_model", lambda: FakeModel())
    samples, rate = tts._synthesize("Привет")
    assert calls == [("Привет", "aidar", 48000)]
    assert rate == 48000
    assert samples.shape == (4800,)
    assert float(np.max(samples)) == pytest.approx(0.25)

    from orthogonal.tts.silero import write_wav

    path = tmp_path / "silero.wav"
    write_wav(path, samples, rate)
    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 48000
        assert wav.getnframes() == 4800


def test_silero_normalizes_numbers_percent_and_latin(monkeypatch) -> None:
    tts = SileroTts()
    calls: list[str] = []

    class FakeModel:
        def apply_tts(self, *, text: str, speaker: str, sample_rate: int) -> np.ndarray:
            calls.append(text)
            return np.ones(480, dtype=np.float32) * 0.1

    monkeypatch.setattr(tts, "_load_model", lambda: FakeModel())
    tts._synthesize("Скидка 25% на Windows, версия 3.5")
    assert calls == ["Скидка двадцать пять процентов на Виндовс, версия три целых пять десятых"]


def test_silero_v5_passes_stress_flags(monkeypatch) -> None:
    tts = SileroTts(model="v5_6_ru", voice="xenia")
    calls: list[dict[str, object]] = []

    class FakeModel:
        def apply_tts(self, **kwargs: object) -> np.ndarray:
            calls.append(kwargs)
            return np.ones(480, dtype=np.float32) * 0.1

    monkeypatch.setattr(tts, "_load_model", lambda: FakeModel())
    tts._synthesize("Привет")
    assert calls == [
        {
            "text": "Привет",
            "speaker": "xenia",
            "sample_rate": 48000,
            "put_accent": True,
            "put_yo": True,
            "put_stress_homo": True,
            "put_yo_homo": True,
        }
    ]


def test_silero_v5_rejects_random_voice() -> None:
    with pytest.raises(TtsError):
        SileroTts(model="v5_6_ru", voice="random")._synthesize("Привет")


@pytest.mark.asyncio
async def test_silero_unknown_model_raises() -> None:
    with pytest.raises(TtsError):
        await SileroTts(model="unknown").speak("привет")


@pytest.mark.asyncio
async def test_null_tts_is_noop() -> None:
    tts = NullTts()
    await tts.speak("привет")
    await tts.stop()
