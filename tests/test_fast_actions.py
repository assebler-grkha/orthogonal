from __future__ import annotations

import pytest

from orthogonal.fast_actions import parse_fast_action


def test_volume_media_commands() -> None:
    louder = parse_fast_action("Орто, сделай громче, пожалуйста!")
    assert louder is not None
    assert louder.tool == "media_key" and louder.args == {"action": "volume_up", "steps": 5}
    quieter = parse_fast_action("поставь потише")
    assert quieter is not None and quieter.args == {"action": "volume_down", "steps": 5}
    pause = parse_fast_action("поставь на паузу")
    assert pause is not None and pause.args["action"] == "play_pause"
    assert parse_fast_action("следующий трек").args["action"] == "next"  # type: ignore[union-attr]
    assert parse_fast_action("предыдущая песня").args["action"] == "prev"  # type: ignore[union-attr]
    assert parse_fast_action("выключи звук").args["action"] == "mute"  # type: ignore[union-attr]


def test_volume_down_variants_and_percent_steps() -> None:
    for phrase in (
        "Орто, понизь громкость",
        "Орто, прикрути звук",
        "Орто, громкость пониже",
        "убавить громкость",
        "сделай чуть потише",
    ):
        action = parse_fast_action(phrase)
        assert action is not None, phrase
        assert action.tool == "media_key"
        assert action.args["action"] == "volume_down"
        assert action.args["steps"] == 5
    percent = parse_fast_action("Орто, снизь громкость на 20 процентов")
    assert percent is not None
    assert percent.args == {"action": "volume_down", "steps": 10}
    percent_symbol = parse_fast_action("уменьши громкость на 30%")
    assert percent_symbol is not None
    assert percent_symbol.args == {"action": "volume_down", "steps": 15}


def test_open_url_and_site_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("orthogonal.fast_actions.resolve_app", lambda _name: None)
    url = parse_fast_action("открой https://example.com/page?x=1")
    assert url is not None and url.tool == "open_url"
    assert url.args["url"] == "https://example.com/page?x=1"
    domain = parse_fast_action("open example.com")
    assert domain is not None and domain.args["url"] == "https://example.com"
    site = parse_fast_action("открой сайт ютуб")
    assert site is not None and site.args["url"] == "https://www.youtube.com"


def test_open_folder_and_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "orthogonal.fast_actions.resolve_app",
        lambda name: "calc.exe" if name.casefold() == "калькулятор" else None,
    )
    folder = parse_fast_action("открой папку загрузки")
    assert folder is not None and folder.tool == "open_path"
    app = parse_fast_action("запусти калькулятор")
    assert app is not None and app.tool == "open_app" and app.args == {"name": "калькулятор"}


def test_type_text_preserves_case_and_questions_are_not_actions() -> None:
    typed = parse_fast_action("вставь текст Привет, Мир!")
    assert typed is not None and typed.tool == "type_text"
    assert typed.args == {"text": "Привет, Мир!"}
    assert parse_fast_action("какая столица Франции?") is None
    assert parse_fast_action("как сделать громче?") is None
