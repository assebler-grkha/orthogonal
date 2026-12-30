"""Voice pipeline orchestrator: listen → STT → route → answer → TTS."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from orthogonal.audio_level import output_level
from orthogonal.bridge import Bridge
from orthogonal.config import Settings
from orthogonal.errors import SttError, ToolDenied, ToolError
from orthogonal.fast_actions import FastAction, parse_fast_action
from orthogonal.listening import ListeningMixin
from orthogonal.memory import ConversationMemory
from orthogonal.progress import ProgressContext, await_with_progress
from orthogonal.local_agent import run_local_agent
from orthogonal.providers import build_messages, chat_completion, find_provider
from orthogonal.reminders import ReminderManager, announce_reminder
from orthogonal.router import decide_route, mentions_opencode
from orthogonal.speech_capture import SPEECH_RMS
from orthogonal.state import Phase, State
from orthogonal.stt.base import SttProvider
from orthogonal.tools.desktop import focus_app_window
from orthogonal.tools.registry import ToolRegistry
from orthogonal.tts.base import TtsProvider
from orthogonal.tts.text import split_for_speech

log = logging.getLogger(__name__)

EmitState = Callable[[dict[str, Any]], Awaitable[None]]


class Orchestrator(ListeningMixin):
    def __init__(
        self,
        settings: Settings,
        stt: SttProvider,
        tts: TtsProvider,
        bridge: Bridge,
        tools: ToolRegistry | None = None,
        emit_state: EmitState | None = None,
        auto_listen: bool = False,
        capture_factory: Callable[[], Any] | None = None,
        pause_seconds: float = 1.2,
        snapshot_delay: float = 0.25,
        followup_timeout: float = 10.0,
        listen_timeout: float = 8.0,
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
        self._auto_listen = auto_listen
        self._capture_factory = capture_factory
        self._pause_seconds = max(0.05, pause_seconds)
        self._snapshot_delay = max(0.0, min(snapshot_delay, self._pause_seconds))
        self._followup_timeout = max(0.05, followup_timeout)
        self._listen_timeout = max(0.05, listen_timeout)
        self._followup_deadline: float | None = None
        self._capture: Any | None = None
        self._pending_capture: Any | None = None
        self._auto_active = False
        self._listen_task: asyncio.Task[Any] | None = None
        self._listen_dir: Path | None = None
        self._snapshot_task: asyncio.Task[str] | None = None
        self._snapshot_seq = 0
        self._reminders = ReminderManager(lambda message: announce_reminder(self, message))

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

    async def ask(self, text: str, mode: str = "auto", resume_listening: bool = False) -> dict[str, Any]:
        message = str(text or "").strip()
        if not message:
            return {"ok": False, "error": "Пустой запрос"}
        if self._busy():
            return {"ok": False, "error": "Ассистент занят предыдущим запросом"}
        explicit_action = mode == "action" or (mode == "auto" and self.settings.mode == "action")
        fast_action = None if explicit_action or mentions_opencode(message) else parse_fast_action(message)
        route = "fast" if fast_action is not None else decide_route(message, mode, self.settings.mode)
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
        self._task = asyncio.create_task(self._run_turn(turn, route, message, resume_listening, fast_action))
        return {"ok": True, "route": route, "turn": turn}

    async def _run_turn(
        self,
        turn: int,
        route: str,
        text: str,
        resume_listening: bool = False,
        fast_action: FastAction | None = None,
    ) -> None:
        resume = False
        try:
            history = self.memory.snapshot()
            if fast_action is not None:
                reply = await self._execute_fast_action(fast_action)
            else:
                if route == "fast":
                    work = asyncio.create_task(self._fast_reply(text, history))
                    restore_phase = Phase.THINKING
                else:
                    self.state.set_phase(Phase.ACTING)
                    await self._emit()
                    work = asyncio.create_task(self.bridge.run_action(text, history))
                    restore_phase = Phase.ACTING
                try:
                    ctx = ProgressContext(
                        self.settings, self.bridge, self.state, self.tts, self._emit, restore_phase
                    )
                    reply = await await_with_progress(work, text, turn, ctx)
                finally:
                    if not work.done():
                        work.cancel()
                        with contextlib.suppress(asyncio.CancelledError, Exception):
                            await work
            reply_text = str(reply or "").strip()
            if not reply_text:
                raise RuntimeError("Модель вернула пустой ответ")
            if self.state.turn_id != turn:
                return
            log.info("Orto reply (%s): %s", route, reply_text[:500])
            self.state.reply_text = reply_text
            self.state.partial = reply_text
            self.memory.add("user", text)
            self.memory.add("assistant", reply_text)
            if self.settings.speak:
                self.state.set_phase(Phase.SPEAKING)
                await self._emit()
                try:
                    await self._speak_streaming(reply_text, turn, barge_in=resume_listening)
                except Exception as err:  # noqa: BLE001 - TTS failure must not break the turn
                    log.warning("TTS failed: %s", err)
                self.state.partial = reply_text
            resume = resume_listening
            self.state.set_phase(Phase.IDLE)
            if not resume_listening:
                await self._emit()
        except asyncio.CancelledError:
            self.state.set_phase(Phase.IDLE)
            await self._emit()
            raise
        except Exception as err:  # noqa: BLE001 - surface any pipeline error to UI
            log.warning("Turn failed: %s", err)
            self.state.set_phase(Phase.ERROR)
            self.state.error = str(err) or "Неизвестная ошибка"
            await self._emit()
        finally:
            if not resume and self._pending_capture is not None:
                pending = self._pending_capture
                self._pending_capture = None
                with contextlib.suppress(Exception):
                    pending.stop()
            if self._task is asyncio.current_task():
                self._task = None
        if resume and self.state.turn_id == turn:
            await self.start_listening(followup=True)

    async def _execute_fast_action(self, action: FastAction) -> str:
        if action.tool == "reminder":
            seconds = int(action.args.get("seconds", 0))
            message = str(action.args.get("message") or "Напоминание")
            self._reminders.schedule(seconds, message)
            return action.reply
        self.state.set_phase(Phase.ACTING)
        await self._emit()
        try:
            result = await self.call_tool(action.tool, action.args)
        except ToolDenied:
            return "Отменил действие."
        except ToolError as err:
            return f"Не получилось: {err}"
        return action.reply or str(result)

    async def _fast_reply(self, text: str, history: list[dict[str, str]]) -> str:
        provider = (
            find_provider(self.settings.providers, self.settings.active_provider)
            if self.settings.active_provider != "opencode"
            else None
        )
        if provider is not None:
            if str(provider.get("id") or "") == "bonsai":
                available = {str(item.get("name") or "") for item in self.tools.list()}
                return await run_local_agent(
                    provider,
                    text,
                    history,
                    available,
                    self.call_tool,
                    self._reminders.schedule,
                    focus_window=focus_app_window,
                )
            return await chat_completion(provider, build_messages(text, history))
        return await self.bridge.fast_answer(text, history)

    async def _speak_streaming(self, reply_text: str, turn: int, barge_in: bool = False) -> None:
        capture: Any | None = None
        barge_event = asyncio.Event()
        monitor: asyncio.Task[Any] | None = None
        if barge_in and self._auto_listen:
            capture = self._open_capture()
            if capture is not None:
                self._pending_capture = capture
                monitor = asyncio.create_task(self._watch_barge_in(capture, barge_event))
        spoken: list[str] = []
        try:
            for sentence in split_for_speech(reply_text):
                if (
                    barge_event.is_set()
                    or self.state.turn_id != turn
                    or self.state.phase != Phase.SPEAKING.value
                ):
                    break
                self.state.partial = " ".join([*spoken, sentence])
                await self._emit()
                if barge_event.is_set():
                    break
                await self.tts.speak(sentence)
                if barge_event.is_set():
                    break
                spoken.append(sentence)
        except BaseException:
            if capture is not None and self._pending_capture is capture:
                self._pending_capture = None
                with contextlib.suppress(Exception):
                    capture.stop()
            raise
        finally:
            if monitor is not None and not monitor.done():
                monitor.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await monitor
            if capture is not None and self._pending_capture is capture:
                with contextlib.suppress(Exception):
                    capture.set_speech_rms(SPEECH_RMS)
                    if barge_event.is_set():
                        capture.trim(0.35)
                    else:
                        capture.reset()

    async def _watch_barge_in(self, capture: Any, barge_event: asyncio.Event) -> None:
        while not barge_event.is_set() and self.state.phase == Phase.SPEAKING.value:
            capture.set_speech_rms(SPEECH_RMS + 0.09 * output_level())
            seen, _last_loud = capture.activity()
            if seen:
                log.info("Barge-in detected during speech; stopping TTS")
                barge_event.set()
                with contextlib.suppress(Exception):
                    await self.tts.stop()
                capture.set_speech_rms(SPEECH_RMS)
                capture.trim(0.35)
                return
            await asyncio.sleep(0.05)

    async def start_listening(self, followup: bool = False) -> dict[str, Any]:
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
        pending = self._pending_capture
        self._pending_capture = None
        if self._auto_listen and self._start_auto_capture(pending):
            timeout = self._followup_timeout if followup else self._listen_timeout
            self._followup_deadline = time.monotonic() + timeout
            return {"ok": True}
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
        auto = self._auto_active
        capture: Any | None = None
        snapshot: asyncio.Task[str] | None = None
        if auto:
            capture, snapshot = self._detach_capture()
        try:
            if auto:
                text = await self._transcribe_capture(capture, snapshot) if capture is not None else ""
            else:
                text = await self.stt.stop_dictation()
        except Exception as err:  # noqa: BLE001 - SttError or provider failure
            self.state.set_phase(Phase.ERROR)
            self.state.error = str(err)
            await self._emit()
            return {"ok": False, "error": str(err)}
        finally:
            if auto:
                self._cleanup_listen_dir()
        if not text.strip():
            self.state.set_phase(Phase.IDLE)
            await self._emit()
            return {"ok": True, "text": "", "route": ""}
        self.state.user_text = text.strip()
        log.info("Voice query: %s", text.strip()[:500])
        result = await self.ask(text, "auto", resume_listening=True)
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
        pending = self._pending_capture
        self._pending_capture = None
        if pending is not None:
            with contextlib.suppress(Exception):
                pending.stop()
        if self._capture is not None or self._auto_active:
            self._cancel_capture()
        elif self.state.phase == Phase.LISTENING.value:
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
                    spec.effective_risk(payload),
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
        pending = self._pending_capture
        self._pending_capture = None
        if pending is not None:
            with contextlib.suppress(Exception):
                pending.stop()
        if self._capture is not None or self._auto_active:
            self._cancel_capture()
        elif self.state.phase == Phase.LISTENING.value:
            with contextlib.suppress(Exception):
                await self.stt.cancel_dictation()
        await self._reminders.shutdown()
        with contextlib.suppress(Exception):
            await self.tts.stop()


__all__ = ["Orchestrator", "SttError", "ToolError"]
