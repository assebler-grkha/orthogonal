"""Settings loading, validation and persistence."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_HEX_PATH = r"C:\Users\Gregory\AppData\Roaming\hex\bin\hex.com"
CONFIRM_MODES = ("all", "dangerous", "never")
ROUTER_MODES = ("auto", "fast", "action")
TTS_PROVIDERS = ("sapi", "piper", "silero", "none")
PILL_ANIMATIONS = ("line", "dots", "border", "sonar", "orb")


@dataclass
class Settings:
    mode: str = "auto"
    wake_word: str = "орто"
    wake_enabled: bool = True
    hotkey: str = "Ctrl+Alt+Space"
    hex_path: str = DEFAULT_HEX_PATH
    tinyasr_model: str = ""
    tinyasr_cli: str = ""
    tinyasr_language: str = "ru"
    tinyasr_backend: str = "cpu"
    tinyasr_threads: int = 4
    speak: bool = True
    notify: bool = True
    tts_provider: str = "silero"
    tts_voice: str = ""
    tts_rate: int = 0
    piper_path: str = ""
    piper_model: str = ""
    silero_model: str = "v4_ru"
    silero_voice: str = "aidar"
    confirm_mode: str = "dangerous"
    pill_animation: str = "dots"
    active_provider: str = "opencode"
    providers: list[dict[str, Any]] = field(default_factory=list)
    conversation_limit: int = 5
    log_level: str = "info"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, base: Settings | None = None) -> Settings:
        src = data if isinstance(data, dict) else {}
        known = {f.name for f in fields(cls)}
        values = asdict(base) if base is not None else {}
        for key, value in src.items():
            if key not in known:
                continue
            if key == "confirm_mode" and value not in CONFIRM_MODES:
                log.warning("Invalid confirm_mode %r; keeping default", value)
                continue
            if key == "mode" and value not in ROUTER_MODES:
                log.warning("Invalid mode %r; keeping default", value)
                continue
            if key == "tts_provider" and value not in TTS_PROVIDERS:
                log.warning("Unknown tts_provider %r; using silero", value)
                value = "silero"
            if key == "pill_animation" and value not in PILL_ANIMATIONS:
                log.warning("Unknown pill_animation %r; using dots", value)
                value = "dots"
            if key in ("conversation_limit", "tinyasr_threads"):
                try:
                    value = max(1, min(50, int(value)))
                except (TypeError, ValueError):
                    continue
            values[key] = value
        providers = _clean_providers(values.get("providers"))
        values["providers"] = providers
        provider_ids = {provider["id"] for provider in providers}
        active = values.get("active_provider")
        if active is None:
            values["active_provider"] = "opencode"
        elif active != "opencode" and active not in provider_ids:
            log.warning("Unknown active_provider %r; using opencode", active)
            values["active_provider"] = "opencode"
        return cls(**values)


def _clean_providers(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw[:20]):
        if not isinstance(item, dict):
            continue
        provider_id = str(item.get("id") or f"provider-{index + 1}").strip()
        if provider_id == "opencode" or provider_id in seen:
            continue
        seen.add(provider_id)
        result.append(
            {
                "id": provider_id,
                "name": str(item.get("name") or provider_id).strip(),
                "base_url": str(item.get("base_url") or "").strip(),
                "api_key": str(item.get("api_key") or "").strip(),
                "model": str(item.get("model") or "").strip(),
            }
        )
    return result


def default_config_path() -> Path:
    override = os.environ.get("ORTHOGONAL_CONFIG")
    if override:
        return Path(override).expanduser()
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Orthogonal" / "config.json"
    return Path.home() / ".config" / "orthogonal" / "config.json"


def load_settings(path: Path | None = None) -> Settings:
    target = path or default_config_path()
    settings = Settings()
    if target.exists():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            settings = Settings.from_dict(data)
        except (OSError, json.JSONDecodeError) as err:
            log.warning("Failed to read settings %s: %s", target, err)
    log_level = os.environ.get("ORTHOGONAL_LOG_LEVEL")
    if log_level:
        settings.log_level = log_level
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    target = path or default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def update_settings(current: Settings, patch: dict[str, Any]) -> Settings:
    return Settings.from_dict(patch, base=current)


__all__ = [
    "CONFIRM_MODES",
    "DEFAULT_HEX_PATH",
    "PILL_ANIMATIONS",
    "ROUTER_MODES",
    "Settings",
    "TTS_PROVIDERS",
    "default_config_path",
    "load_settings",
    "save_settings",
    "update_settings",
]
