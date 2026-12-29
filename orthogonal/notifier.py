"""Desktop toasts for assistant status and replies."""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
from typing import Any

log = logging.getLogger(__name__)

_TOAST_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$nodes = $xml.GetElementsByTagName('text')
$nodes.Item(0).AppendChild($xml.CreateTextNode($env:ORTHOGONAL_TOAST_TITLE)) > $null
$nodes.Item(1).AppendChild($xml.CreateTextNode($env:ORTHOGONAL_TOAST_MESSAGE)) > $null
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
"""


class WindowsToastNotifier:
    """Shows Windows toasts from a background thread without extra dependencies."""

    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[str, str] | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="orthogonal-toast", daemon=True)
        self._thread.start()

    def notify(self, title: str, message: str) -> None:
        text = message.strip()
        if not text:
            return
        self._queue.put((title, text))

    def close(self) -> None:
        self._queue.put(None)

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            if sys.platform != "win32":
                continue
            title, message = item
            env = {
                **os.environ,
                "ORTHOGONAL_TOAST_TITLE": title,
                "ORTHOGONAL_TOAST_MESSAGE": message,
            }
            try:
                subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-WindowStyle",
                        "Hidden",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-Command",
                        _TOAST_SCRIPT,
                    ],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as err:
                log.debug("Toast notification failed: %s", err)


class StateNotifications:
    """Turns assistant state snapshots into user-facing toast messages."""

    def __init__(self, notifier: Any) -> None:
        self._notifier = notifier
        self._last_phase = ""
        self._voice = False
        self._reply_turn = -1
        self._error_turn = -1

    def update(self, snapshot: dict[str, Any]) -> None:
        phase = str(snapshot.get("phase") or "")
        turn = int(snapshot.get("turn_id") or 0)
        reply = str(snapshot.get("reply_text") or "").strip()
        error = str(snapshot.get("error") or "").strip()
        if phase != self._last_phase:
            if phase == "listening":
                self._notifier.notify("Орто", "Слушаю...")
                self._voice = True
            elif phase in ("thinking", "acting"):
                self._notifier.notify("Орто", "Думаю...")
                self._voice = False
            elif phase == "idle":
                if self._voice and not reply:
                    self._notifier.notify("Орто", "Речь не распознана.")
                self._voice = False
            elif phase == "error":
                self._voice = False
            self._last_phase = phase
        if phase in ("speaking", "idle") and reply and turn != self._reply_turn:
            self._notifier.notify("Орто", reply)
            self._reply_turn = turn
        if phase == "error" and error and turn != self._error_turn:
            self._notifier.notify("Орто: ошибка", error)
            self._error_turn = turn
