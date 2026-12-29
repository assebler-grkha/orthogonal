"""Global push-to-talk hotkey listener (Windows RegisterHotKey)."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from collections.abc import Callable
from ctypes import wintypes

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012


def parse_hotkey(value: str) -> tuple[int, int] | None:
    parts = [part.strip().upper() for part in str(value or "").split("+") if part.strip()]
    if not parts:
        return None
    mods = 0
    vk: int | None = None
    for key in parts:
        if key in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif key == "ALT":
            mods |= MOD_ALT
        elif key == "SHIFT":
            mods |= MOD_SHIFT
        elif key in ("WIN", "WINDOWS", "META"):
            mods |= MOD_WIN
        elif len(key) == 1 and ("A" <= key <= "Z" or "0" <= key <= "9"):
            vk = ord(key)
        elif key == "SPACE":
            vk = 0x20
        elif key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
            vk = 0x70 + int(key[1:]) - 1
        else:
            return None
    if vk is None:
        return None
    return mods, vk


class HotkeyListener:
    def __init__(self, hotkey: str, callback: Callable[[], None]) -> None:
        self._hotkey = hotkey
        self._callback = callback
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._registered = False

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        parsed = parse_hotkey(self._hotkey)
        if parsed is None:
            log.warning("Invalid hotkey %r", self._hotkey)
            return False
        self._thread = threading.Thread(target=self._run, args=parsed, daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        return self._registered

    def _run(self, mods: int, vk: int) -> None:
        # Fresh WinDLL: ctypes.windll.user32 is shared and pill's argtypes would break byref(MSG).
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._thread_id = int(kernel32.GetCurrentThreadId())
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        if not user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
            log.warning("Hotkey %r is already in use or unavailable", self._hotkey)
            self._ready.set()
            return
        self._registered = True
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    try:
                        self._callback()
                    except Exception as err:  # noqa: BLE001 - listener thread must stay alive
                        log.warning("Hotkey callback failed: %s", err)
        finally:
            user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        thread = self._thread
        if thread is None:
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        thread.join(timeout=2.0)
        self._thread = None
        self._registered = False
        self._thread_id = None


__all__ = ["HotkeyListener", "parse_hotkey"]
