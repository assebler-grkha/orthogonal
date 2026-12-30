"""Compact JSON tool schemas for local model tool calling."""

from __future__ import annotations

from typing import Any


def _function(
    name: str, description: str, properties: dict[str, Any], required: list[str] | None = None
) -> dict[str, Any]:
    parameters: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        parameters["required"] = required
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": parameters},
    }


_SCHEMAS = [
    _function(
        "open_url",
        "Открыть сайт по URL в браузере.",
        {"url": {"type": "string", "description": "Полный URL, например https://youtube.com"}},
        ["url"],
    ),
    _function("open_path", "Открыть файл или папку на компьютере.", {"path": {"type": "string"}}, ["path"]),
    _function("open_app", "Открыть приложение или окно Windows.", {"name": {"type": "string"}}, ["name"]),
    _function(
        "media_key",
        "Управление медиа и громкостью.",
        {
            "action": {
                "type": "string",
                "enum": ["play_pause", "next", "prev", "mute", "volume_up", "volume_down"],
            },
            "steps": {"type": "integer", "minimum": 1, "maximum": 20},
        },
        ["action"],
    ),
    _function("type_text", "Вставить текст в активное окно.", {"text": {"type": "string"}}, ["text"]),
    _function(
        "window_control",
        "Управлять активным окном Windows.",
        {"action": {"type": "string", "enum": ["minimize", "maximize", "restore", "switch", "show_desktop"]}},
        ["action"],
    ),
    _function("window_close", "Закрыть активное окно.", {}),
    _function(
        "screenshot",
        "Сохранить скриншот экрана в файл (только по явной просьбе сделать/сохранить скриншот). Чтобы посмотреть экран, окно или программу — используй desktop_observe.",
        {},
    ),
    _function("lock_screen", "Заблокировать экран.", {}),
    _function("clipboard_get", "Прочитать текст из буфера обмена.", {}),
    _function("clipboard_clear", "Очистить буфер обмена.", {}),
    _function(
        "time_date",
        "Сообщить текущее время или дату.",
        {"kind": {"type": "string", "enum": ["time", "date", "both"]}},
        ["kind"],
    ),
    _function(
        "timer",
        "Поставить таймер или напоминание через заданное число секунд.",
        {"seconds": {"type": "integer", "minimum": 1}, "message": {"type": "string"}},
        ["seconds", "message"],
    ),
    _function("web_search", "Найти информацию в интернете.", {"query": {"type": "string"}}, ["query"]),
    _function(
        "desktop_observe",
        "Посмотреть экран и активную программу через DeskDive: вернёт id элементов интерфейса и скриншот экрана. Вызывай перед работой с любой программой и перед desktop_act.",
        {},
    ),
    _function(
        "desktop_act",
        "Выполнить действие в интерфейсе конкретной программы через DeskDive: click, move, type, key, scroll, inspect, wait. Сначала desktop_observe; node бери только из его результата.",
        {
            "action": {
                "type": "string",
                "enum": ["click", "move", "type", "key", "scroll", "inspect", "wait"],
            },
            "node": {"type": "integer", "description": "id элемента из последнего desktop_observe"},
            "point": {
                "type": "object",
                "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
            },
            "button": {"type": "string", "enum": ["left", "right", "middle"]},
            "count": {"type": "integer"},
            "text": {"type": "string"},
            "chord": {"type": "array", "items": {"type": "string"}},
            "delta": {"type": "integer"},
            "seconds": {"type": "integer"},
        },
        ["action"],
    ),
]
_SYNTHETIC = {"timer", "web_search"}


def build_tool_schemas(available: set[str] | None = None) -> list[dict[str, Any]]:
    result = []
    for schema in _SCHEMAS:
        name = schema["function"]["name"]
        if available is None or name in available or name in _SYNTHETIC:
            result.append(schema)
    return result


__all__ = ["build_tool_schemas"]
