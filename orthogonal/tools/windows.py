"""Windows system action tools."""

from __future__ import annotations

import asyncio
import ctypes
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from orthogonal.errors import ToolError
from orthogonal.tools.desktop import register_desktop_tools
from orthogonal.tools.registry import ToolRegistry, ToolSpec

_MEDIA_KEYS = {
    "play_pause": 0xB3,
    "next": 0xB0,
    "prev": 0xB1,
    "mute": 0xAD,
    "volume_up": 0xAF,
    "volume_down": 0xAE,
}
_APP_ALIASES = {
    "калькулятор": "calc.exe",
    "calculator": "calc.exe",
    "блокнот": "notepad.exe",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "паинт": "mspaint.exe",
    "рисование": "mspaint.exe",
    "проводник": "explorer.exe",
    "explorer": "explorer.exe",
    "диспетчер задач": "taskmgr.exe",
    "task manager": "taskmgr.exe",
    "taskmgr": "taskmgr.exe",
    "настройки": "ms-settings:",
    "settings": "ms-settings:",
    "терминал": "wt.exe",
    "terminal": "wt.exe",
    "cmd": "cmd.exe",
    "командная строка": "cmd.exe",
    "powershell": "powershell.exe",
    "word": "winword.exe",
    "ворд": "winword.exe",
    "excel": "excel.exe",
    "эксель": "excel.exe",
    "steam": "steam.exe",
    "стим": "steam.exe",
    "discord": "Discord.exe",
    "дискорд": "Discord.exe",
    "telegram": "Telegram.exe",
    "телеграм": "Telegram.exe",
}
_START_MENU_DIRS = (
    Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
)


def _normalize_name(value: str) -> str:
    return " ".join(value.replace("ё", "е").casefold().split())


def resolve_app(name: str, start_menu_dirs: tuple[Path, ...] | None = None) -> str | None:
    normalized = _normalize_name(name)
    if not normalized:
        return None
    alias = _APP_ALIASES.get(normalized)
    if alias is not None:
        return alias
    directories = start_menu_dirs if start_menu_dirs is not None else _START_MENU_DIRS
    partial: str | None = None
    for directory in directories:
        if not directory.is_dir():
            continue
        try:
            shortcuts = list(directory.rglob("*.lnk"))
        except OSError:
            continue
        for shortcut in shortcuts:
            stem = _normalize_name(shortcut.stem)
            if stem == normalized:
                return str(shortcut)
            if partial is None and normalized in stem:
                partial = str(shortcut)
    return partial


def _startfile(target: str) -> None:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    os.startfile(target)  # type: ignore[attr-defined]


def _press_media_key(action: str) -> None:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    vk = _MEDIA_KEYS.get(action)
    if vk is None:
        raise ToolError(f"Неизвестное медиа-действие: {action}")
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)


def _type_text(text: str) -> None:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    env = os.environ.copy()
    env["ORTHOGONAL_TYPE_TEXT"] = text
    script = (
        "Set-Clipboard -Value $env:ORTHOGONAL_TYPE_TEXT; "
        "$w = New-Object -ComObject WScript.Shell; "
        "Start-Sleep -Milliseconds 80; $w.SendKeys('^v')"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def register_windows_tools(
    registry: ToolRegistry,
    opener: Callable[[str], None] | None = None,
    media_key: Callable[[str], None] | None = None,
    type_text: Callable[[str], None] | None = None,
    app_resolver: Callable[[str], str | None] | None = None,
) -> None:
    open_fn = opener or _startfile
    media_fn = media_key or _press_media_key
    type_fn = type_text or _type_text
    app_fn = app_resolver or resolve_app

    async def open_url(args: dict[str, Any]) -> str:
        url = str(args.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            raise ToolError("URL должен начинаться с http:// или https://")
        await asyncio.to_thread(open_fn, url)
        return f"Открыл {url}"

    async def open_path(args: dict[str, Any]) -> str:
        raw = str(args.get("path", "")).strip()
        if not raw:
            raise ToolError("Пустой путь")
        path = Path(raw).expanduser()
        if not path.exists():
            raise ToolError(f"Путь не найден: {raw}")
        await asyncio.to_thread(open_fn, str(path))
        return f"Открыл {raw}"

    async def media(args: dict[str, Any]) -> str:
        action = str(args.get("action", "")).strip()
        raw_steps = args.get("steps", 1)
        try:
            steps = max(1, min(20, int(raw_steps)))
        except (TypeError, ValueError):
            steps = 1
        for _ in range(steps):
            await asyncio.to_thread(media_fn, action)
        return f"Медиа: {action}"

    async def open_app(args: dict[str, Any]) -> str:
        raw = str(args.get("name", "")).strip()
        if not raw:
            raise ToolError("Пустое название приложения")
        target = app_fn(raw)
        if not target:
            raise ToolError(f"Приложение не найдено: {raw}")
        await asyncio.to_thread(open_fn, target)
        return f"Открыл {raw}"

    async def type_text(args: dict[str, Any]) -> str:
        text = str(args.get("text", ""))
        if not text:
            raise ToolError("Пустой текст")
        await asyncio.to_thread(type_fn, text)
        return "Текст вставлен"

    registry.register(ToolSpec("open_url", "Открыть URL в браузере", "safe", open_url))
    registry.register(ToolSpec("open_path", "Открыть файл или папку", "safe", open_path))
    registry.register(ToolSpec("open_app", "Открыть приложение или окно", "safe", open_app))
    registry.register(ToolSpec("media_key", "Управление медиа/громкостью", "safe", media))
    registry.register(ToolSpec("type_text", "Вставить текст в активное окно", "dangerous", type_text))
    register_desktop_tools(registry)
