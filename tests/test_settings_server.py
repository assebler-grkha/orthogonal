from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from orthogonal.config import Settings, update_settings
from orthogonal.settings_server import SettingsWebService, merge_providers, public_settings


def test_public_settings_masks_api_keys() -> None:
    settings = Settings(
        active_provider="p1",
        providers=[
            {
                "id": "p1",
                "name": "Omni",
                "base_url": "http://x/v1",
                "api_key": "secret",
                "model": "m",
            }
        ],
    )
    public = public_settings(settings)
    assert public["active_provider"] == "p1"
    assert "api_key" not in public["providers"][0]
    assert public["providers"][0]["api_key_set"] is True


def test_merge_providers_keeps_existing_key_when_blank() -> None:
    current = Settings(
        providers=[
            {
                "id": "p1",
                "name": "Omni",
                "base_url": "http://x/v1",
                "api_key": "secret",
                "model": "m",
            }
        ]
    )
    merged = merge_providers(
        [{"id": "p1", "name": "Omni 2", "base_url": "http://x/v1", "api_key": "", "model": "m2"}],
        current,
    )
    assert merged[0]["api_key"] == "secret"
    assert merged[0]["model"] == "m2"


def test_http_settings_page_auth_get_and_post() -> None:
    current = Settings()
    applied: dict = {}

    def apply_patch(patch: dict) -> Settings:
        nonlocal current
        applied.update(patch)
        current = update_settings(current, patch)
        return current

    service = SettingsWebService(lambda: current, apply_patch)
    try:
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(
                "http://" + service.url.split("//", 1)[1].split("/settings", 1)[0] + "/api/settings"
            )
        assert exc.value.code == 403

        with urllib.request.urlopen(service.url) as response:
            page = response.read().decode("utf-8")
        assert "Настройки Orthogonal" in page
        assert "/api/settings" in page

        api_url = service.url.replace("/settings?", "/api/settings?")
        plain_url = service.url.split("/settings?")[0] + "/api/settings"
        gui_request = urllib.request.Request(plain_url, headers={"X-Orthogonal-Client": "opencode-gui"})
        with urllib.request.urlopen(gui_request) as response:
            assert json.loads(response.read().decode("utf-8"))["ok"] is True
        with pytest.raises(urllib.error.HTTPError) as origin_exc:
            urllib.request.urlopen(
                urllib.request.Request(
                    plain_url,
                    headers={"X-Orthogonal-Client": "opencode-gui", "Origin": "https://evil.example"},
                )
            )
        assert origin_exc.value.code == 403
        with urllib.request.urlopen(api_url) as response:
            initial = json.loads(response.read().decode("utf-8"))
        assert initial["ok"] is True
        assert initial["settings"]["pill_animation"] == "dots"

        payload = {
            "pill_animation": "line",
            "active_provider": "p1",
            "providers": [
                {
                    "id": "p1",
                    "name": "Omni",
                    "base_url": "http://127.0.0.1:9000/v1",
                    "api_key": "secret",
                    "model": "model-x",
                }
            ],
        }
        request = urllib.request.Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request) as response:
            saved = json.loads(response.read().decode("utf-8"))
        assert saved["ok"] is True
        assert saved["settings"]["pill_animation"] == "line"
        assert saved["settings"]["active_provider"] == "p1"
        assert saved["settings"]["providers"][0]["api_key_set"] is True
        assert "api_key" not in saved["settings"]["providers"][0]
        assert applied["providers"][0]["api_key"] == "secret"
    finally:
        service.close()
