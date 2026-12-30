from __future__ import annotations

import pytest

from orthogonal.config import Settings
from orthogonal.standalone import (
    DEFAULT_BONSAI_PROVIDER,
    SilentPeer,
    StandaloneBridge,
    build_standalone_server,
    prepare_standalone_settings,
)


def test_prepare_standalone_settings_adds_bonsai_and_selects_it() -> None:
    settings = Settings(active_provider="opencode", providers=[])
    prepared = prepare_standalone_settings(settings)
    assert prepared.active_provider == "bonsai"
    assert any(item["id"] == "bonsai" for item in prepared.providers)
    existing = {
        "id": "bonsai",
        "name": "My Bonsai",
        "base_url": "http://127.0.0.1:9999/v1",
        "api_key": "secret",
        "model": "custom",
    }
    prepared2 = prepare_standalone_settings(Settings(active_provider="opencode", providers=[existing]))
    assert prepared2.active_provider == "bonsai"
    assert prepared2.providers == [existing]
    assert prepared2.providers[0]["base_url"] == existing["base_url"]


@pytest.mark.asyncio
async def test_standalone_bridge_and_peer() -> None:
    bridge = StandaloneBridge()
    reply = await bridge.run_action("открой OpenCode", [])
    assert "OpenCode недоступен" in reply
    with pytest.raises(RuntimeError):
        await SilentPeer().call("opencode.action")
    with pytest.raises(RuntimeError):
        await bridge.fast_answer("привет", [])


def test_build_standalone_server_uses_tinyasr_and_local_bridge() -> None:
    class FakeStt:
        def __init__(self) -> None:
            pass

    server = build_standalone_server(Settings(active_provider="opencode"), stt=FakeStt())
    assert server.settings.active_provider == "bonsai"
    assert server.orchestrator.stt is not None
    assert isinstance(server.bridge, StandaloneBridge)
    assert server._enable_settings_server is False
    assert DEFAULT_BONSAI_PROVIDER["id"] == "bonsai"
