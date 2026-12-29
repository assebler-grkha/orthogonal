"""Always-on-top Windows pill window with the three selectable animations."""

from __future__ import annotations

import ctypes
import json
import logging
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from orthogonal.audio_level import MicLevelMonitor, output_level
from orthogonal.pill_input import PillInputMixin
from orthogonal.pill_win32 import (
    AC_SRC_ALPHA,
    AC_SRC_OVER,
    BITMAPINFO,
    BITMAPINFOHEADER,
    BLENDFUNCTION,
    GWLP_WNDPROC,
    MSG,
    PM_REMOVE,
    POINT,
    SIZE,
    SM_CXVIRTUALSCREEN,
    SM_CYVIRTUALSCREEN,
    SM_XVIRTUALSCREEN,
    SM_YVIRTUALSCREEN,
    SW_SHOWNOACTIVATE,
    ULW_ALPHA,
    WM_CLOSE,
    WNDPROC,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_POPUP,
    _load_api,
)

log = logging.getLogger(__name__)


def default_state_path() -> Path:
    from orthogonal.config import default_config_path

    return default_config_path().with_name("pill_state.json")


def load_position(path: Path | None) -> tuple[int, int] | None:
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        x, y = data.get("x"), data.get("y")
        if isinstance(x, int) and isinstance(y, int):
            return x, y
    except (OSError, ValueError, AttributeError) as err:
        log.debug("Pill position not loaded: %s", err)
    return None


def save_position(path: Path | None, x: int, y: int) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")
    except OSError as err:
        log.debug("Pill position not saved: %s", err)


class PillWindow(PillInputMixin):
    """Runs the Win32 layered window and animation loop on a daemon thread."""

    def __init__(
        self,
        animation: str,
        hotkey: str,
        on_finish: Callable[[], None],
        on_cancel: Callable[[], None],
        renderer_cls: Any,
        state_path: Path | None = None,
    ) -> None:
        self._state_path = state_path
        self._renderer_cls = renderer_cls
        self._animation = animation
        self._hotkey = hotkey
        self._callbacks: dict[str, Callable[[], None]] = {"finish": on_finish, "cancel": on_cancel}
        self._lock = threading.Lock()
        self._snapshot: dict[str, Any] = {"phase": "idle", "turn_id": 0}
        self._pending_snapshot: dict[str, Any] | None = None
        self._pending_animation: str | None = None
        self._pending_hotkey: str | None = None
        self._ready = threading.Event()
        self._ok = False
        self._closing = False
        self._api: SimpleNamespace | None = None
        self._renderer: Any = None
        self._hwnd = 0
        self._old_proc = 0
        self._wndproc_ref: Any = None
        self._memdc = 0
        self._hbm = 0
        self._bits: ctypes.c_void_p | None = None
        self._dib_w = 0
        self._dib_h = 0
        self._win_w = 0
        self._win_h = 0
        self._x = 0
        self._y = 28
        self._shown = False
        self._dragging = False
        self._drag_offset = (0, 0)
        self._pressed: str | None = None
        self._level_monitor: MicLevelMonitor | None = None
        self._listening = False
        self._thread = threading.Thread(target=self._thread_main, name="orthogonal-pill", daemon=True)
        self._thread.start()

    def wait_ready(self, timeout: float = 3.0) -> bool:
        return self._ready.wait(timeout) and self._ok

    def update(self, snapshot: dict[str, Any]) -> None:
        with self._lock:
            self._pending_snapshot = dict(snapshot)

    def set_animation(self, animation: str) -> None:
        with self._lock:
            self._pending_animation = animation

    def set_hotkey(self, hotkey: str) -> None:
        with self._lock:
            self._pending_hotkey = hotkey

    def close(self) -> None:
        self._closing = True
        hwnd = self._hwnd
        if hwnd and self._api is not None:
            self._api.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        self._thread.join(timeout=2.0)

    def _thread_main(self) -> None:
        try:
            self._api = _load_api()
            self._renderer = self._renderer_cls(self._animation, self._hotkey)
            self._create_window()
            self._loop()
        except Exception as err:  # noqa: BLE001 - UI failure must not crash the sidecar
            log.warning("Pill window failed: %s", err)
            self._ok = False
            self._ready.set()
        finally:
            self._cleanup()

    def _create_window(self) -> None:
        api = self._require_api()
        style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        hwnd = api.user32.CreateWindowExW(
            style, "STATIC", "Orthogonal", WS_POPUP, 0, 0, 100, 100, 0, 0, 0, None
        )
        if not hwnd:
            raise OSError(f"CreateWindowExW failed: {ctypes.GetLastError()}")
        self._hwnd = int(hwnd)
        old_proc = api.user32.GetWindowLongPtrW(self._hwnd, GWLP_WNDPROC)
        self._old_proc = int(old_proc or 0)
        callback = WNDPROC(self._wndproc)
        self._wndproc_ref = callback
        api.user32.SetWindowLongPtrW(self._hwnd, GWLP_WNDPROC, ctypes.cast(callback, ctypes.c_void_p))

    def _loop(self) -> None:
        api = self._require_api()
        last_render = 0.0
        needs_render = True
        while not self._closing:
            message = MSG()
            while api.user32.PeekMessageW(ctypes.byref(message), self._hwnd, 0, 0, PM_REMOVE):
                api.user32.TranslateMessage(ctypes.byref(message))
                api.user32.DispatchMessageW(ctypes.byref(message))
            snapshot, changed = self._take_pending()
            if changed:
                needs_render = True
            snapshot = self._with_level(snapshot)
            now = time.monotonic()
            interval = self._renderer.frame_interval(snapshot)
            animated = interval > 0
            deadline = self._renderer.next_change_at(now)
            due_deadline = deadline > 0 and now >= deadline
            if needs_render or due_deadline or (animated and now - last_render >= interval):
                frame = self._renderer.render(snapshot, now)
                self._ensure_dib(frame.size)
                raw = self._renderer.encode(frame)
                if self._bits is not None:
                    ctypes.memmove(self._bits, raw, len(raw))
                if not self._shown:
                    self._place_initial()
                    self._shown = True
                    api.user32.ShowWindow(self._hwnd, SW_SHOWNOACTIVATE)
                self._present()
                if not self._ok:
                    self._ok = True
                    self._ready.set()
                last_render = now
                needs_render = False
            time.sleep(0.008 if (animated or self._dragging) else 0.02)

    def _with_level(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        phase = str(snapshot.get("phase") or "idle")
        listening = phase == "listening"
        if listening and not self._listening:
            self._listening = True
            monitor = MicLevelMonitor()
            self._level_monitor = monitor if monitor.start() else None
        elif not listening and self._listening:
            self._listening = False
            if self._level_monitor is not None:
                self._level_monitor.stop()
                self._level_monitor = None
        if phase == "speaking":
            return {**snapshot, "level": output_level()}
        if self._level_monitor is None:
            return snapshot
        return {**snapshot, "level": self._level_monitor.level()}

    def _take_pending(self) -> tuple[dict[str, Any], bool]:
        changed = False
        with self._lock:
            if self._pending_snapshot is not None:
                self._snapshot = self._pending_snapshot
                self._pending_snapshot = None
                changed = True
            if self._pending_animation is not None:
                self._renderer.set_animation(self._pending_animation)
                self._pending_animation = None
                changed = True
            if self._pending_hotkey is not None:
                self._renderer.set_hotkey(self._pending_hotkey)
                self._pending_hotkey = None
                changed = True
        return self._snapshot, changed

    def _place_initial(self) -> None:
        api = self._require_api()
        loaded = load_position(self._state_path)
        if loaded is not None:
            self._x, self._y = loaded
            self._clamp()
            return
        left = api.user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = api.user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        screen_w = api.user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        self._x = left + max(0, (screen_w - self._dib_w) // 2)
        self._y = top + 28

    def _ensure_dib(self, size: tuple[int, int]) -> None:
        width, height = size
        if (width, height) == (self._dib_w, self._dib_h):
            return
        if self._win_w > 0:
            center = self._x + self._win_w // 2
            self._x = center - width // 2
        self._win_w, self._win_h = width, height
        self._clamp()
        api = self._require_api()
        if self._memdc:
            api.gdi32.DeleteDC(self._memdc)
            self._memdc = 0
        if self._hbm:
            api.gdi32.DeleteObject(self._hbm)
            self._hbm = 0
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        bits = ctypes.c_void_p()
        hbm = api.gdi32.CreateDIBSection(0, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not hbm or not bits.value:
            raise OSError(f"CreateDIBSection failed: {ctypes.GetLastError()}")
        memdc = api.gdi32.CreateCompatibleDC(0)
        api.gdi32.SelectObject(memdc, hbm)
        self._hbm = int(hbm)
        self._memdc = int(memdc)
        self._bits = bits
        self._dib_w, self._dib_h = width, height

    def _present(self) -> None:
        api = self._require_api()
        if not self._hwnd or not self._memdc:
            return
        destination = POINT(self._x, self._y)
        source = POINT(0, 0)
        size = SIZE(self._dib_w, self._dib_h)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        ok = api.user32.UpdateLayeredWindow(
            self._hwnd,
            0,
            ctypes.byref(destination),
            ctypes.byref(size),
            self._memdc,
            ctypes.byref(source),
            0,
            ctypes.byref(blend),
            ULW_ALPHA,
        )
        if not ok:
            log.debug("UpdateLayeredWindow failed: %s", ctypes.GetLastError())

    def _clamp(self) -> None:
        api = self._require_api()
        left = api.user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = api.user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        screen_w = api.user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        screen_h = api.user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        self._x = max(left, min(self._x, max(left, left + screen_w - self._win_w)))
        self._y = max(top, min(self._y, max(top, top + screen_h - self._win_h)))

    def _save_position(self) -> None:
        save_position(self._state_path, self._x, self._y)

    def _cleanup(self) -> None:
        if self._shown and self._state_path is not None:
            save_position(self._state_path, self._x, self._y)
        if self._level_monitor is not None:
            self._level_monitor.stop()
            self._level_monitor = None
            self._listening = False
        api = self._api
        if api is not None:
            if self._memdc:
                api.gdi32.DeleteDC(self._memdc)
                self._memdc = 0
            if self._hbm:
                api.gdi32.DeleteObject(self._hbm)
                self._hbm = 0
            if self._hwnd:
                api.user32.DestroyWindow(self._hwnd)
                self._hwnd = 0

    def _require_api(self) -> SimpleNamespace:
        if self._api is None:
            raise RuntimeError("Win32 API is not initialized")
        return self._api


def build_pill(
    animation: str,
    hotkey: str,
    on_finish: Callable[[], None],
    on_cancel: Callable[[], None],
    state_path: Path | None = None,
) -> PillWindow | None:
    if sys.platform != "win32":
        return None
    try:
        from orthogonal.pill_render import PillRenderer
    except ImportError as err:
        log.warning("Pill disabled: %s", err)
        return None
    window = PillWindow(
        animation,
        hotkey,
        on_finish,
        on_cancel,
        PillRenderer,
        state_path=state_path if state_path is not None else default_state_path(),
    )
    if not window.wait_ready(3.0):
        log.warning("Pill window did not start")
        window.close()
        return None
    return window
