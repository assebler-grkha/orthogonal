"""Wake word detector interface (model «Орто» is trained separately)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

WakeCallback = Callable[[], Awaitable[None]]


class WakeWordDetector(Protocol):
    async def start(self, on_wake: WakeCallback) -> None: ...
    async def stop(self) -> None: ...


class NullWakeWordDetector:
    # AGENT:STUB [wakeword]: «Орто» model is trained separately on the owner's GPU.
    async def start(self, on_wake: WakeCallback) -> None:
        return None

    async def stop(self) -> None:
        return None
