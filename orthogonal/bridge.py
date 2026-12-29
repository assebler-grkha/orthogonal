"""Bridge from the sidecar to the OpenCode plugin side."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from orthogonal.rpc import JsonRpcPeer


class Bridge(Protocol):
    async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str: ...
    async def run_action(self, text: str, history: list[dict[str, str]]) -> str: ...
    async def confirm(self, text: str, tool: str, args: dict[str, Any], risk: str) -> bool: ...


class RpcBridge:
    def __init__(self, peer: JsonRpcPeer) -> None:
        self._peer = peer
        self._confirm_seq = 0
        self._pending_confirms: dict[str, asyncio.Future[bool]] = {}

    async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str:
        result = await self._peer.call("opencode.fast_answer", {"text": text, "history": history})
        return _extract_text(result)

    async def run_action(self, text: str, history: list[dict[str, str]]) -> str:
        result = await self._peer.call("opencode.action", {"text": text, "history": history}, timeout=600.0)
        return _extract_text(result)

    async def confirm(self, text: str, tool: str, args: dict[str, Any], risk: str) -> bool:
        self._confirm_seq += 1
        request_id = f"confirm-{self._confirm_seq}"
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending_confirms[request_id] = future
        try:
            result = await self._peer.call(
                "ui.confirm",
                {"request_id": request_id, "text": text, "tool": tool, "args": args, "risk": risk},
            )
            if isinstance(result, dict) and "approved" in result:
                return bool(result["approved"])
            return await asyncio.wait_for(future, timeout=300.0)
        except Exception:  # noqa: BLE001 - confirmation must fail closed
            return False
        finally:
            self._pending_confirms.pop(request_id, None)

    def resolve_confirm(self, request_id: str, approved: bool) -> bool:
        future = self._pending_confirms.pop(request_id, None)
        if future is None or future.done():
            return False
        future.set_result(approved)
        return True


def _extract_text(result: Any) -> str:
    if isinstance(result, dict):
        text = result.get("text", "")
        return str(text) if text is not None else ""
    if result is None:
        return ""
    return str(result)
