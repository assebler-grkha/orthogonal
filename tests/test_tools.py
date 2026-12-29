from __future__ import annotations

from datetime import datetime

import pytest

from orthogonal.errors import ToolDenied, ToolError
from orthogonal.tools.desktop import register_desktop_tools
from orthogonal.tools.registry import ToolRegistry, ToolSpec
from orthogonal.tools.windows import register_windows_tools


def make_registry() -> tuple[ToolRegistry, list[str]]:
    registry = ToolRegistry()
    executed: list[str] = []

    async def safe_handler(args):
        executed.append(f"safe:{args.get('x', '')}")
        return "ok-safe"

    async def danger_handler(args):
        executed.append(f"danger:{args.get('x', '')}")
        return "ok-danger"

    registry.register(ToolSpec("safe", "safe tool", "safe", safe_handler))
    registry.register(ToolSpec("danger", "danger tool", "dangerous", danger_handler))
    return registry, executed


@pytest.mark.asyncio
async def test_confirm_mode_dangerous_blocks_dangerous_only() -> None:
    registry, executed = make_registry()
    confirmations: list[str] = []

    async def deny(spec, _args):
        confirmations.append(spec.name)
        return False

    assert await registry.call("safe", {}, confirm=deny, confirm_mode="dangerous") == "ok-safe"
    with pytest.raises(ToolDenied):
        await registry.call("danger", {}, confirm=deny, confirm_mode="dangerous")
    assert confirmations == ["danger"]
    assert executed == ["safe:"]


@pytest.mark.asyncio
async def test_confirm_mode_all_and_never() -> None:
    registry, executed = make_registry()

    async def approve(_spec, _args):
        return True

    assert await registry.call("safe", {"x": "1"}, confirm=approve, confirm_mode="all") == "ok-safe"
    assert await registry.call("danger", {"x": "2"}, confirm=None, confirm_mode="never") == "ok-danger"
    with pytest.raises(ToolDenied):
        await registry.call("danger", {}, confirm=None, confirm_mode="dangerous")
    assert executed == ["safe:1", "danger:2"]


@pytest.mark.asyncio
async def test_unknown_tool_raises() -> None:
    registry = ToolRegistry()
    with pytest.raises(ToolError):
        await registry.call("missing", {}, confirm_mode="never")


@pytest.mark.asyncio
async def test_windows_tools_with_fakes() -> None:
    opened: list[str] = []
    keys: list[str] = []
    registry = ToolRegistry()
    register_windows_tools(
        registry,
        opener=opened.append,
        media_key=keys.append,
        type_text=lambda _t: None,
        app_resolver=lambda name: "calc.exe" if name == "калькулятор" else None,
    )
    assert (
        await registry.call("open_url", {"url": "https://example.com"}, confirm_mode="never")
        == "Открыл https://example.com"
    )
    with pytest.raises(ToolError):
        await registry.call("open_url", {"url": "javascript:alert(1)"}, confirm_mode="never")
    await registry.call("media_key", {"action": "play_pause"}, confirm_mode="never")
    await registry.call("media_key", {"action": "volume_up", "steps": 3}, confirm_mode="never")
    assert (
        await registry.call("open_app", {"name": "калькулятор"}, confirm_mode="never") == "Открыл калькулятор"
    )
    with pytest.raises(ToolError):
        await registry.call("open_app", {"name": "неизвестное"}, confirm_mode="never")
    assert opened == ["https://example.com", "calc.exe"]
    assert keys == ["play_pause", "volume_up", "volume_up", "volume_up"]


@pytest.mark.asyncio
async def test_desktop_tools_with_fakes() -> None:
    calls: list[str] = []
    registry = ToolRegistry()
    register_desktop_tools(
        registry,
        window_fn=lambda action: f"window:{action}",
        close_fn=lambda: "closed",
        screenshot_fn=lambda: "shot",
        lock_fn=lambda: calls.append("lock"),
        clipboard_get_fn=lambda: "  текст ",
        clipboard_clear_fn=lambda: calls.append("clear"),
        now_fn=lambda: datetime(2026, 12, 30, 15, 5),
    )
    assert (
        await registry.call("window_control", {"action": "minimize"}, confirm_mode="never")
        == "window:minimize"
    )
    assert await registry.call("window_close", {}, confirm_mode="never") == "closed"
    assert await registry.call("screenshot", {}, confirm_mode="never") == "shot"
    assert await registry.call("lock_screen", {}, confirm_mode="never") == "Экран заблокирован"
    assert await registry.call("clipboard_get", {}, confirm_mode="never") == "текст"
    assert await registry.call("clipboard_clear", {}, confirm_mode="never") == "Очистил буфер обмена"
    assert (
        await registry.call("time_date", {"kind": "time"}, confirm_mode="never") == "Сейчас 15 часов 5 минут"
    )
    assert (
        await registry.call("time_date", {"kind": "date"}, confirm_mode="never")
        == "Сегодня среда, 30 декабря 2026 года"
    )
    with pytest.raises(ToolError):
        await registry.call("window_control", {"action": "invalid"}, confirm_mode="never")
    assert calls == ["lock", "clear"]
