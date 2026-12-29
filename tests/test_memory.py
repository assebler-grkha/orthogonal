from __future__ import annotations

from orthogonal.memory import ConversationMemory


def test_keeps_only_last_five_messages() -> None:
    memory = ConversationMemory(5)
    for index in range(4):
        memory.add("user", f"u{index}")
        memory.add("assistant", f"a{index}")
    snapshot = memory.snapshot()
    assert snapshot == [
        {"role": "assistant", "text": "a1"},
        {"role": "user", "text": "u2"},
        {"role": "assistant", "text": "a2"},
        {"role": "user", "text": "u3"},
        {"role": "assistant", "text": "a3"},
    ]


def test_clear_and_empty_text_ignored() -> None:
    memory = ConversationMemory(5)
    memory.add("user", "   ")
    assert memory.snapshot() == []
    memory.add("user", "привет")
    memory.clear()
    assert memory.snapshot() == []
