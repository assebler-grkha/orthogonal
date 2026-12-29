"""Background timers and proactive reminders."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from orthogonal.state import Phase

log = logging.getLogger(__name__)


class ReminderManager:
    def __init__(self, announce: Callable[[str], Awaitable[None]]) -> None:
        self._announce = announce
        self._tasks: set[asyncio.Task[None]] = set()

    def __len__(self) -> int:
        return len(self._tasks)

    def schedule(self, seconds: int, message: str) -> None:
        task = asyncio.create_task(self._run(max(1, int(seconds)), message))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, seconds: int, message: str) -> None:
        try:
            await asyncio.sleep(seconds)
            await self._announce(message)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - reminder must not kill listener
            log.warning("Reminder failed: %s", err)

    async def shutdown(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()


async def announce_reminder(orch: Any, message: str) -> None:
    while orch._busy():
        await asyncio.sleep(0.2)
    state = orch.state
    if state.phase != Phase.IDLE.value:
        await orch.cancel()
    text = f"Напоминание: {message}"
    state.reply_text = text
    state.partial = text
    state.set_phase(Phase.SPEAKING)
    await orch._emit()
    try:
        if orch.settings.speak:
            await orch.tts.speak(text)
    except Exception as err:  # noqa: BLE001 - TTS failure must not break reminder
        log.warning("Reminder TTS failed: %s", err)
    state.set_phase(Phase.IDLE)
    await orch._emit()


__all__ = ["ReminderManager", "announce_reminder"]
