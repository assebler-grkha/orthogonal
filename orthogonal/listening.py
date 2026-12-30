"""Capture lifecycle for voice listening, split out of the orchestrator."""

from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from orthogonal.speech_capture import SpeechCapture
from orthogonal.state import Phase

log = logging.getLogger(__name__)


class ListeningMixin:
    def _open_capture(self) -> Any | None:
        try:
            factory = self._capture_factory or SpeechCapture
            capture = factory()
            capture.start()
            return capture
        except Exception as err:  # noqa: BLE001 - microphone may be absent or busy
            log.warning("Auto listening unavailable, falling back to dictation: %s", err)
            return None

    def _start_auto_capture(self, capture: Any | None = None) -> bool:
        capture = capture or self._open_capture()
        if capture is None:
            return False
        self._capture = capture
        self._auto_active = True
        self._listen_dir = Path(tempfile.mkdtemp(prefix="orthogonal-listen-"))
        self._snapshot_seq = 0
        self._snapshot_task = None
        self._listen_task = asyncio.create_task(self._monitor_listening(capture))
        return True

    async def _monitor_listening(self, capture: Any) -> None:
        while self.state.phase == Phase.LISTENING.value and self._capture is capture:
            await asyncio.sleep(0.05)
            seen, last_loud = capture.activity()
            if not seen:
                if self._followup_deadline is not None and time.monotonic() >= self._followup_deadline:
                    log.info("Follow-up listening timed out after %.1f s", self._followup_timeout)
                    self._cancel_capture()
                    self.state.set_phase(Phase.IDLE)
                    await self._emit()
                    return
                continue
            idle = time.monotonic() - last_loud
            if idle >= self._pause_seconds:
                log.info("Auto listening finished after %.1f s pause", idle)
                await self.stop_listening()
                return
            if idle < self._snapshot_delay:
                self._discard_snapshot()
                continue
            if self._snapshot_task is None:
                self._begin_snapshot(capture)

    def _begin_snapshot(self, capture: Any) -> None:
        if self._listen_dir is None:
            return
        self._snapshot_seq += 1
        path = self._listen_dir / f"snapshot-{self._snapshot_seq}.wav"
        try:
            capture.write_wav(path)
        except Exception as err:  # noqa: BLE001 - snapshot is an optimization; full recording remains
            log.warning("Transcript snapshot failed: %s", err)
            return
        self._snapshot_task = asyncio.create_task(self.stt.transcribe_file(path))

    def _discard_snapshot(self) -> None:
        task = self._snapshot_task
        self._snapshot_task = None
        if task is None:
            return
        if task.done():
            self._consume_snapshot(task)
        else:
            task.add_done_callback(self._consume_snapshot)

    @staticmethod
    def _consume_snapshot(task: asyncio.Task[str]) -> None:
        try:
            task.result()
        except asyncio.CancelledError:
            return
        except Exception as err:  # noqa: BLE001 - discarded snapshots are best-effort
            log.debug("Discarded transcript snapshot failed: %s", err)

    async def _transcribe_capture(self, capture: Any, snapshot: asyncio.Task[str] | None) -> str:
        if snapshot is not None:
            try:
                return await snapshot
            except Exception as err:  # noqa: BLE001 - fall back to full recording
                log.warning("Snapshot transcription failed, using full recording: %s", err)
        if self._listen_dir is None:
            return ""
        self._snapshot_seq += 1
        path = self._listen_dir / f"final-{self._snapshot_seq}.wav"
        capture.write_wav(path)
        return await self.stt.transcribe_file(path)

    def _detach_capture(self) -> tuple[Any | None, asyncio.Task[str] | None]:
        capture = self._capture
        snapshot = self._snapshot_task
        monitor = self._listen_task
        self._capture = None
        self._snapshot_task = None
        self._listen_task = None
        self._auto_active = False
        self._followup_deadline = None
        if monitor is not None and monitor is not asyncio.current_task() and not monitor.done():
            monitor.cancel()
        if capture is not None:
            try:
                capture.stop()
            except Exception as err:  # noqa: BLE001 - cleanup must continue
                log.debug("Speech capture stop failed: %s", err)
        return capture, snapshot

    def _cleanup_listen_dir(self) -> None:
        listen_dir = self._listen_dir
        self._listen_dir = None
        if listen_dir is not None:
            shutil.rmtree(listen_dir, ignore_errors=True)

    def _cancel_capture(self) -> None:
        _capture, snapshot = self._detach_capture()
        if snapshot is not None:
            if not snapshot.done():
                snapshot.cancel()
            snapshot.add_done_callback(self._consume_snapshot)
        self._cleanup_listen_dir()


__all__ = ["ListeningMixin"]
