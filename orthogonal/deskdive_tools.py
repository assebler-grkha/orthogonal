"""DeskDive semantic observation helpers and Orto tool wrappers."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

from orthogonal.deskdive import DeskDiveClient, find_deskdive
from orthogonal.errors import ToolError
from orthogonal.tools.registry import ToolRegistry, ToolResult, ToolSpec

log = logging.getLogger(__name__)


def compact_observation(text: str, limit: int = 150) -> str:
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
    if not compact_nodes:
        result["note"] = (
            "DeskDive не получил именованных элементов интерфейса в активном окне; "
            "доступно только название окна. Для действий используй point {x,y} или ввод с клавиатуры."
        )
    return json.dumps(result, ensure_ascii=False)


def observation_roi(text: str) -> dict[str, int] | None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    semantic = data.get("semantic") if isinstance(data, dict) else None
    nodes = semantic.get("nodes") if isinstance(semantic, dict) else None
    if not isinstance(nodes, list):
        return None
    for node in nodes:
        if not isinstance(node, dict) or node.get("parent") is not None:
            continue
        bounds = node.get("bounds")
        if not isinstance(bounds, dict):
            continue
        width = int(bounds.get("width", 0))
        height = int(bounds.get("height", 0))
        if width <= 0 or height <= 0:
            continue
        x = max(0, int(bounds.get("x", 0)))
        y = max(0, int(bounds.get("y", 0)))
        x1 = int(bounds.get("x", 0)) + width
        y1 = int(bounds.get("y", 0)) + height
        if x1 > x and y1 > y:
            return {"x": x, "y": y, "width": x1 - x, "height": y1 - y}
    return None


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

    def observe_sync(self, include_image: bool = True) -> ToolResult:
        text = self.client.call_tool("desktop_observe", {"include_image": False})
        self._fresh = True
        self._points = observation_points(text)
        images: tuple[str, ...] = ()
        if include_image:
            args: dict[str, Any] = {"include_image": True, "max_size": [1280, 720]}
            roi = observation_roi(text)
            if roi is not None:
                args["roi"] = roi
            shot = self.client.call_tool("desktop_observe", args)
            images = tuple(getattr(shot, "images", ()))
        return ToolResult(compact_observation(text), images)

    def act_sync(self, args: dict[str, Any]) -> str:
        if not self._fresh:
            text = self.client.call_tool("desktop_observe", {"include_image": False})
            self._points = observation_points(text)
        node = args.get("node")
        if isinstance(node, str) and node.isdigit():
            node = int(node)
        if isinstance(node, int) and not isinstance(node, bool):
            if not self._points:
                raise ToolError(
                    "DeskDive не видит элементы интерфейса в активном окне; "
                    "используй point {x,y} или ввод с клавиатуры."
                )
            if node not in self._points:
                ids = ", ".join(str(item) for item in sorted(self._points)[:40])
                raise ToolError(
                    f"Элемент {node} не найден на экране. Вызови desktop_observe и выбери id из списка: {ids}"
                )
        payload = deskdive_action_payload(args, self._points)
        try:
            result = self.client.call_tool("desktop_act", payload)
        finally:
            self._fresh = False
        try:
            observation = self.observe_sync()
        except ToolError as err:
            observation = f"Не удалось обновить экран: {err}"
        images = getattr(observation, "images", ())
        return ToolResult(f"Результат: {result[:800]}\nЭкран: {observation}", tuple(images))


def _deskdive_risk(args: dict[str, Any]) -> str:
    action = str(args.get("action") or "").strip().lower()
    return "dangerous" if action in ("type", "key") else "safe"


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
            description=(
                "Выполнить действие на экране через DeskDive: click, move, type, key, scroll, inspect, wait. "
                "Сначала вызови desktop_observe и используй id элемента из его результата."
            ),
            risk="dangerous",
            handler=act,
            risk_fn=_deskdive_risk,
        )
    )
    return client


__all__ = [
    "DeskDiveClient",
    "compact_observation",
    "deskdive_action_payload",
    "find_deskdive",
    "observation_points",
    "observation_roi",
    "register_deskdive_tools",
]
