from __future__ import annotations

from orthogonal.pill_render import (
    ANSWER_SIZE,
    EXPANDED_SIZE,
    MARGIN,
    SMALL_SIZE,
    PillRenderer,
)


def _size(renderer: PillRenderer, snapshot: dict, now: float) -> tuple[int, int]:
    return renderer.render(snapshot, now).size


def test_renderer_switches_views_and_exposes_buttons() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    now = 100.0
    assert _size(renderer, {"phase": "idle", "turn_id": 0}, now) == (
        SMALL_SIZE[0] + 2 * MARGIN,
        SMALL_SIZE[1] + 2 * MARGIN,
    )
    assert renderer.button_at(MARGIN + 80, MARGIN + 120) is None
    assert renderer.frame_interval({"phase": "idle", "turn_id": 0}) > 0

    listening = {"phase": "listening", "turn_id": 0, "user_text": ""}
    size = _size(renderer, listening, now + 1)
    assert size == (EXPANDED_SIZE[0] + 2 * MARGIN, EXPANDED_SIZE[1] + 2 * MARGIN)
    assert renderer.button_at(MARGIN + 50, MARGIN + 154) == "finish"
    assert renderer.button_at(MARGIN + 210, MARGIN + 154) == "cancel"
    assert renderer.button_at(MARGIN + 420, MARGIN + 100) is None

    busy = {"phase": "thinking", "turn_id": 1}
    assert _size(renderer, busy, now + 2) == (
        SMALL_SIZE[0] + 2 * MARGIN,
        SMALL_SIZE[1] + 2 * MARGIN,
    )

    speaking = {"phase": "speaking", "turn_id": 1, "reply_text": "Ответ", "partial": "От"}
    assert _size(renderer, speaking, now + 3) == (
        ANSWER_SIZE[0] + 2 * MARGIN,
        ANSWER_SIZE[1] + 2 * MARGIN,
    )
    held = {"phase": "idle", "turn_id": 1, "reply_text": "Ответ"}
    assert _size(renderer, held, now + 4) == (
        ANSWER_SIZE[0] + 2 * MARGIN,
        ANSWER_SIZE[1] + 2 * MARGIN,
    )
    assert _size(renderer, held, now + 30) == (
        SMALL_SIZE[0] + 2 * MARGIN,
        SMALL_SIZE[1] + 2 * MARGIN,
    )


def test_renderer_shows_reply_when_idle_follows_busy_directly() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    now = 50.0
    assert _size(renderer, {"phase": "idle", "turn_id": 0}, now) == (
        SMALL_SIZE[0] + 2 * MARGIN,
        SMALL_SIZE[1] + 2 * MARGIN,
    )
    assert _size(renderer, {"phase": "thinking", "turn_id": 1}, now + 0.1) == (
        SMALL_SIZE[0] + 2 * MARGIN,
        SMALL_SIZE[1] + 2 * MARGIN,
    )
    reply = {"phase": "idle", "turn_id": 1, "reply_text": "Готово"}
    answer = (ANSWER_SIZE[0] + 2 * MARGIN, ANSWER_SIZE[1] + 2 * MARGIN)
    assert _size(renderer, reply, now + 0.2) == answer
    assert _size(renderer, reply, now + 9.0) == answer
    small = (SMALL_SIZE[0] + 2 * MARGIN, SMALL_SIZE[1] + 2 * MARGIN)
    assert _size(renderer, reply, now + 20.0) == small
    assert _size(renderer, reply, now + 21.0) == small


def test_renderer_renders_all_five_animations() -> None:
    for animation in ("line", "dots", "border", "sonar", "orb"):
        renderer = PillRenderer(animation, "Ctrl+Alt+Space")
        listening = {"phase": "listening", "turn_id": 1, "user_text": "привет"}
        first = renderer.render(listening, 10.0)
        second = renderer.render(listening, 10.2)
        assert first.size == second.size
        assert first.tobytes() != second.tobytes()
        raw = renderer.encode(first)
        assert len(raw) == first.size[0] * first.size[1] * 4


def test_idle_ambient_animation_changes_frame() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    idle = {"phase": "idle", "turn_id": 0}
    first = renderer.render(idle, 10.0)
    second = renderer.render(idle, 10.25)
    assert first.size == second.size
    assert first.tobytes() != second.tobytes()
