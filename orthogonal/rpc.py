"""Bidirectional JSON-RPC 2.0 peer over a line-oriented transport."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
import threading
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from orthogonal.protocol import (
    ERR_INTERNAL,
    ERR_INVALID_PARAMS,
    ERR_METHOD_NOT_FOUND,
    JSON,
    RpcError,
    error_response,
    notification,
    request,
    response,
)

log = logging.getLogger(__name__)


class Transport(Protocol):
    async def readline(self) -> bytes: ...
    async def write(self, data: bytes) -> None: ...


class StdioTransport:
    """Line transport over stdin/stdout; stdout is reserved for JSON-RPC."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._loop = asyncio.get_running_loop()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self) -> None:
        try:
            while True:
                line = sys.stdin.buffer.readline()
                if not line:
                    break
                self._loop.call_soon_threadsafe(self._queue.put_nowait, line)
        except Exception as err:  # noqa: BLE001 - stdin closed or invalid
            log.debug("stdin reader stopped: %s", err)
        finally:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._queue.put_nowait, b"")

    async def readline(self) -> bytes:
        return await self._queue.get()

    async def write(self, data: bytes) -> None:
        with self._lock:
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()


class StreamTransport:
    """Line transport over asyncio streams (used by tests and pipes)."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer

    async def readline(self) -> bytes:
        return await self._reader.readline()

    async def write(self, data: bytes) -> None:
        self._writer.write(data)
        await self._writer.drain()


Handler = Callable[[JSON], Awaitable[Any] | Any]


class JsonRpcPeer:
    def __init__(self, transport: Transport) -> None:
        self._transport = transport
        self._handlers: dict[str, Handler] = {}
        self._notify_handlers: dict[str, Handler] = {}
        self._pending: dict[int | str, asyncio.Future[Any]] = {}
        self._seq = 0
        self._write_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[Any]] = set()

    def register(self, method: str, handler: Handler) -> None:
        self._handlers[method] = handler

    def on(self, method: str, handler: Handler) -> None:
        self._notify_handlers[method] = handler

    async def call(self, method: str, params: JSON | None = None, timeout: float = 120.0) -> Any:
        self._seq += 1
        req_id = self._seq
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = future
        try:
            await self._send(request(req_id, method, params))
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError as err:
            raise RpcError(ERR_INTERNAL, f"Timeout calling {method}") from err
        finally:
            self._pending.pop(req_id, None)

    async def notify(self, method: str, params: JSON | None = None) -> None:
        await self._send(notification(method, params))

    async def _send(self, msg: JSON) -> None:
        data = json.dumps(msg, ensure_ascii=False).encode("utf-8") + b"\n"
        async with self._write_lock:
            await self._transport.write(data)

    async def run(self) -> None:
        try:
            while True:
                line = await self._transport.readline()
                if not line:
                    break
                text = line.strip()
                if not text:
                    continue
                try:
                    msg = json.loads(text.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as err:
                    log.warning("Malformed JSON-RPC line: %s", err)
                    continue
                if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                    log.warning("Ignoring non-JSON-RPC message")
                    continue
                self._route(msg)
        finally:
            await self.close()

    def _spawn(self, coro: Awaitable[Any]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _route(self, msg: JSON) -> None:
        if "method" in msg:
            if "id" in msg:
                self._spawn(self._handle_request(msg))
            else:
                self._spawn(self._handle_notification(msg))
            return
        req_id = msg.get("id")
        future = self._pending.pop(req_id, None)
        if future is None or future.done():
            return
        if "error" in msg and isinstance(msg["error"], dict):
            err = msg["error"]
            future.set_exception(
                RpcError(
                    int(err.get("code", ERR_INTERNAL)), str(err.get("message", "RPC error")), err.get("data")
                )
            )
        else:
            future.set_result(msg.get("result"))

    async def _handle_request(self, msg: JSON) -> None:
        req_id = msg.get("id")
        method = msg.get("method")
        handler = self._handlers.get(method) if isinstance(method, str) else None
        if handler is None:
            await self._safe_send(error_response(req_id, ERR_METHOD_NOT_FOUND, f"Method not found: {method}"))
            return
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            await self._safe_send(error_response(req_id, ERR_INVALID_PARAMS, "Params must be an object"))
            return
        try:
            result = handler(params)
            if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                result = await result
            await self._safe_send(response(req_id, result))
        except RpcError as err:
            await self._safe_send(error_response(req_id, err.code, err.message, err.data))
        except Exception as err:  # noqa: BLE001 - convert to JSON-RPC error
            log.exception("Unhandled error in %s", method)
            await self._safe_send(error_response(req_id, ERR_INTERNAL, str(err)))

    async def _handle_notification(self, msg: JSON) -> None:
        method = msg.get("method")
        handler = self._notify_handlers.get(method) if isinstance(method, str) else None
        if handler is None:
            return
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            return
        try:
            result = handler(params)
            if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                await result
        except Exception:  # noqa: BLE001 - notifications never reply
            log.exception("Unhandled error in notification %s", method)

    async def _safe_send(self, msg: JSON) -> None:
        try:
            await self._send(msg)
        except Exception as err:  # noqa: BLE001 - peer may already be closed
            log.warning("Failed to send JSON-RPC message: %s", err)

    async def close(self) -> None:
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
