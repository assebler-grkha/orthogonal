"""JSON-RPC 2.0 message helpers and constants."""

from __future__ import annotations

from typing import Any

from orthogonal import __version__

JSON = dict[str, Any]

ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603

ERR_PROVIDER_UNAVAILABLE = 1001
ERR_BUSY = 1002
ERR_CANCELLED = 1003
ERR_DENIED = 1004

PROTOCOL_VERSION = "1"


class RpcError(Exception):
    """Error carrying a JSON-RPC error code."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def request(request_id: int | str, method: str, params: JSON | None = None) -> JSON:
    msg: JSON = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        msg["params"] = params
    return msg


def notification(method: str, params: JSON | None = None) -> JSON:
    msg: JSON = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    return msg


def response(request_id: int | str, result: Any) -> JSON:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def error_response(request_id: int | str | None, code: int, message: str, data: Any = None) -> JSON:
    err: JSON = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": err}


def ready_params() -> JSON:
    return {"version": __version__, "protocol": PROTOCOL_VERSION}
