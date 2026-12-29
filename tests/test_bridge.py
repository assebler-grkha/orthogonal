from __future__ import annotations

import asyncio

import pytest

from orthogonal.bridge import RpcBridge


class FakePeer:
    def __init__(self, result: object) -> None:
        self.result = result
        self.calls: list[tuple[str, dict]] = []

    async def call(self, method: str, params: dict | None = None, timeout: float = 120.0) -> object:
        self.calls.append((method, params or {}))
        return self.result


@pytest.mark.asyncio
async def test_confirm_accepts_sync_ui_answer() -> None:
    peer = FakePeer({"approved": True})
    bridge = RpcBridge(peer)  # type: ignore[arg-type]
    assert await bridge.confirm("Точно?", "open_url", {"url": "https://x.y"}, "safe") is True
    method, params = peer.calls[0]
    assert method == "ui.confirm"
    assert params["request_id"] == "confirm-1"
    assert params["tool"] == "open_url"


@pytest.mark.asyncio
async def test_confirm_waits_for_confirm_response_when_pending() -> None:
    peer = FakePeer({"pending": True})
    bridge = RpcBridge(peer)  # type: ignore[arg-type]
    task = asyncio.create_task(bridge.confirm("Точно?", "type_text", {"text": "hi"}, "dangerous"))
    await asyncio.sleep(0)
    request_id = peer.calls[0][1]["request_id"]
    assert bridge.resolve_confirm("unknown", True) is False
    assert bridge.resolve_confirm(request_id, True) is True
    assert await asyncio.wait_for(task, timeout=1) is True
    assert bridge.resolve_confirm(request_id, True) is False


@pytest.mark.asyncio
async def test_confirm_fails_closed_on_transport_error() -> None:
    class BrokenPeer(FakePeer):
        async def call(self, method: str, params: dict | None = None, timeout: float = 120.0) -> object:
            raise RuntimeError("pipe closed")

    bridge = RpcBridge(BrokenPeer({}))  # type: ignore[arg-type]
    assert await bridge.confirm("Точно?", "type_text", {}, "dangerous") is False
