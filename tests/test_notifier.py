from __future__ import annotations

from orthogonal.notifier import StateNotifications


class FakeNotifier:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def notify(self, title: str, message: str) -> None:
        self.messages.append((title, message))


def test_spoken_reply_is_shown_once() -> None:
    fake = FakeNotifier()
    states = StateNotifications(fake)
    for phase, reply in (
        ("idle", ""),
        ("listening", ""),
        ("transcribing", ""),
        ("thinking", ""),
        ("speaking", "Ответ"),
        ("speaking", "Ответ"),
        ("idle", "Ответ"),
    ):
        states.update({"phase": phase, "turn_id": 1, "reply_text": reply})
    assert fake.messages == [
        ("Орто", "Слушаю..."),
        ("Орто", "Думаю..."),
        ("Орто", "Ответ"),
    ]


def test_reply_without_tts_is_shown() -> None:
    fake = FakeNotifier()
    states = StateNotifications(fake)
    states.update({"phase": "thinking", "turn_id": 2, "reply_text": ""})
    states.update({"phase": "idle", "turn_id": 2, "reply_text": "Ответ"})
    assert fake.messages == [("Орто", "Думаю..."), ("Орто", "Ответ")]


def test_no_speech_and_error_are_shown() -> None:
    fake = FakeNotifier()
    states = StateNotifications(fake)
    states.update({"phase": "listening", "turn_id": 0})
    states.update({"phase": "transcribing", "turn_id": 0})
    states.update({"phase": "idle", "turn_id": 0})
    states.update({"phase": "thinking", "turn_id": 3})
    states.update({"phase": "error", "turn_id": 3, "error": "Сбой"})
    assert fake.messages == [
        ("Орто", "Слушаю..."),
        ("Орто", "Речь не распознана."),
        ("Орто", "Думаю..."),
        ("Орто: ошибка", "Сбой"),
    ]
