from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from orthogonal.rpc import JsonRpcPeer, StreamTransport

ROOT = Path(__file__).resolve().parents[1]


class ChildClient:
    def __init__(self, peer: JsonRpcPeer) -> None:
        self.peer = peer
        self.ready = asyncio.Event()
        self.states: list[dict] = []
        self.fast_calls: list[dict] = []
        self.action_calls: list[dict] = []
        peer.on("ready", lambda _p: self.ready.set())
        peer.on("state.changed", lambda p: self.states.append(p))
        peer.register("opencode.fast_answer", self._fast_answer)
        peer.register("opencode.action", self._action)
        peer.register("ui.confirm", self._ui_confirm)
        self.confirm_requests: list[dict] = []
        self._run_task: asyncio.Task | None = None

    async def start(self) -> None:
        self._run_task = asyncio.create_task(self.peer.run())

    async def stop(self) -> None:
        if self._run_task:
            self._run_task.cancel()
            await asyncio.gather(self._run_task, return_exceptions=True)

    async def _fast_answer(self, params: dict) -> dict:
        self.fast_calls.append(params)
        return {"text": "Быстрый ответ"}

    async def _action(self, params: dict) -> dict:
        self.action_calls.append(params)
        return {"text": "Действие выполнено"}

    async def _ui_confirm(self, params: dict) -> dict:
        self.confirm_requests.append(params)
        return {"pending": True}


async def _wait_for_phase(client: ChildClient, phase: str, turn: int = 0, timeout: float = 5.0) -> dict:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        for item in reversed(client.states):
            if item.get("phase") == phase and (turn == 0 or item.get("turn_id") == turn):
                return item
        await asyncio.sleep(0.02)
    raise AssertionError(f"Phase {phase!r} not observed; states={client.states}")


@pytest.mark.asyncio
async def test_stdio_server_end_to_end(tmp_path) -> None:
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "speak": False,
                "notify": False,
                "conversation_limit": 5,
                "wake_enabled": False,
                "tts_provider": "none",
            }
        ),
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["ORTHOGONAL_CONFIG"] = str(config)
    env["ORTHOGONAL_PILL"] = "0"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "orthogonal",
        "serve",
        cwd=str(ROOT),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    assert proc.stdin and proc.stdout and proc.stderr
    peer = JsonRpcPeer(StreamTransport(proc.stdout, proc.stdin))
    client = ChildClient(peer)
    await client.start()
    try:
        await asyncio.wait_for(client.ready.wait(), timeout=5)
        pong = await peer.call("ping")
        assert pong["pong"] is True
        state = await peer.call("get_state")
        assert state["phase"] == "idle"
        settings = await peer.call("get_settings")
        assert settings["settings"]["speak"] is False

        result = await peer.call("ask", {"text": "какая столица Франции?", "mode": "auto"})
        assert result == {"ok": True, "route": "fast", "turn": 1}
        idle = await _wait_for_phase(client, "idle", turn=1)
        assert idle["user_text"] == "какая столица Франции?"
        assert idle["reply_text"] == "Быстрый ответ"
        assert client.fast_calls[0]["text"] == "какая столица Франции?"
        assert client.fast_calls[0]["history"] == []

        result = await peer.call(
            "ask", {"text": "через ОпенКод найди в deja прошлые решения", "mode": "auto"}
        )
        assert result["ok"] is True and result["route"] == "action"
        idle = await _wait_for_phase(client, "idle", turn=2)
        assert idle["reply_text"] == "Действие выполнено"
        assert client.action_calls[0]["text"] == "через ОпенКод найди в deja прошлые решения"
        assert client.action_calls[0]["history"] == [
            {"role": "user", "text": "какая столица Франции?"},
            {"role": "assistant", "text": "Быстрый ответ"},
        ]
        assert not any(p["phase"] == "speaking" for p in client.states)

        patched = await peer.call(
            "set_settings", {"patch": {"confirm_mode": "all", "pill_animation": "border"}}
        )
        assert patched["settings"]["confirm_mode"] == "all"
        assert patched["settings"]["pill_animation"] == "border"
        saved = json.loads(config.read_text(encoding="utf-8"))
        assert saved["confirm_mode"] == "all"
        assert saved["pill_animation"] == "border"

        tool_task = asyncio.create_task(
            peer.call("tool.call", {"name": "open_url", "args": {"url": "https://example.com"}})
        )
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5
        while not client.confirm_requests and loop.time() < deadline:
            await asyncio.sleep(0.02)
        assert client.confirm_requests, "ui.confirm was not requested"
        request_id = client.confirm_requests[0]["request_id"]
        response = await peer.call("confirm_response", {"request_id": request_id, "approved": False})
        assert response == {"ok": True}
        denied = await asyncio.wait_for(tool_task, timeout=5)
        assert denied["ok"] is False and denied["denied"] is True
        unknown = await peer.call("confirm_response", {"request_id": "missing", "approved": True})
        assert unknown["ok"] is False

        patched = await peer.call("set_settings", {"patch": {"confirm_mode": "never"}})
        assert patched["settings"]["confirm_mode"] == "never"

        shutdown = await peer.call("shutdown")
        assert shutdown == {"ok": True}
        await asyncio.wait_for(proc.wait(), timeout=5)
        assert proc.returncode == 0
    finally:
        await client.stop()
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
