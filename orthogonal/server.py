"""JSON-RPC server exposed to the OpenCode plugin."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from orthogonal import __version__
from orthogonal.bonsai import BonsaiServer
from orthogonal.bridge import RpcBridge
from orthogonal.config import Settings, default_config_path, save_settings, update_settings
from orthogonal.deskdive import DeskDiveClient
from orthogonal.deskdive_tools import register_deskdive_tools
from orthogonal.errors import ToolDenied, ToolError
from orthogonal.hotkey import HotkeyListener
from orthogonal.notifier import StateNotifications
from orthogonal.orchestrator import Orchestrator
from orthogonal.protocol import ERR_BUSY, JSON, RpcError, ready_params
from orthogonal.settings_server import SettingsWebService, public_settings
from orthogonal.stt.hex import HexStt
from orthogonal.tools.registry import ToolRegistry
from orthogonal.tools.windows import register_windows_tools
from orthogonal.tts.registry import build_tts
from orthogonal.wakeword.detector import OrthogonalWakeWordDetector

log = logging.getLogger(__name__)


class OrthogonalServer:
    def __init__(
        self,
        peer: Any,
        settings: Settings,
        tools: ToolRegistry | None = None,
        settings_path: Path | None = None,
        stt: Any = None,
        tts: Any = None,
        notifier: Any = None,
        pill: Any = None,
        bridge: Any = None,
        enable_settings_server: bool = True,
    ) -> None:
        self.peer = peer
        self.settings = settings
        self.settings_path = settings_path or default_config_path()
        self.stop_event = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._hotkey_listener: HotkeyListener | None = None
        self._notifier = notifier
        self._pill = pill
        self._settings_server: SettingsWebService | None = None
        self._enable_settings_server = enable_settings_server
        self._wake_detector: OrthogonalWakeWordDetector | None = None
        self._wake_running = False
        self._warm_task: asyncio.Task[None] | None = None
        self._bonsai = BonsaiServer()
        self._state_notifications = StateNotifications(notifier) if notifier is not None else None
        self._deskdive: DeskDiveClient | None = None
        self.tools = tools if tools is not None else ToolRegistry()
        if not self.tools.list():
            register_windows_tools(self.tools)
            self._deskdive = register_deskdive_tools(self.tools)
        stt_provider = stt if stt is not None else HexStt(settings.hex_path)
        tts_provider = tts if tts is not None else build_tts(settings)
        self.bridge = bridge if bridge is not None else RpcBridge(peer)
        self.orchestrator = Orchestrator(
            settings=settings,
            stt=stt_provider,
            tts=tts_provider,
            bridge=self.bridge,
            tools=self.tools,
            emit_state=self._emit_state,
            auto_listen=True,
        )
        self._register_methods()

    async def _emit_state(self, snapshot: dict[str, Any]) -> None:
        await self._sync_wake(str(snapshot.get("phase") or "idle"))
        if self.settings.notify and self._state_notifications is not None:
            self._state_notifications.update(snapshot)
        if self._pill is not None:
            try:
                self._pill.update(snapshot)
            except Exception as err:  # noqa: BLE001 - pill must not break the voice pipeline
                log.warning("Pill update failed: %s", err)
        await self.peer.notify("state.changed", snapshot)

    def _register_methods(self) -> None:
        peer = self.peer
        peer.register("ping", self._ping)
        peer.register("get_state", lambda _p: self.orchestrator.snapshot())
        peer.register("get_settings", lambda _p: {"settings": self.settings.to_dict()})
        peer.register("set_settings", self._set_settings)
        peer.register("settings.open", self._open_settings)
        peer.register("ask", self._ask)
        peer.register("start_listening", lambda _p: self.orchestrator.start_listening())
        peer.register("stop_listening", lambda _p: self.orchestrator.stop_listening())
        peer.register("cancel", lambda _p: self.orchestrator.cancel())
        peer.register("confirm_response", self._confirm_response)
        peer.register("tool.call", self._tool_call)
        peer.register("shutdown", self._shutdown)

    def _ping(self, _params: JSON) -> JSON:
        return {"pong": True, "version": __version__}

    def _apply_settings_patch(self, patch: dict[str, Any]) -> Settings:
        new_settings = update_settings(self.settings, patch)
        try:
            save_settings(new_settings, self.settings_path)
        except OSError as err:
            log.warning("Failed to save settings: %s", err)
        self.settings = new_settings
        tts = build_tts(new_settings)
        self.orchestrator.set_runtime(new_settings, tts)
        self._start_hotkey()
        if self._pill is not None:
            try:
                self._pill.set_animation(new_settings.pill_animation)
                self._pill.set_hotkey(new_settings.hotkey)
            except Exception as err:  # noqa: BLE001 - pill must not break settings updates
                log.warning("Pill settings update failed: %s", err)
        if self._loop is not None and self._loop.is_running():
            self._loop.create_task(self._refresh_wake())
            self._loop.create_task(self._refresh_bonsai())
        return new_settings

    async def _set_settings(self, params: JSON) -> JSON:
        patch = params.get("patch")
        if not isinstance(patch, dict):
            raise RpcError(-32602, "patch должен быть объектом")
        new_settings = self._apply_settings_patch(patch)
        return {"settings": new_settings.to_dict()}

    def _apply_settings_from_web(self, patch: dict[str, Any]) -> Settings:
        loop = self._loop
        if loop is None or loop.is_closed():
            raise RuntimeError("Sidecar ещё не запущен")
        import concurrent.futures

        future: concurrent.futures.Future[Settings] = concurrent.futures.Future()

        def apply() -> None:
            try:
                future.set_result(self._apply_settings_patch(patch))
            except Exception as err:  # noqa: BLE001 - report failure back to HTTP thread
                future.set_exception(err)

        loop.call_soon_threadsafe(apply)
        return future.result(timeout=10.0)

    def _ensure_settings_server(self) -> SettingsWebService:
        if self._settings_server is None:
            self._settings_server = SettingsWebService(
                lambda: self.settings, self._apply_settings_from_web, port=17633
            )
        return self._settings_server

    async def _open_settings(self, _params: JSON) -> JSON:
        import webbrowser

        server = self._ensure_settings_server()
        webbrowser.open(server.url)
        return {"ok": True, "url": server.url, "settings": public_settings(self.settings)}

    async def _ask(self, params: JSON) -> JSON:
        text = params.get("text")
        if not isinstance(text, str):
            raise RpcError(-32602, "text должен быть строкой")
        mode = params.get("mode", "auto")
        if mode not in ("auto", "fast", "action"):
            raise RpcError(-32602, "mode должен быть auto, fast или action")
        result = await self.orchestrator.ask(text, mode)
        if not result.get("ok") and result.get("error") == "Ассистент занят предыдущим запросом":
            raise RpcError(ERR_BUSY, result["error"])
        return result

    async def _confirm_response(self, params: JSON) -> JSON:
        request_id = str(params.get("request_id", ""))
        if not self.bridge.resolve_confirm(request_id, bool(params.get("approved"))):
            return {"ok": False, "error": "Нет ожидающего подтверждения"}
        return {"ok": True}

    async def _tool_call(self, params: JSON) -> JSON:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise RpcError(-32602, "name должен быть строкой")
        args = params.get("args") or {}
        if not isinstance(args, dict):
            raise RpcError(-32602, "args должен быть объектом")
        try:
            result = await self.orchestrator.call_tool(name, args)
        except ToolDenied as err:
            return {"ok": False, "denied": True, "error": str(err)}
        except ToolError as err:
            return {"ok": False, "error": str(err)}
        return {"ok": True, "result": result}

    async def _shutdown(self, _params: JSON) -> JSON:
        # Let the JSON-RPC response flush before the stdio loop closes.
        asyncio.get_running_loop().call_later(0.05, self.stop_event.set)
        return {"ok": True}

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._start_hotkey()
        if self._enable_settings_server:
            try:
                self._ensure_settings_server()
            except OSError as err:
                log.warning("Settings server not started on 17633: %s", err)
        await self._refresh_bonsai()
        await self.peer.notify("ready", ready_params())
        await self._refresh_wake()
        warmup = getattr(self.orchestrator.tts, "warmup", None)
        if callable(warmup) and self.settings.speak:
            self._warm_task = asyncio.create_task(warmup())

    def _bonsai_enabled(self) -> bool:
        if self.settings.active_provider == "bonsai":
            return True
        return any(str(provider.get("id") or "") == "bonsai" for provider in self.settings.providers)

    async def _refresh_bonsai(self) -> None:
        if not self._bonsai_enabled():
            await asyncio.to_thread(self._bonsai.stop)
            return
        try:
            await asyncio.to_thread(self._bonsai.ensure_running)
        except Exception as err:  # noqa: BLE001 - local model is optional
            log.warning("Bonsai server unavailable: %s", err)

    async def _refresh_wake(self) -> None:
        if not self.settings.wake_enabled:
            if self._wake_running and self._wake_detector is not None:
                await self._wake_detector.stop()
            self._wake_running = False
            self._wake_detector = None
            return
        if self._wake_detector is None:
            try:
                self._wake_detector = OrthogonalWakeWordDetector(
                    event_dir=default_config_path().parent / "wake_events"
                )
            except Exception as err:  # noqa: BLE001 - wake word is optional
                log.warning("Wake word model unavailable: %s", err)
                return
        await self._sync_wake(str(self.orchestrator.snapshot().get("phase") or "idle"))

    async def _sync_wake(self, phase: str) -> None:
        detector = self._wake_detector
        if detector is None:
            return
        if phase == "idle":
            if not self._wake_running:
                self._wake_running = True
                try:
                    await detector.start(self._on_wake)
                except Exception as err:  # noqa: BLE001 - microphone may be unavailable
                    log.warning("Wake word listener failed: %s", err)
                    self._wake_running = False
        elif self._wake_running:
            self._wake_running = False
            try:
                await detector.stop()
            except Exception as err:  # noqa: BLE001 - wake word stop must not break pipeline
                log.debug("Wake word stop failed: %s", err)

    async def _on_wake(self) -> None:
        if str(self.orchestrator.snapshot().get("phase") or "idle") != "idle":
            return
        log.info("Wake word detected")
        await self.orchestrator.start_listening()

    def _start_hotkey(self) -> None:
        listener = self._hotkey_listener
        if listener is not None:
            listener.stop()
        self._hotkey_listener = None
        if not self.settings.hotkey:
            return
        listener = HotkeyListener(self.settings.hotkey, self._on_hotkey)
        if listener.start():
            self._hotkey_listener = listener

    def _on_hotkey(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        async def toggle() -> None:
            try:
                await self.orchestrator.toggle_listening()
            except Exception as err:  # noqa: BLE001 - hotkey callback must not crash the server
                log.warning("Hotkey toggle failed: %s", err)

        asyncio.run_coroutine_threadsafe(toggle(), loop)

    async def shutdown(self) -> None:
        warm_task = self._warm_task
        self._warm_task = None
        if warm_task is not None and not warm_task.done():
            warm_task.cancel()
            await asyncio.gather(warm_task, return_exceptions=True)
        if self._wake_running and self._wake_detector is not None:
            await self._wake_detector.stop()
            self._wake_running = False
        self._wake_detector = None
        listener = self._hotkey_listener
        self._hotkey_listener = None
        if listener is not None:
            listener.stop()
        await self.orchestrator.shutdown()
        await asyncio.to_thread(self._bonsai.stop)
        if self._deskdive is not None:
            await asyncio.to_thread(self._deskdive.close)
            self._deskdive = None
        close = getattr(self._notifier, "close", None)
        if callable(close):
            close()
        pill_close = getattr(self._pill, "close", None)
        if callable(pill_close):
            pill_close()
        if self._settings_server is not None:
            self._settings_server.close()
            self._settings_server = None
