from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from orthogonal.deskdive import find_deskdive
from orthogonal.deskdive_tools import (
    compact_observation,
    deskdive_action_payload,
    observation_points,
    observation_roi,
    register_deskdive_tools,
)
from orthogonal.errors import ToolError
from orthogonal.tools.registry import ToolRegistry, ToolResult


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.observation = json.dumps(
            {
                "semantic": {
                    "window": {"app": "test.exe"},
                    "nodes": [
                        {
                            "id": 1,
                            "name": "Окно",
                            "role": "регион",
                            "parent": None,
                            "bounds": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                        },
                        {"id": 2, "name": None, "role": "группа", "parent": 1},
                        {
                            "id": 3,
                            "name": "Кнопка ОК",
                            "role": "кнопка",
                            "parent": 1,
                            "bounds": {"x": 100, "y": 200, "width": 200, "height": 100},
                        },
                    ],
                }
            },
            ensure_ascii=False,
        )

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> str:
        self.calls.append((name, dict(arguments or {})))
        if name == "desktop_observe":
            return self.observation
        return '{"status":"executed"}'


def test_compact_observation_keeps_named_nodes_only() -> None:
    client = FakeClient()
    text = compact_observation(client.observation, limit=1)
    data = json.loads(text)
    assert data["window"] == {"app": "test.exe"}
    assert len(data["nodes"]) == 1
    assert data["nodes"][0]["name"] == "Окно"
    assert data["truncated"] is True
    assert compact_observation("not json") == "not json"


def test_observation_points_normalizes_node_center_against_root() -> None:
    text = json.dumps(
        {
            "semantic": {
                "nodes": [
                    {"id": 1, "parent": None, "bounds": {"x": 100, "y": 0, "width": 1000, "height": 500}},
                    {"id": 2, "parent": 1, "bounds": {"x": 500, "y": 200, "width": 100, "height": 50}},
                ]
            }
        }
    )
    points = observation_points(text)
    assert points[1] == {"x": 0.5, "y": 0.5}
    assert points[2] == {"x": 0.45, "y": 0.45}
    assert observation_roi(text) == {"x": 100, "y": 0, "width": 1000, "height": 500}
    assert deskdive_action_payload({"action": "click", "node": 2}, points) == {
        "action": {"click": {"target": {"point": {"x": 0.45, "y": 0.45}}, "button": "left", "count": 1}}
    }


def test_deskdive_action_payload_maps_wrapper_actions() -> None:
    assert deskdive_action_payload({"action": "click", "node": 7}) == {
        "action": {"click": {"target": {"node": 7}, "button": "left", "count": 1}}
    }
    assert deskdive_action_payload(
        {"action": "click", "point": {"x": 0.5, "y": 0.25}, "button": "right", "count": 2}
    ) == {"action": {"click": {"target": {"point": {"x": 0.5, "y": 0.25}}, "button": "right", "count": 2}}}
    assert deskdive_action_payload({"action": "type", "text": "Привет"}) == {"action": {"text": "Привет"}}
    assert deskdive_action_payload({"action": "key", "chord": ["ctrl", "s"]}) == {
        "action": {"key": {"chord": ["ctrl", "s"]}}
    }
    assert deskdive_action_payload({"action": "wait", "seconds": 1}) == {
        "action": {"wait": {"secs": 1, "nanos": 0}}
    }
    with pytest.raises(ToolError):
        deskdive_action_payload({"action": "click"})
    with pytest.raises(ToolError):
        deskdive_action_payload({"action": "unknown"})


@pytest.mark.asyncio
async def test_register_deskdive_tools_observe_and_act() -> None:
    client = FakeClient()
    registry = ToolRegistry()
    returned = register_deskdive_tools(registry, client)  # type: ignore[arg-type]
    assert returned is client
    names = {item["name"] for item in registry.list()}
    assert {"desktop_observe", "desktop_act"} <= names
    observe_spec = registry.get("desktop_observe")
    act_spec = registry.get("desktop_act")
    assert observe_spec is not None and act_spec is not None
    assert observe_spec.risk == "safe"
    assert act_spec.risk == "dangerous"
    assert act_spec.effective_risk({"action": "click"}) == "safe"
    assert act_spec.effective_risk({"action": "scroll"}) == "safe"
    assert act_spec.effective_risk({"action": "type", "text": "x"}) == "dangerous"
    assert act_spec.effective_risk({"action": "key", "chord": ["ctrl", "c"]}) == "dangerous"

    observed = await observe_spec.handler({})
    assert "Кнопка ОК" in observed
    roi = {"x": 0, "y": 0, "width": 1000, "height": 1000}
    assert client.calls == [
        ("desktop_observe", {"include_image": False}),
        ("desktop_observe", {"include_image": True, "max_size": [1280, 720], "roi": roi}),
    ]

    result = await act_spec.handler({"action": "click", "node": 3})
    assert "executed" in result
    assert client.calls[2] == (
        "desktop_act",
        {"action": {"click": {"target": {"point": {"x": 0.2, "y": 0.25}}, "button": "left", "count": 1}}},
    )
    assert client.calls[3] == ("desktop_observe", {"include_image": False})
    assert client.calls[4] == (
        "desktop_observe",
        {"include_image": True, "max_size": [1280, 720], "roi": roi},
    )


@pytest.mark.asyncio
async def test_register_deskdive_tools_auto_observes_when_stale() -> None:
    client = FakeClient()
    registry = ToolRegistry()
    register_deskdive_tools(registry, client)  # type: ignore[arg-type]
    act_spec = registry.get("desktop_act")
    assert act_spec is not None
    result = await act_spec.handler({"action": "type", "text": "Привет"})
    assert "executed" in result
    assert [call[0] for call in client.calls] == [
        "desktop_observe",
        "desktop_act",
        "desktop_observe",
        "desktop_observe",
    ]
    assert client.calls[0][1] == {"include_image": False}
    assert client.calls[1][1] == {"action": {"text": "Привет"}}
    assert client.calls[2][1] == {"include_image": False}
    assert client.calls[3][1]["include_image"] is True


@pytest.mark.asyncio
async def test_register_deskdive_tools_rejects_unknown_node_id() -> None:
    client = FakeClient()
    client.observation = json.dumps(
        {
            "semantic": {
                "window": {"app": "test.exe"},
                "nodes": [
                    {"id": 1, "parent": None, "bounds": {"x": 0, "y": 0, "width": 100, "height": 100}},
                    {"id": 2, "parent": 1, "bounds": {"x": 10, "y": 10, "width": 20, "height": 20}},
                ],
            }
        }
    )
    registry = ToolRegistry()
    register_deskdive_tools(registry, client)  # type: ignore[arg-type]
    act_spec = registry.get("desktop_act")
    assert act_spec is not None
    with pytest.raises(ToolError, match="Элемент 99 не найден"):
        await act_spec.handler({"action": "click", "node": 99})


def test_compact_observation_warns_when_window_has_no_named_nodes() -> None:
    text = json.dumps(
        {
            "semantic": {
                "window": {"app": "ChatGPT.exe"},
                "truncated": True,
                "nodes": [{"id": 1, "name": None, "role": "unknown", "bounds": None}],
            }
        }
    )
    data = json.loads(compact_observation(text))
    assert data["nodes"] == []
    assert "не получил именованных элементов" in data["note"]


@pytest.mark.asyncio
async def test_deskdive_act_with_node_fails_clearly_when_no_elements_visible() -> None:
    client = FakeClient()
    client.observation = json.dumps(
        {"semantic": {"window": {"app": "ChatGPT.exe"}, "nodes": [], "truncated": True}}
    )
    registry = ToolRegistry()
    register_deskdive_tools(registry, client)  # type: ignore[arg-type]
    act_spec = registry.get("desktop_act")
    assert act_spec is not None
    with pytest.raises(ToolError, match="не видит элементы интерфейса"):
        await act_spec.handler({"action": "click", "node": 1})
    assert [call[0] for call in client.calls] == ["desktop_observe"]


@pytest.mark.asyncio
async def test_deskdive_confirmation_only_for_typing_and_keys() -> None:
    client = FakeClient()
    registry = ToolRegistry()
    register_deskdive_tools(registry, client)  # type: ignore[arg-type]
    confirmations: list[tuple[str, dict[str, object]]] = []

    async def confirm(spec: object, args: dict[str, object]) -> bool:
        confirmations.append((getattr(spec, "name", ""), args))
        return True

    await registry.call("desktop_act", {"action": "click", "node": 3}, confirm=confirm)
    assert confirmations == []
    await registry.call("desktop_act", {"action": "type", "text": "Привет"}, confirm=confirm)
    assert len(confirmations) == 1
    assert confirmations[0][1]["action"] == "type"


@pytest.mark.asyncio
async def test_deskdive_observe_forwards_screenshot_image() -> None:
    image = "data:image/jpeg;base64,AAAA"

    class ImageClient(FakeClient):
        def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> str:
            self.calls.append((name, dict(arguments or {})))
            if name == "desktop_observe" and (arguments or {}).get("include_image"):
                return ToolResult("shot metadata", (image,))
            return self.observation

    registry = ToolRegistry()
    register_deskdive_tools(registry, ImageClient())  # type: ignore[arg-type]
    result = await registry.call("desktop_observe", {})
    assert isinstance(result, ToolResult)
    assert result.images == (image,)
    assert "Окно" in result


def test_find_deskdive_uses_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = tmp_path / "deskdive.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("ORTHOGONAL_DESKDIVE", str(exe))
    assert find_deskdive() == exe
