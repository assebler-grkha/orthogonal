"""Assistant state exposed to the UI pill."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class Phase(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    ACTING = "acting"
    SPEAKING = "speaking"
    ERROR = "error"


@dataclass
class State:
    phase: str = Phase.IDLE.value
    turn_id: int = 0
    user_text: str = ""
    reply_text: str = ""
    partial: str = ""
    route: str = ""
    error: str = ""
    permission: str = ""

    def set_phase(self, phase: Phase) -> None:
        self.phase = phase.value

    def snapshot(self) -> dict[str, Any]:
        return asdict(self)
