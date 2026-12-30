"""DeskDive MCP client and Orto fast-action tools."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from orthogonal.errors import ToolError
from orthogonal.tools.registry import ToolRegistry, ToolSpec

log = logging.getLogger(__name__)

_DEFAULT_EXE = Path(
    r"C:\Users\Gregory\Downloads\deskdive-x86_64-pc-windows-msvc\deskdive.exe"
)  # AGENT:HARDCODE [deskdive]: default DeskDive install path for this machine.
_PROTOCOL_VERSION = "2024-11-05"


def find_deskdive() -> Path:
    candidates = [
        os.environ.get("ORTHOGONAL_DESKDIVE"),
        str(_DEFAULT_EXE),
        shutil.which("deskdive.exe"),
        shutil.which("deskdive"),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return path
    raise ToolError("DeskDive не найден")


class DeskDiveClient:
    """Persistent stdio MCP client for the single DeskDive runtime owner."""

    def __init__(self, exe_path: str | Path | None = None, timeout: float = 30.0) -> None:
        self._exe_path = Path(exe_path) if exe_path else None
        self._timeout = timeout
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=20)
        self._seq = 0

    def _start(self) -> None:
        exe = self._exe_path if self._exe_path is not None else find_deskdive()
        if not exe.is_file():
            raise ToolError(f"DeskDive не найден: {exe}")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            proc = subprocess.Popen(
                [str(exe), "mcp", "--headless"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=flags,
            )
        except OSError as err:
            raise ToolError(f"Не удалось запустить DeskDive: {err}") from err
        lines: queue.Queue[str | None] = queue.Queue()
        stderr: deque[str] = deque(maxlen=20)
        self._proc = proc
        self._lines = lines
        self._stderr = stderr
        threading.Thread(target=self._pump_stdout, args=(proc, lines), daemon=True).start()
        threading.Thread(target=self._pump_stderr, args=(proc, stderr), daemon=True).start()
        self._request(
            "initialize",
            {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "orthogonal", "version": "1.0"},
            },
        )
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

    @staticmethod
    def _pump_stdout(proc: subprocess.Popen[str], lines: queue.Queue[str | None]) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    @staticmethod
    def _pump_stderr(proc: subprocess.Popen[str], stderr: deque[str]) -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            stderr.append(line.strip())

    def _write(self, message: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise ToolError("DeskDive MCP завершён")
        try:
            proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            proc.stdin.flush()
        except OSError as err:
            raise ToolError(f"DeskDive MCP недоступен: {err}") from err

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        request_id = self._seq
        self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        end = time.monotonic() + self._timeout
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise ToolError("DeskDive MCP не ответил вовремя")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty as err:
                raise ToolError("DeskDive MCP не ответил вовремя") from err
            if line is None:
                tail = " | ".join(self._stderr)[-400:]
                raise ToolError(f"DeskDive MCP завершился: {tail}".strip())
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if message.get("id") != request_id:
                continue
            error = message.get("error")
            if error:
                text = error.get("message") if isinstance(error, dict) else str(error)
                raise ToolError(f"DeskDive: {text}")
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    def _ensure_started(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            return
        self._shutdown_locked()
        self._start()

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> str:
        with self._lock:
            self._ensure_started()
            result = self._request("tools/call", {"name": name, "arguments": arguments or {}})
            content = result.get("content")
            texts = [
                str(item.get("text") or "")
                for item in content or []
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            text = "\n".join(part for part in texts if part.strip())
            if result.get("isError"):
                detail = text or json.dumps(result.get("structuredContent") or {}, ensure_ascii=False)
                raise ToolError(f"DeskDive: {detail[:600]}")
            if text:
                return text
            structured = result.get("structuredContent")
            if structured:
                return json.dumps(structured, ensure_ascii=False)
            return "Готово"

    def _shutdown_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError as err:
                log.debug("DeskDive stdin close failed: %s", err)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)

    def close(self) -> None:
        with self._lock:
            self._shutdown_locked()


def compact_observation(text: str, limit: int = 80) -> str:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text[:4000]
    semantic = data.get("semantic") if isinstance(data, dict) else None
    if not isinstance(semantic, dict):
        return text[:4000]
    nodes = semantic.get("nodes")
    compact_nodes: list[dict[str, Any]] = []
    if isinstance(nodes, list):
        for node in nodes:
            if not isinstance(node, dict):
                continue
            name = node.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            bounds = node.get("bounds")
            compact_nodes.append(
                {
                    "id": node.get("id"),
                    "name": name[:120],
                    "role": node.get("role"),
                    "bounds": bounds if isinstance(bounds, dict) else None,
                }
            )
            if len(compact_nodes) >= limit:
                break
    result: dict[str, Any] = {
        "window": semantic.get("window"),
        "truncated": semantic.get("truncated") or len(compact_nodes) >= limit,
        "nodes": compact_nodes,
    }
    return json.dumps(result, ensure_ascii=False)


def observation_points(text: str) -> dict[int, dict[str, float]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    semantic = data.get("semantic") if isinstance(data, dict) else None
    if not isinstance(semantic, dict):
        return {}
    nodes = semantic.get("nodes")
    if not isinstance(nodes, list):
        return {}
    root: dict[str, Any] | None = None
    for node in nodes:
        if not isinstance(node, dict):
            continue
        bounds = node.get("bounds")
        if (
            isinstance(bounds, dict)
            and bounds.get("width", 0) > 0
            and bounds.get("height", 0) > 0
            and node.get("parent") is None
        ):
            root = bounds
            break
    if root is None:
        return {}
    root_x = float(root.get("x", 0))
    root_y = float(root.get("y", 0))
    root_w = float(root.get("width", 0)) or 1.0
    root_h = float(root.get("height", 0)) or 1.0
    points: dict[int, dict[str, float]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_id = node.get("id")
        bounds = node.get("bounds")
        if not isinstance(node_id, int) or not isinstance(bounds, dict):
            continue
        width = float(bounds.get("width", 0))
        height = float(bounds.get("height", 0))
        if width <= 0 or height <= 0:
            continue
        x = (float(bounds.get("x", 0)) + width / 2.0 - root_x) / root_w
        y = (float(bounds.get("y", 0)) + height / 2.0 - root_y) / root_h
        points[node_id] = {"x": round(min(1.0, max(0.0, x)), 4), "y": round(min(1.0, max(0.0, y)), 4)}
    return points


def _target(args: dict[str, Any], node_points: dict[int, dict[str, float]] | None = None) -> dict[str, Any]:
    node = args.get("node")
    if isinstance(node, str) and node.isdigit():
        node = int(node)
    if isinstance(node, int) and not isinstance(node, bool):
        point = (node_points or {}).get(node)
        if point is not None:
            return {"point": point}
        return {"node": node}
    point = args.get("point")
    if isinstance(point, dict):
        x = point.get("x")
        y = point.get("y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            return {"point": {"x": float(x), "y": float(y)}}
    raise ToolError("Укажите node из desktop_observe или point {x,y} (0..1)")


def deskdive_action_payload(
    args: dict[str, Any],
    node_points: dict[int, dict[str, float]] | None = None,
) -> dict[str, Any]:
    action = str(args.get("action") or "").strip().lower()

    def target() -> dict[str, Any]:
        return _target(args, node_points)

    def click() -> dict[str, Any]:
        return {
            "action": {
                "click": {
                    "target": target(),
                    "button": str(args.get("button") or "left"),
                    "count": max(1, int(args.get("count") or 1)),
                }
            }
        }

    def scroll() -> dict[str, Any]:
        delta = int(args.get("delta") or 0)
        if delta == 0:
            raise ToolError("Укажите delta прокрутки")
        return {"action": {"scroll": {"target": target(), "delta": delta}}}

    def type_text() -> dict[str, Any]:
        text = str(args.get("text") or "")
        if not text:
            raise ToolError("Укажите текст для ввода")
        return {"action": {"text": text}}

    def key() -> dict[str, Any]:
        chord = args.get("chord")
        if not isinstance(chord, list) or not chord:
            raise ToolError("Укажите chord списком клавиш")
        return {"action": {"key": {"chord": [str(item) for item in chord]}}}

    handlers: dict[str, Callable[[], dict[str, Any]]] = {
        "click": click,
        "move": lambda: {"action": {"move": {"target": target()}}},
        "inspect": lambda: {"action": {"inspect": {"target": target()}}},
        "scroll": scroll,
        "type": type_text,
        "key": key,
        "wait": lambda: {"action": {"wait": {"secs": max(0, int(args.get("seconds") or 0)), "nanos": 0}}},
    }
    handler = handlers.get(action)
    if handler is None:
        raise ToolError(f"Неизвестное действие DeskDive: {action}")
    return handler()


class _DeskDiveTools:
    def __init__(self, client: DeskDiveClient) -> None:
        self.client = client
        self._fresh = False
        self._points: dict[int, dict[str, float]] = {}

    def observe_sync(self) -> str:
        text = self.client.call_tool("desktop_observe", {"include_image": False})
        self._fresh = True
        self._points = observation_points(text)
        return compact_observation(text)

    def act_sync(self, args: dict[str, Any]) -> str:
        payload = deskdive_action_payload(args, self._points)
        if not self._fresh:
            text = self.client.call_tool("desktop_observe", {"include_image": False})
            self._points = observation_points(text)
            payload = deskdive_action_payload(args, self._points)
        try:
            result = self.client.call_tool("desktop_act", payload)
        finally:
            self._fresh = False
        try:
            observation = self.observe_sync()
        except ToolError as err:
            observation = f"Не удалось обновить экран: {err}"
        return f"Результат: {result[:800]}\nЭкран: {observation}"


def register_deskdive_tools(
    registry: ToolRegistry,
    client: DeskDiveClient | None = None,
) -> DeskDiveClient | None:
    if client is None:
        try:
            find_deskdive()
        except ToolError:
            log.info("DeskDive not installed; desktop tools skipped")
            return None
        client = DeskDiveClient()
    tools = _DeskDiveTools(client)

    async def observe(_args: dict[str, Any]) -> str:
        return await asyncio.to_thread(tools.observe_sync)

    async def act(args: dict[str, Any]) -> str:
        return await asyncio.to_thread(tools.act_sync, args)

    registry.register(
        ToolSpec(
            name="desktop_observe",
            description="Посмотреть текущий экран: список элементов интерфейса с id, именами и ролями.",
            risk="safe",
            handler=observe,
        )
    )
    registry.register(
        ToolSpec(
            name="desktop_act",
            description="Выполнить действие на экране через DeskDive: click, move, type, key, scroll, inspect, wait.",
            risk="dangerous",
            handler=act,
        )
    )
    return client


__all__ = [
    "DeskDiveClient",
    "compact_observation",
    "deskdive_action_payload",
    "find_deskdive",
    "observation_points",
    "register_deskdive_tools",
]
