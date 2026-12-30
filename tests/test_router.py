from __future__ import annotations

import pytest

from orthogonal.router import decide_route, mentions_opencode


@pytest.mark.parametrize(
    "text",
    [
        "какая столица Франции?",
        "Привет",
        "переведи слово apple",
        "быстро: сколько времени?",
        "открой https://example.com",
        "запусти браузер",
        "покажи файлы проекта",
        "найди в deja прошлые решения",
        "сделай рефакторинг модуля",
        "а" * 221,
    ],
)
def test_quick_questions_go_fast(text: str) -> None:
    assert decide_route(text) == "fast"


@pytest.mark.parametrize(
    "text",
    [
        "через ОпенКод найди в deja прошлые решения",
        "OpenCode, покажи файлы проекта",
        "в опенкоде открой пример",
        "через open code посмотри на экран",
    ],
)
def test_explicit_opencode_mention_goes_action(text: str) -> None:
    assert mentions_opencode(text) is True
    assert decide_route(text) == "action"


@pytest.mark.parametrize(
    "text",
    [
        "через DeskDive кликни по кнопке",
        "ДескДрайв, посмотри на экран",
    ],
)
def test_deskdive_mention_stays_fast_for_local_tools(text: str) -> None:
    assert mentions_opencode(text) is False
    assert decide_route(text) == "fast"


def test_explicit_modes_override() -> None:
    assert decide_route("открой файл", mode="fast") == "fast"
    assert decide_route("привет", mode="action") == "action"
    assert decide_route("через ОпенКод привет", mode="fast") == "fast"
    assert decide_route("привет", default_mode="action") == "action"
    assert decide_route("привет", default_mode="fast") == "fast"
