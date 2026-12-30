"""Local Windows desktop tools used by fast actions."""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wt
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from orthogonal.errors import ToolError
from orthogonal.tools.registry import ToolRegistry, ToolSpec

_MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)
_WEEKDAYS = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)
_WINDOW_ACTIONS = {
    "minimize": "Свернул окно",
    "maximize": "Развернул окно",
    "restore": "Восстановил окно",
    "switch": "Переключил окно",
    "show_desktop": "Показал рабочий стол",
}


def _window_control(action: str) -> str:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    user32 = ctypes.windll.user32
    if action == "show_desktop":
        vk_lwin, vk_d = 0x5B, 0x44
        user32.keybd_event(vk_lwin, 0, 0, 0)
        user32.keybd_event(vk_d, 0, 0, 0)
        user32.keybd_event(vk_d, 0, 2, 0)
        user32.keybd_event(vk_lwin, 0, 2, 0)
    elif action == "switch":
        vk_menu, vk_tab = 0x12, 0x09
        user32.keybd_event(vk_menu, 0, 0, 0)
        user32.keybd_event(vk_tab, 0, 0, 0)
        user32.keybd_event(vk_tab, 0, 2, 0)
        user32.keybd_event(vk_menu, 0, 2, 0)
    else:
        command = {"minimize": 6, "maximize": 3, "restore": 9}.get(action)
        if command is None:
            raise ToolError(f"Неизвестное действие с окном: {action}")
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            raise ToolError("Нет активного окна")
        user32.ShowWindow(hwnd, command)
    return _WINDOW_ACTIONS[action]


_APP_PROCESS_ALIASES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("браузер", "chrome", "хром", "google", "edge", "firefox"),
        (
            "chrome.exe",
            "msedge.exe",
            "firefox.exe",
            "zen.exe",
            "chromium.exe",
            "brave.exe",
            "opera.exe",
            "vivaldi.exe",
            "yandex.exe",
        ),
    ),
    (("telegram", "телеграм"), ("telegram.exe",)),
    (("word", "ворд"), ("winword.exe",)),
    (("excel", "эксель"), ("excel.exe",)),
    (("проводник", "explorer"), ("explorer.exe",)),
    (("блокнот", "notepad"), ("notepad.exe",)),
)


def _window_process_name(hwnd: int, user32: Any, kernel32: Any) -> str:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name.lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def focus_app_window(text: str) -> str | None:
    """Bring the app mentioned in the request to the foreground for DeskDive."""
    if sys.platform != "win32":
        return None
    lowered = text.lower()
    targets: set[str] = set()
    for keywords, processes in _APP_PROCESS_ALIASES:
        if any(keyword in lowered for keyword in keywords):
            targets.update(processes)
    if not targets:
        return None
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    user32.GetForegroundWindow.restype = wt.HWND
    foreground = user32.GetForegroundWindow()
    if foreground and _window_process_name(foreground, user32, kernel32) in targets:
        return None
    candidates: list[tuple[int, str]] = []

    def callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        if _window_process_name(hwnd, user32, kernel32) in targets:
            candidates.append((hwnd, title.value))
        return True

    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(callback)
    user32.EnumWindows(proc, 0)
    for hwnd, title in candidates:
        user32.ShowWindow(hwnd, 9)
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(hwnd)
        user32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.25)
        current = user32.GetForegroundWindow()
        if current and _window_process_name(current, user32, kernel32) in targets:
            return title
    return None


def _window_close() -> str:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        raise ToolError("Нет активного окна")
    if not user32.PostMessageW(hwnd, 0x0010, 0, 0):
        raise ToolError("Не удалось закрыть окно")
    return "Закрыл окно"


def _screenshot() -> str:
    try:
        from PIL import ImageGrab
    except Exception as err:  # noqa: BLE001 - optional image dependency
        raise ToolError(f"Скриншот недоступен: {err}") from err
    folder = Path.home() / "Pictures" / "Screenshots"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"screenshot-{datetime.now():%Y%m%d-%H%M%S-%f}.png"
        ImageGrab.grab(all_screens=True).save(path)
    except Exception as err:  # noqa: BLE001 - screen capture can fail
        raise ToolError(f"Не удалось сделать скриншот: {err}") from err
    return f"Скриншот сохранён: {path}"


def _lock_screen() -> None:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    if not ctypes.windll.user32.LockWorkStation():
        raise ToolError("Не удалось заблокировать экран")


def _clipboard_get() -> str:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(None):
        raise ToolError("Не удалось открыть буфер обмена")
    try:
        handle = user32.GetClipboardData(13)
        if not handle:
            return ""
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise ToolError("Не удалось прочитать буфер обмена")
        try:
            return str(ctypes.wstring_at(pointer))
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _clipboard_clear() -> None:
    if sys.platform != "win32":
        raise ToolError("Доступно только в Windows")
    user32 = ctypes.windll.user32
    if not user32.OpenClipboard(None):
        raise ToolError("Не удалось открыть буфер обмена")
    try:
        if not user32.EmptyClipboard():
            raise ToolError("Не удалось очистить буфер обмена")
    finally:
        user32.CloseClipboard()


def _plural(value: int, one: str, few: str, many: str) -> str:
    tail = value % 10
    if tail == 1 and value % 100 != 11:
        return one
    if 2 <= tail <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


def format_time(now: datetime | None = None) -> str:
    moment = now or datetime.now()
    hours = f"{moment.hour} {_plural(moment.hour, 'час', 'часа', 'часов')}"
    minutes = f"{moment.minute} {_plural(moment.minute, 'минута', 'минуты', 'минут')}"
    return f"Сейчас {hours} {minutes}"


def format_date(now: datetime | None = None) -> str:
    moment = now or datetime.now()
    return (
        f"Сегодня {_WEEKDAYS[moment.weekday()]}, {moment.day} {_MONTHS[moment.month - 1]} {moment.year} года"
    )


def register_desktop_tools(
    registry: ToolRegistry,
    *,
    window_fn: Callable[[str], str] | None = None,
    close_fn: Callable[[], str] | None = None,
    screenshot_fn: Callable[[], str] | None = None,
    lock_fn: Callable[[], None] | None = None,
    clipboard_get_fn: Callable[[], str] | None = None,
    clipboard_clear_fn: Callable[[], None] | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> None:
    window = window_fn or _window_control
    close = close_fn or _window_close
    shot = screenshot_fn or _screenshot
    lock = lock_fn or _lock_screen
    clip_get = clipboard_get_fn or _clipboard_get
    clip_clear = clipboard_clear_fn or _clipboard_clear
    current_time = now_fn or datetime.now

    async def window_control(args: dict[str, Any]) -> str:
        action = str(args.get("action", "")).strip()
        if action not in _WINDOW_ACTIONS:
            raise ToolError(f"Неизвестное действие с окном: {action}")
        return await asyncio.to_thread(window, action)

    async def window_close(_args: dict[str, Any]) -> str:
        return await asyncio.to_thread(close)

    async def screenshot(_args: dict[str, Any]) -> str:
        return await asyncio.to_thread(shot)

    async def lock_screen(_args: dict[str, Any]) -> str:
        await asyncio.to_thread(lock)
        return "Экран заблокирован"

    async def clipboard_get(_args: dict[str, Any]) -> str:
        text = await asyncio.to_thread(clip_get)
        return text.strip() or "Буфер обмена пуст"

    async def clipboard_clear(_args: dict[str, Any]) -> str:
        await asyncio.to_thread(clip_clear)
        return "Очистил буфер обмена"

    async def time_date(args: dict[str, Any]) -> str:
        kind = str(args.get("kind", "both")).strip()
        moment = current_time()
        if kind == "time":
            return format_time(moment)
        if kind == "date":
            return format_date(moment)
        return f"{format_time(moment)}. {format_date(moment)}"

    registry.register(ToolSpec("window_control", "Управление активным окном", "safe", window_control))
    registry.register(ToolSpec("window_close", "Закрыть активное окно", "dangerous", window_close))
    registry.register(ToolSpec("screenshot", "Сделать скриншот экрана", "safe", screenshot))
    registry.register(ToolSpec("lock_screen", "Заблокировать экран", "safe", lock_screen))
    registry.register(ToolSpec("clipboard_get", "Прочитать буфер обмена", "dangerous", clipboard_get))
    registry.register(ToolSpec("clipboard_clear", "Очистить буфер обмена", "safe", clipboard_clear))
    registry.register(ToolSpec("time_date", "Текущее время и дата", "safe", time_date))


__all__ = ["focus_app_window", "format_date", "format_time", "register_desktop_tools"]
