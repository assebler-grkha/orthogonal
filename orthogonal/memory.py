"""Short dialogue memory: last N messages."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Message:
    role: str
    text: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "text": self.text}


class ConversationMemory:
    def __init__(self, limit: int = 5) -> None:
        self._messages: deque[Message] = deque(maxlen=max(1, limit))

    def add(self, role: str, text: str) -> None:
        if text.strip():
            self._messages.append(Message(role=role, text=text))

    def snapshot(self) -> list[dict[str, str]]:
        return [message.to_dict() for message in self._messages]

    def clear(self) -> None:
        self._messages.clear()
