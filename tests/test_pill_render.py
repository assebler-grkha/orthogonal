from __future__ import annotations

from orthogonal.pill_render import TRANSITION_SECONDS, PillRenderer
from orthogonal.pill_theme import MARGIN, PILL_SIZE


def _frame_size() -> tuple[int, int]:
    return (PILL_SIZE[0] + 2 * MARGIN, PILL_SIZE[1] + 2 * MARGIN)


def _size(renderer: PillRenderer, snapshot: dict, now: float) -> tuple[int, int]:
    return renderer.render(snapshot, now).size


def test_renderer_keeps_fixed_size_and_exposes_buttons() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    now = 100.0
    frame_size = _frame_size()
    assert _size(renderer, {"phase": "idle", "turn_id": 0}, now) == frame_size
    assert renderer.button_at(MARGIN + 80, MARGIN + 107) is None
    assert renderer.frame_interval({"phase": "idle", "turn_id": 0}) > 0

    listening = {"phase": "listening", "turn_id": 0, "user_text": ""}
    _size(renderer, listening, now + 1)
    assert _size(renderer, listening, now + 1.4) == frame_size
    assert renderer.button_at(MARGIN + 50, MARGIN + 107) == "finish"
    assert renderer.button_at(MARGIN + 190, MARGIN + 107) == "cancel"
    assert renderer.button_at(MARGIN + 300, MARGIN + 70) is None

    busy = {"phase": "thinking", "turn_id": 1}
    assert _size(renderer, busy, now + 2.4) == frame_size
    assert renderer.button_at(MARGIN + 50, MARGIN + 107) is None

    speaking = {"phase": "speaking", "turn_id": 1, "reply_text": "Ответ", "partial": "От"}
    assert _size(renderer, speaking, now + 3.4) == frame_size
    held = {"phase": "idle", "turn_id": 1, "reply_text": "Ответ"}
    assert _size(renderer, held, now + 4) == frame_size
    assert _size(renderer, held, now + 30.4) == frame_size


def test_renderer_shows_reply_when_idle_follows_busy_directly() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    busy = renderer.render({"phase": "thinking", "turn_id": 1}, 50.0)
    reply = {"phase": "idle", "turn_id": 1, "reply_text": "Готово"}
    answer = renderer.render(reply, 50.2)
    assert answer.size == busy.size == _frame_size()
    assert answer.tobytes() != busy.tobytes()


def test_renderer_renders_all_five_animations() -> None:
    for animation in ("line", "dots", "border", "sonar", "orb"):
        renderer = PillRenderer(animation, "Ctrl+Alt+Space")
        listening = {"phase": "listening", "turn_id": 1, "user_text": "привет"}
        first = renderer.render(listening, 10.0)
        second = renderer.render(listening, 10.2)
        assert first.size == second.size == _frame_size()
        assert first.tobytes() != second.tobytes()
        raw = renderer.encode(first)
        assert len(raw) == first.size[0] * first.size[1] * 4


def test_idle_ambient_animation_changes_frame() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    idle = {"phase": "idle", "turn_id": 0}
    first = renderer.render(idle, 10.0)
    second = renderer.render(idle, 10.25)
    assert first.size == second.size == _frame_size()
    assert first.tobytes() != second.tobytes()


def test_renderer_reacts_to_voice_level() -> None:
    for animation in ("line", "dots", "border", "sonar", "orb"):
        renderer = PillRenderer(animation, "Ctrl+Alt+Space")
        quiet = {"phase": "listening", "turn_id": 1, "user_text": "привет", "level": 0.0}
        loud = {**quiet, "level": 1.0}
        assert renderer.render(quiet, 5.0).tobytes() != renderer.render(loud, 5.0).tobytes()


def test_renderer_crossfades_states_without_resizing() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    frame_size = _frame_size()
    renderer.render({"phase": "idle", "turn_id": 0}, 10.0)
    listening = {"phase": "listening", "turn_id": 1, "user_text": "привет"}
    start = renderer.render(listening, 11.0)
    assert start.size == frame_size
    assert renderer.frame_interval(listening) == 1 / 30
    mid = renderer.render(listening, 11.0 + TRANSITION_SECONDS * 0.5)
    assert mid.size == frame_size
    assert mid.tobytes() != start.tobytes()
    done = renderer.render(listening, 11.0 + TRANSITION_SECONDS + 0.05)
    assert done.size == frame_size
    assert done.tobytes() != mid.tobytes()
