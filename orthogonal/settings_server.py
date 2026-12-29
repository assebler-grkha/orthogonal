"""Local web settings page and JSON API for Orthogonal."""

from __future__ import annotations

import json
import logging
import secrets
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from orthogonal.config import Settings

log = logging.getLogger(__name__)


def public_settings(settings: Settings) -> dict[str, Any]:
    data = settings.to_dict()
    providers: list[dict[str, Any]] = []
    for provider in settings.providers:
        item = {key: value for key, value in provider.items() if key != "api_key"}
        item["api_key_set"] = bool(provider.get("api_key"))
        providers.append(item)
    data["providers"] = providers
    return data


def merge_providers(raw: Any, current: Settings) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    existing = {provider["id"]: provider for provider in current.providers}
    merged: list[dict[str, str]] = []
    for item in raw[:20]:
        if not isinstance(item, dict):
            continue
        provider_id = str(item.get("id") or f"provider-{secrets.token_hex(4)}").strip()
        api_key = str(item.get("api_key") or "").strip()
        if not api_key and provider_id in existing:
            api_key = str(existing[provider_id].get("api_key") or "")
        merged.append(
            {
                "id": provider_id,
                "name": str(item.get("name") or "").strip(),
                "base_url": str(item.get("base_url") or "").strip(),
                "api_key": api_key,
                "model": str(item.get("model") or "").strip(),
            }
        )
    return merged


class SettingsWebService:
    def __init__(
        self,
        get_settings: Callable[[], Settings],
        apply_patch: Callable[[dict[str, Any]], Settings],
        port: int = 0,
    ) -> None:
        self._get_settings = get_settings
        self._apply_patch = apply_patch
        self.token = secrets.token_urlsafe(24)
        self._page = Path(__file__).with_name("settings_page.html").read_text(encoding="utf-8")
        self._httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self._httpd.service = self  # type: ignore[attr-defined]
        self._httpd.daemon_threads = True
        actual_port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{actual_port}"
        self.url = f"{self.base_url}/settings?token={self.token}"
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="orthogonal-settings", daemon=True
        )
        self._thread.start()

    def get_settings(self) -> Settings:
        return self._get_settings()

    def apply_patch(self, patch: dict[str, Any]) -> Settings:
        return self._apply_patch(patch)

    def page(self) -> str:
        return self._page

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=2.0)


class _Handler(BaseHTTPRequestHandler):
    server_version = "OrthogonalSettings"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        log.debug("%s", format % args)

    @property
    def service(self) -> SettingsWebService:
        return self.server.service  # type: ignore[attr-defined]

    def _authorized(self) -> bool:
        token = parse_qs(urlparse(self.path).query).get("token", [""])[0]
        if token and secrets.compare_digest(token, self.service.token):
            return True
        gui = self.headers.get("X-Orthogonal-Client") == "opencode-gui"
        return gui and self.headers.get("Origin") is None

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        self._send(
            status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"
        )

    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send_json(403, {"ok": False, "error": "Неверный токен"})
            return
        path = urlparse(self.path).path
        if path == "/settings":
            self._send(200, self.service.page().encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/settings":
            self._send_json(200, {"ok": True, "settings": public_settings(self.service.get_settings())})
        else:
            self._send_json(404, {"ok": False, "error": "Не найдено"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send_json(403, {"ok": False, "error": "Неверный токен"})
            return
        if urlparse(self.path).path != "/api/settings":
            self._send_json(404, {"ok": False, "error": "Не найдено"})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = -1
        if length < 0 or length > 100_000:
            self._send_json(400, {"ok": False, "error": "Некорректный размер запроса"})
            return
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Некорректный JSON"})
            return
        if not isinstance(data, dict):
            self._send_json(400, {"ok": False, "error": "Ожидался объект"})
            return
        patch = dict(data)
        current = self.service.get_settings()
        if "providers" in patch:
            patch["providers"] = merge_providers(patch["providers"], current)
        try:
            new_settings = self.service.apply_patch(patch)
        except Exception as err:  # noqa: BLE001 - HTTP handler must return a clear error
            log.warning("Settings update failed: %s", err)
            self._send_json(400, {"ok": False, "error": str(err)})
            return
        self._send_json(200, {"ok": True, "settings": public_settings(new_settings)})


__all__ = ["SettingsWebService", "merge_providers", "public_settings"]
