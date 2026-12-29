"""Mouse and window-message handling for the pill window."""

from __future__ import annotations

import ctypes
import logging

from orthogonal.pill_theme import MARGIN
from orthogonal.pill_win32 import (
    POINT,
    WM_CLOSE,
    WM_LBUTTONDOWN,
    WM_LBUTTONUP,
    WM_MOUSEMOVE,
    WM_NCHITTEST,
)

log = logging.getLogger(__name__)


class PillInputMixin:
    def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        try:
            if msg == WM_NCHITTEST:
                screen_x, screen_y = self._coords(lparam)
                local_x = screen_x - self._x
                local_y = screen_y - self._y
                if MARGIN <= local_x < self._win_w - MARGIN and MARGIN <= local_y < self._win_h - MARGIN:
                    return 1  # HTCLIENT: the pill receives clicks and drags
                return -1  # HTTRANSPARENT: shadow clicks pass through
            if msg == WM_LBUTTONDOWN:
                self._mouse_down(lparam)
            elif msg == WM_MOUSEMOVE:
                self._mouse_move()
            elif msg == WM_LBUTTONUP:
                self._mouse_up(lparam)
            elif msg == WM_CLOSE:
                self._closing = True
                return 0
        except Exception as err:  # noqa: BLE001 - window callback must not raise into Win32
            log.warning("Pill window message failed: %s", err)
        api = self._require_api()
        return api.user32.CallWindowProcW(ctypes.c_void_p(self._old_proc), hwnd, msg, wparam, lparam)

    @staticmethod
    def _coords(lparam: int) -> tuple[int, int]:
        x = lparam & 0xFFFF
        y = (lparam >> 16) & 0xFFFF
        return (x - 65536 if x >= 32768 else x), (y - 65536 if y >= 32768 else y)

    def _mouse_down(self, lparam: int) -> None:
        api = self._require_api()
        x, y = self._coords(lparam)
        button = self._renderer.button_at(x, y)
        if button is not None:
            self._pressed = button
            api.user32.SetCapture(self._hwnd)
            return
        cursor = POINT()
        if api.user32.GetCursorPos(ctypes.byref(cursor)):
            self._drag_offset = (cursor.x - self._x, cursor.y - self._y)
            self._dragging = True
            api.user32.SetCapture(self._hwnd)

    def _mouse_move(self) -> None:
        if not self._dragging:
            return
        api = self._require_api()
        cursor = POINT()
        if not api.user32.GetCursorPos(ctypes.byref(cursor)):
            return
        new_x = cursor.x - self._drag_offset[0]
        new_y = cursor.y - self._drag_offset[1]
        if (new_x, new_y) != (self._x, self._y):
            self._x, self._y = new_x, new_y
            self._clamp()
            self._present()

    def _mouse_up(self, lparam: int) -> None:
        api = self._require_api()
        pressed = self._pressed
        was_dragging = self._dragging
        self._pressed = None
        self._dragging = False
        api.user32.ReleaseCapture()
        if was_dragging:
            self._save_position()
        if pressed is None:
            return
        x, y = self._coords(lparam)
        if self._renderer.button_at(x, y) != pressed:
            return
        callback = self._callbacks.get(pressed)
        if callback is None:
            return
        try:
            callback()
        except Exception as err:  # noqa: BLE001 - button callback runs inside Win32 message handling
            log.warning("Pill button %s failed: %s", pressed, err)
