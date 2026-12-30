"""Standalone Orthogonal runtime: no OpenCode plugin, TinyASR STT, Bonsai LLM."""

from __future__ import annotations

import asyncio
import logging
import sys
from typing import Any

from orthogonal.config import Settings
from orthogonal.server import OrthogonalServer
from orthogonal.stt.tinyasr import TinyAsrStt

log = logging.getLogger(__name__)

DEFAULT_BONSAI_PROVIDER: dict[str, str] = {
    "id": "bonsai",
    "name": "Ternary Bonsai 2B",
    "base_url": "http://127.0.0.1:8099/v1",
    "api_key": "",
    "model": "ternary-bonsai-2-2b",
}


class SilentPeer:
    """No-op RPC peer for standalone operation (no OpenCode plugin)."""

    def register(self, method: str, handler: Any) -> None:
        return None

    async def notify(self, method: str, params: Any = None) -> None:
        return None

    async def call(self, method: str, params: Any = None, timeout: float = 120.0) -> Any:
        raise RuntimeError(f"OpenCode RPC недоступен в standalone-режиме: {method}")


def prepare_standalone_settings(settings: Settings) -> Settings:
    """Ensure Bonsai is available and selected without OpenCode provider."""
    providers = [dict(item) for item in settings.providers]
    if not any(str(item.get("id") or "") == "bonsai" for item in providers):
        providers.append(dict(DEFAULT_BONSAI_PROVIDER))
    active = settings.active_provider
    if active == "opencode" or not any(str(item.get("id") or "") == active for item in providers):
        active = "bonsai"
    data = settings.to_dict()
    data["providers"] = providers
    data["active_provider"] = active
    return Settings.from_dict(data)


def _confirm_box(text: str, tool: str, args: dict[str, Any], risk: str) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    message = text or tool
    message += f"\n\nИнструмент: {tool}"
    if args:
        message += f"\nАргументы: {str(args)[:400]}"
    message += f"\nРиск: {risk or 'не указан'}\n\nПодтвердить действие?"
    flags = 0x00000004 | 0x00000030 | 0x00000100 | 0x00040000 | 0x00010000
    try:
        result = ctypes.windll.user32.MessageBoxW(None, message, "Orthogonal", flags)
    except Exception as err:  # noqa: BLE001 - fail closed on dialog errors
        log.warning("Standalone confirmation dialog failed: %s", err)
        return False
    return result == 6


class StandaloneBridge:
    """Local confirmation and error responses instead of the OpenCode plugin bridge."""

    async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str:
        raise RuntimeError("Внешний провайдер не настроен для standalone-режима")

    async def run_action(self, text: str, history: list[dict[str, str]]) -> str:
        return "OpenCode недоступен в standalone-сборке. Используйте локальные инструменты и Bonsai."

    async def confirm(self, text: str, tool: str, args: dict[str, Any], risk: str) -> bool:
        return await asyncio.to_thread(_confirm_box, text, tool, args, risk)


def build_standalone_server(
    settings: Settings,
    *,
    notifier: Any = None,
    pill: Any = None,
    stt: Any = None,
) -> OrthogonalServer:
    settings = prepare_standalone_settings(settings)
    stt_provider = stt or TinyAsrStt(
        model_path=settings.tinyasr_model,
        cli_path=settings.tinyasr_cli,
        language=settings.tinyasr_language,
        backend=settings.tinyasr_backend,
        threads=settings.tinyasr_threads,
    )
    return OrthogonalServer(
        SilentPeer(),
        settings,
        stt=stt_provider,
        notifier=notifier,
        pill=pill,
        bridge=StandaloneBridge(),
        enable_settings_server=False,
    )


async def run_standalone_server(server: OrthogonalServer) -> int:
    log.info(
        "Standalone mode started: provider=%s, STT=TinyASR (%s), OpenCode not required",
        server.settings.active_provider,
        server.orchestrator.stt,
    )
    await server.start()
    try:
        await server.stop_event.wait()
    finally:
        await server.shutdown()
    return 0


async def run_standalone(
    settings: Settings,
    *,
    notifier: Any = None,
    pill: Any = None,
    stt: Any = None,
) -> int:
    server = build_standalone_server(settings, notifier=notifier, pill=pill, stt=stt)
    return await run_standalone_server(server)


__all__ = [
    "DEFAULT_BONSAI_PROVIDER",
    "SilentPeer",
    "StandaloneBridge",
    "build_standalone_server",
    "prepare_standalone_settings",
    "run_standalone",
    "run_standalone_server",
]
