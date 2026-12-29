from __future__ import annotations

from orthogonal.config import Settings, load_settings, save_settings, update_settings


def test_defaults() -> None:
    settings = Settings()
    assert settings.mode == "auto"
    assert settings.confirm_mode == "dangerous"
    assert settings.conversation_limit == 5
    assert settings.tts_provider == "silero"
    assert settings.notify is True
    assert settings.pill_animation == "dots"


def test_load_missing_returns_defaults(tmp_path) -> None:
    settings = load_settings(tmp_path / "absent.json")
    assert settings == Settings()


def test_save_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "nested" / "config.json"
    settings = Settings(tts_provider="piper", confirm_mode="all", speak=False, conversation_limit=7)
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded == settings


def test_update_ignores_unknown_and_validates() -> None:
    current = Settings()
    updated = update_settings(
        current,
        {"confirm_mode": "never", "unknown": 1, "mode": "bogus", "conversation_limit": 999},
    )
    assert updated.confirm_mode == "never"
    assert updated.mode == "auto"
    assert updated.conversation_limit == 50


def test_unknown_tts_provider_falls_back_to_silero() -> None:
    settings = Settings.from_dict({"tts_provider": "unknown"})
    assert settings.tts_provider == "silero"


def test_pill_animation_is_validated() -> None:
    for value in ("line", "dots", "border", "sonar", "orb"):
        assert Settings.from_dict({"pill_animation": value}).pill_animation == value
    assert Settings.from_dict({"pill_animation": "unknown"}).pill_animation == "dots"


def test_providers_are_validated_and_active_falls_back() -> None:
    settings = Settings.from_dict(
        {
            "active_provider": "p1",
            "providers": [
                {
                    "id": "p1",
                    "name": " Omni ",
                    "base_url": " http://x/v1 ",
                    "api_key": " key ",
                    "model": " m ",
                },
                {"id": "opencode", "name": "ignored"},
            ],
        }
    )
    assert settings.active_provider == "p1"
    assert settings.providers == [
        {
            "id": "p1",
            "name": "Omni",
            "base_url": "http://x/v1",
            "api_key": "key",
            "model": "m",
        }
    ]
    fallback = Settings.from_dict({"active_provider": "missing", "providers": []})
    assert fallback.active_provider == "opencode"
