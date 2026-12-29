"""Tool registry with risk levels and confirmation gate."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from orthogonal.errors import ToolDenied, ToolError

ToolHandler = Callable[[dict[str, Any]], Awaitable[str]]
ConfirmCallback = Callable[["ToolSpec", dict[str, Any]], Awaitable[bool]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk: str  # "safe" | "dangerous"
    handler: ToolHandler

    def meta(self) -> dict[str, str]:
        return {"name": self.name, "description": self.description, "risk": self.risk}


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.risk not in ("safe", "dangerous"):
            raise ValueError(f"Unknown risk level: {spec.risk}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        spec = self._tools.get(name)
        if spec is None:
            raise ToolError(f"Неизвестный инструмент: {name}")
        return spec

    def list(self) -> list[dict[str, str]]:
        return [spec.meta() for spec in self._tools.values()]

    async def call(
        self,
        name: str,
        args: dict[str, Any] | None = None,
        confirm: ConfirmCallback | None = None,
        confirm_mode: str = "dangerous",
    ) -> str:
        spec = self.get(name)
        payload = args or {}
        needs_confirm = confirm_mode == "all" or (confirm_mode == "dangerous" and spec.risk == "dangerous")
        if needs_confirm:
            if confirm is None:
                raise ToolDenied(f"Требуется подтверждение для {spec.name}")
            if not await confirm(spec, payload):
                raise ToolDenied(f"Пользователь отклонил {spec.name}")
        return await spec.handler(payload)
