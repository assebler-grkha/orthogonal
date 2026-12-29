from __future__ import annotations

from orthogonal.pill_render import TRANSITION_SECONDS, PillRenderer
from orthogonal.pill_theme import ACTIVE_SIZE, MARGIN, SMALL_SIZE


def _frame(size: tuple[int, int, int]) -> tuple[int, int]:
    return (size[0] + 2 * MARGIN, size[1] + 2 * MARGIN)


def _size(renderer: PillRenderer, snapshot: dict, now: float) -> tuple[int, int]:
    return renderer.render(snapshot, now).size


def test_renderer_compact_idle_and_fixed_active_size_with_buttons() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    now = 100.0
    idle_frame = _frame(SMALL_SIZE)
    active_frame = _frame(ACTIVE_SIZE)
    assert _size(renderer, {"phase": "idle", "turn_id": 0}, now) == idle_frame
    assert renderer.button_at(MARGIN + 80, MARGIN + 107) is None
    assert renderer.frame_interval({"phase": "idle", "turn_id": 0}) > 0

    listening = {"phase": "listening", "turn_id": 0, "user_text": ""}
    _size(renderer, listening, now + 1)
    assert _size(renderer, listening, now + 1.4) == active_frame
    assert renderer.button_at(MARGIN + 50, MARGIN + 107) == "finish"
    assert renderer.button_at(MARGIN + 190, MARGIN + 107) == "cancel"
    assert renderer.button_at(MARGIN + 300, MARGIN + 70) is None

    busy = {"phase": "thinking", "turn_id": 1}
    assert _size(renderer, busy, now + 2.4) == active_frame
    assert renderer.button_at(MARGIN + 50, MARGIN + 107) is None

    speaking = {"phase": "speaking", "turn_id": 1, "reply_text": "Ответ", "partial": "От"}
    assert _size(renderer, speaking, now + 3.4) == active_frame
    held = {"phase": "idle", "turn_id": 1, "reply_text": "Ответ"}
    assert _size(renderer, held, now + 4) == active_frame
    _size(renderer, held, now + 30)
    assert _size(renderer, held, now + 30.4) == idle_frame


def test_renderer_shows_reply_when_idle_follows_busy_directly() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    busy = renderer.render({"phase": "thinking", "turn_id": 1}, 50.0)
    reply = {"phase": "idle", "turn_id": 1, "reply_text": "Готово"}
    answer = renderer.render(reply, 50.2)
    assert answer.size == busy.size == _frame(ACTIVE_SIZE)
    assert answer.tobytes() != busy.tobytes()


def test_renderer_renders_all_five_animations() -> None:
    for animation in ("line", "dots", "border", "sonar", "orb"):
        renderer = PillRenderer(animation, "Ctrl+Alt+Space")
        listening = {"phase": "listening", "turn_id": 1, "user_text": "привет"}
        first = renderer.render(listening, 10.0)
        second = renderer.render(listening, 10.2)
        assert first.size == second.size == _frame(ACTIVE_SIZE)
        assert first.tobytes() != second.tobytes()
        raw = renderer.encode(first)
        assert len(raw) == first.size[0] * first.size[1] * 4


def test_idle_ambient_animation_changes_frame() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    idle = {"phase": "idle", "turn_id": 0}
    first = renderer.render(idle, 10.0)
    second = renderer.render(idle, 10.25)
    assert first.size == second.size == _frame(SMALL_SIZE)
    assert first.tobytes() != second.tobytes()


def test_renderer_reacts_to_voice_level() -> None:
    for animation in ("line", "dots", "border", "sonar", "orb"):
        renderer = PillRenderer(animation, "Ctrl+Alt+Space")
        quiet = {"phase": "listening", "turn_id": 1, "user_text": "привет", "level": 0.0}
        loud = {**quiet, "level": 1.0}
        assert renderer.render(quiet, 5.0).tobytes() != renderer.render(loud, 5.0).tobytes()


def test_renderer_morphs_idle_to_active_and_crossfades_active_states() -> None:
    renderer = PillRenderer("dots", "Ctrl+Alt+Space")
    idle_frame = _frame(SMALL_SIZE)
    active_frame = _frame(ACTIVE_SIZE)
    renderer.render({"phase": "idle", "turn_id": 0}, 10.0)
    listening = {"phase": "listening", "turn_id": 1, "user_text": "привет"}
    start = renderer.render(listening, 11.0)
    assert start.size == idle_frame
    assert renderer.frame_interval(listening) == 1 / 30
    mid = renderer.render(listening, 11.0 + TRANSITION_SECONDS * 0.5)
    assert idle_frame[0] < mid.size[0] < active_frame[0]
    assert idle_frame[1] < mid.size[1] < active_frame[1]
    assert mid.tobytes() != start.tobytes()
    done = renderer.render(listening, 11.0 + TRANSITION_SECONDS + 0.05)
    assert done.size == active_frame

    busy = {"phase": "thinking", "turn_id": 1}
    busy_start = renderer.render(busy, 12.0)
    busy_mid = renderer.render(busy, 12.0 + TRANSITION_SECONDS * 0.5)
    assert busy_start.size == busy_mid.size == active_frame
    assert busy_start.tobytes() != busy_mid.tobytes()
