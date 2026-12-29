from __future__ import annotations

import pytest

from orthogonal.router import decide_route


@pytest.mark.parametrize(
    "text",
    ["какая столица Франции?", "Привет", "переведи слово apple", "быстро: сколько времени?"],
)
def test_quick_questions_go_fast(text: str) -> None:
    assert decide_route(text) == "fast"


@pytest.mark.parametrize(
    "text",
    [
        "открой https://example.com",
        "запусти браузер",
        "вставь текст в окно",
        "покажи файлы проекта",
        "найди в deja прошлые решения",
        "сделай рефакторинг модуля",
    ],
)
def test_actions_go_action(text: str) -> None:
    assert decide_route(text) == "action"


def test_explicit_modes_override() -> None:
    assert decide_route("открой файл", mode="fast") == "fast"
    assert decide_route("привет", mode="action") == "action"
    assert decide_route("привет", default_mode="action") == "action"
    assert decide_route("привет", default_mode="fast") == "fast"


def test_long_text_goes_action() -> None:
    assert decide_route("а" * 221) == "action"
