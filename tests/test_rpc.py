from __future__ import annotations

import asyncio

import pytest

from orthogonal.protocol import ERR_METHOD_NOT_FOUND, RpcError
from orthogonal.rpc import JsonRpcPeer


class MemoryTransport:
    def __init__(self) -> None:
        self.incoming: asyncio.Queue[bytes] = asyncio.Queue()
        self.sent = bytearray()

    async def readline(self) -> bytes:
        return await self.incoming.get()

    async def write(self, data: bytes) -> None:
        self.sent.extend(data)


class PairedTransport:
    def __init__(self) -> None:
        self.a_to_b: asyncio.Queue[bytes] = asyncio.Queue()
        self.b_to_a: asyncio.Queue[bytes] = asyncio.Queue()
        self._closed = False

    async def close(self) -> None:
        self._closed = True
        await self.a_to_b.put(b"")
        await self.b_to_a.put(b"")


class Side:
    def __init__(self, incoming: asyncio.Queue[bytes], outgoing: asyncio.Queue[bytes], closed_check) -> None:
        self.incoming = incoming
        self.outgoing = outgoing
        self._closed_check = closed_check

    async def readline(self) -> bytes:
        while True:
            if not self.incoming.empty():
                return self.incoming.get_nowait()
            if self._closed_check():
                return b""
            await asyncio.sleep(0.005)

    async def write(self, data: bytes) -> None:
        self.outgoing.put_nowait(data)


@pytest.mark.asyncio
async def test_bidirectional_call_and_notifications() -> None:
    bus = PairedTransport()
    a = JsonRpcPeer(Side(bus.b_to_a, bus.a_to_b, lambda: bus._closed))
    b = JsonRpcPeer(Side(bus.a_to_b, bus.b_to_a, lambda: bus._closed))
    seen: list[str] = []

    b.register("sum", lambda params: params["x"] + params["y"])
    b.on("event", lambda params: seen.append(params["value"]))
    a.register("ask_back", lambda params: f"echo:{params['v']}")

    async def ask_from_b() -> str:
        await asyncio.sleep(0.01)
        return await b.call("ask_back", {"v": "hi"})

    tasks = [asyncio.create_task(a.run()), asyncio.create_task(b.run()), asyncio.create_task(ask_from_b())]
    try:
        assert await a.call("sum", {"x": 2, "y": 3}, timeout=2) == 5
        await a.notify("event", {"value": "ping"})
        assert await asyncio.wait_for(tasks[2], timeout=2) == "echo:hi"
        await asyncio.sleep(0.05)
        assert seen == ["ping"]
        with pytest.raises(RpcError) as err:
            await a.call("missing", {}, timeout=2)
        assert err.value.code == ERR_METHOD_NOT_FOUND
    finally:
        for task in tasks[:2]:
            task.cancel()
        await asyncio.gather(*tasks[:2], return_exceptions=True)
