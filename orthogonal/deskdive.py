"""DeskDive MCP client."""

from __future__ import annotations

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
from pathlib import Path
from typing import Any

from orthogonal.errors import ToolError
from orthogonal.tools.registry import ToolResult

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
            texts: list[str] = []
            images: list[str] = []
            for item in content or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    texts.append(str(item.get("text") or ""))
                elif item.get("type") == "image" and item.get("data"):
                    mime = str(item.get("mimeType") or "image/jpeg")
                    images.append(f"data:{mime};base64,{item['data']}")
            text = "\n".join(part for part in texts if part.strip())
            if result.get("isError"):
                detail = text or json.dumps(result.get("structuredContent") or {}, ensure_ascii=False)
                raise ToolError(f"DeskDive: {detail[:600]}")
            if text:
                return ToolResult(text, tuple(images))
            structured = result.get("structuredContent")
            if structured:
                return ToolResult(json.dumps(structured, ensure_ascii=False), tuple(images))
            return ToolResult("Готово", tuple(images))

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


__all__ = ["DeskDiveClient", "find_deskdive"]
