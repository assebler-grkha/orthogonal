"""Voice pipeline orchestrator: listen → STT → route → answer → TTS."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from orthogonal.bridge import Bridge
from orthogonal.config import Settings
from orthogonal.errors import SttError, ToolError
from orthogonal.memory import ConversationMemory
from orthogonal.providers import build_messages, chat_completion, find_provider
from orthogonal.router import decide_route
from orthogonal.state import Phase, State
from orthogonal.stt.base import SttProvider
from orthogonal.tools.registry import ToolRegistry
from orthogonal.tts.base import TtsProvider
from orthogonal.tts.text import split_for_speech

log = logging.getLogger(__name__)

EmitState = Callable[[dict[str, Any]], Awaitable[None]]


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        stt: SttProvider,
        tts: TtsProvider,
        bridge: Bridge,
        tools: ToolRegistry | None = None,
        emit_state: EmitState | None = None,
    ) -> None:
        self.settings = settings
        self.stt = stt
        self.tts = tts
        self.bridge = bridge
        self.tools = tools or ToolRegistry()
        self.state = State()
        self.memory = ConversationMemory(settings.conversation_limit)
        self._emit_state = emit_state
        self._task: asyncio.Task[Any] | None = None

    def set_runtime(self, settings: Settings, tts: TtsProvider) -> None:
        old_limit = self.settings.conversation_limit
        self.settings = settings
        self.tts = tts
        if old_limit != settings.conversation_limit:
            self.memory = ConversationMemory(settings.conversation_limit)

    def snapshot(self) -> dict[str, Any]:
        return self.state.snapshot()

    async def _emit(self) -> None:
        if self._emit_state is not None:
            await self._emit_state(self.snapshot())

    def _busy(self) -> bool:
        return self._task is not None and not self._task.done()

    async def ask(self, text: str, mode: str = "auto") -> dict[str, Any]:
        message = str(text or "").strip()
        if not message:
            return {"ok": False, "error": "Пустой запрос"}
        if self._busy():
            return {"ok": False, "error": "Ассистент занят предыдущим запросом"}
        route = decide_route(message, mode, self.settings.mode)
        self.state.turn_id += 1
        turn = self.state.turn_id
        self.state.user_text = message
        self.state.reply_text = ""
        self.state.partial = ""
        self.state.error = ""
        self.state.permission = ""
        self.state.route = route
        self.state.set_phase(Phase.THINKING)
        await self._emit()
        self._task = asyncio.create_task(self._run_turn(turn, route, message))
        return {"ok": True, "route": route, "turn": turn}

    async def _run_turn(self, turn: int, route: str, text: str) -> None:
        try:
            history = self.memory.snapshot()
            if route == "fast":
                provider = (
                    find_provider(self.settings.providers, self.settings.active_provider)
                    if self.settings.active_provider != "opencode"
                    else None
                )
                if provider is not None:
                    reply = await chat_completion(provider, build_messages(text, history))
                else:
                    reply = await self.bridge.fast_answer(text, history)
            else:
                self.state.set_phase(Phase.ACTING)
                await self._emit()
                reply = await self.bridge.run_action(text, history)
            reply_text = str(reply or "").strip()
            if not reply_text:
                raise RuntimeError("Модель вернула пустой ответ")
            if self.state.turn_id != turn:
                return
            self.state.reply_text = reply_text
            self.state.partial = reply_text
            self.memory.add("user", text)
            self.memory.add("assistant", reply_text)
            if self.settings.speak:
                self.state.set_phase(Phase.SPEAKING)
                await self._emit()
                try:
                    await self._speak_streaming(reply_text, turn)
                except Exception as err:  # noqa: BLE001 - TTS failure must not break the turn
                    log.warning("TTS failed: %s", err)
                self.state.partial = reply_text
            self.state.set_phase(Phase.IDLE)
            await self._emit()
        except asyncio.CancelledError:
            self.state.set_phase(Phase.IDLE)
            await self._emit()
            raise
        except Exception as err:  # noqa: BLE001 - surface any pipeline error to UI
            self.state.set_phase(Phase.ERROR)
            self.state.error = str(err) or "Неизвестная ошибка"
            await self._emit()
        finally:
            if self._task is asyncio.current_task():
                self._task = None

    async def _speak_streaming(self, reply_text: str, turn: int) -> None:
        spoken: list[str] = []
        for sentence in split_for_speech(reply_text):
            if self.state.turn_id != turn or self.state.phase != Phase.SPEAKING.value:
                return
            self.state.partial = " ".join([*spoken, sentence])
            await self._emit()
            await self.tts.speak(sentence)
            spoken.append(sentence)

    async def start_listening(self) -> dict[str, Any]:
        if self._busy():
            return {"ok": False, "error": "Ассистент занят предыдущим запросом"}
        if self.state.phase != Phase.IDLE.value:
            return {"ok": False, "error": "Ассистент уже слушает"}
        self.state.set_phase(Phase.LISTENING)
        self.state.error = ""
        self.state.user_text = ""
        self.state.reply_text = ""
        self.state.route = ""
        await self._emit()
        try:
            await self.stt.start_dictation()
        except Exception as err:  # noqa: BLE001 - SttError or provider failure
            self.state.set_phase(Phase.ERROR)
            self.state.error = str(err)
            await self._emit()
            return {"ok": False, "error": str(err)}
        return {"ok": True}

    async def stop_listening(self) -> dict[str, Any]:
        if self.state.phase != Phase.LISTENING.value:
            return {"ok": False, "error": "Запись не активна"}
        self.state.set_phase(Phase.TRANSCRIBING)
        await self._emit()
        try:
            text = await self.stt.stop_dictation()
        except Exception as err:  # noqa: BLE001 - SttError or provider failure
            self.state.set_phase(Phase.ERROR)
            self.state.error = str(err)
            await self._emit()
            return {"ok": False, "error": str(err)}
        if not text.strip():
            self.state.set_phase(Phase.IDLE)
            await self._emit()
            return {"ok": True, "text": "", "route": ""}
        self.state.user_text = text.strip()
        result = await self.ask(text, "auto")
        result["text"] = text.strip()
        return result

    async def toggle_listening(self) -> dict[str, Any]:
        if self.state.phase == Phase.LISTENING.value:
            return await self.stop_listening()
        if self.state.phase == Phase.IDLE.value and not self._busy():
            return await self.start_listening()
        return {"ok": False, "error": "Ассистент сейчас занят"}

    async def cancel(self) -> dict[str, Any]:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        with contextlib.suppress(Exception):
            await self.tts.stop()
        if self.state.phase == Phase.LISTENING.value:
            with contextlib.suppress(Exception):
                await self.stt.cancel_dictation()
        self.state.set_phase(Phase.IDLE)
        self.state.permission = ""
        await self._emit()
        return {"ok": True}

    async def call_tool(self, name: str, args: dict[str, Any]) -> str:
        async def confirm(spec: Any, payload: dict[str, Any]) -> bool:
            self.state.permission = spec.name
            await self._emit()
            try:
                return await self.bridge.confirm(
                    f"Подтвердить действие {spec.name}?",
                    spec.name,
                    payload,
                    spec.risk,
                )
            finally:
                self.state.permission = ""
                await self._emit()

        return await self.tools.call(name, args, confirm=confirm, confirm_mode=self.settings.confirm_mode)

    async def shutdown(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        if self.state.phase == Phase.LISTENING.value:
            with contextlib.suppress(Exception):
                await self.stt.cancel_dictation()
        with contextlib.suppress(Exception):
            await self.tts.stop()


__all__ = ["Orchestrator", "SttError", "ToolError"]
