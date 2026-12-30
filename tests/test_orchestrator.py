from __future__ import annotations

import asyncio
import contextlib
import time
from pathlib import Path

import pytest

from orthogonal.config import Settings
from orthogonal.fast_actions import parse_fast_action
from orthogonal.orchestrator import Orchestrator
from orthogonal.tools.registry import ToolRegistry, ToolSpec


class FakeStt:
    def __init__(self, text: str = "привет") -> None:
        self.text = text
        self.started = 0
        self.stopped = 0
        self.cancelled = 0
        self.transcribed: list[Path] = []

    async def start_dictation(self) -> None:
        self.started += 1

    async def stop_dictation(self) -> str:
        self.stopped += 1
        return self.text

    async def cancel_dictation(self) -> None:
        self.cancelled += 1

    async def transcribe_file(self, path: Path) -> str:
        self.transcribed.append(path)
        return self.text


class FakeCapture:
    def __init__(self) -> None:
        self.speech_seen = False
        self.last_loud = 0.0
        self.started = 0
        self.stopped = 0
        self.files: list[Path] = []
        self.rms_values: list[float] = []
        self.reset_keep: list[float] = []
        self.trim_keep: list[float] = []

    def start(self) -> None:
        self.started += 1

    def stop(self) -> None:
        self.stopped += 1

    def activity(self) -> tuple[bool, float]:
        return self.speech_seen, self.last_loud

    def set_speech_rms(self, rms: float) -> None:
        self.rms_values.append(rms)

    def reset(self, keep_seconds: float = 0.0) -> None:
        self.reset_keep.append(keep_seconds)
        self.speech_seen = False
        self.last_loud = 0.0

    def trim(self, keep_seconds: float = 0.35) -> None:
        self.trim_keep.append(keep_seconds)
        self.speech_seen = True
        self.last_loud = time.monotonic()

    def write_wav(self, path: Path) -> None:
        path.write_bytes(b"RIFF")
        self.files.append(path)


class FakeTts:
    name = "fake"

    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.stopped = 0

    async def speak(self, text: str) -> None:
        self.spoken.append(text)

    async def stop(self) -> None:
        self.stopped += 1


class FakeBridge:
    def __init__(self) -> None:
        self.fast: list[tuple[str, list]] = []
        self.actions: list[tuple[str, list]] = []

    async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str:
        self.fast.append((text, history))
        return "ответ"

    async def run_action(self, text: str, history: list[dict[str, str]]) -> str:
        self.actions.append((text, history))
        return "сделано"

    async def confirm(self, text: str, tool: str, args: dict, risk: str) -> bool:
        return True


async def _wait_idle(orch: Orchestrator, timeout: float = 2.0) -> None:
    await _wait_until(lambda: orch.snapshot()["phase"] == "idle", timeout)


async def _wait_until(predicate, timeout: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_listening_flow_sends_transcript_to_fast_path() -> None:
    stt = FakeStt("как дела?")
    tts = FakeTts()
    bridge = FakeBridge()
    orch = Orchestrator(Settings(speak=True), stt, tts, bridge)
    started = await orch.start_listening()
    assert started == {"ok": True}
    assert orch.snapshot()["phase"] == "listening"
    result = await orch.stop_listening()
    assert result["ok"] is True and result["text"] == "как дела?"
    await _wait_until(lambda: orch.snapshot()["phase"] == "listening")
    assert bridge.fast[0][0] == "как дела?"
    assert tts.spoken == ["ответ"]
    assert orch.memory.snapshot() == [
        {"role": "user", "text": "как дела?"},
        {"role": "assistant", "text": "ответ"},
    ]
    await orch.cancel()


@pytest.mark.asyncio
async def test_external_provider_handles_fast_route(monkeypatch) -> None:
    called: dict = {}

    async def fake_chat(provider, messages):
        called["provider"] = provider
        called["messages"] = messages
        return "ответ внешнего провайдера"

    monkeypatch.setattr("orthogonal.orchestrator.chat_completion", fake_chat)
    settings = Settings(
        speak=False,
        active_provider="p1",
        providers=[
            {
                "id": "p1",
                "name": "Omni",
                "base_url": "http://127.0.0.1:9000/v1",
                "api_key": "k",
                "model": "model-x",
            }
        ],
    )
    bridge = FakeBridge()
    orch = Orchestrator(settings, FakeStt(), FakeTts(), bridge)
    started = await orch.ask("как дела?", "fast")
    assert started["ok"] is True
    await _wait_idle(orch)
    assert called["provider"]["model"] == "model-x"
    assert called["messages"][-1]["content"] == "как дела?"
    assert bridge.fast == []
    assert orch.snapshot()["reply_text"] == "ответ внешнего провайдера"


@pytest.mark.asyncio
async def test_toggle_listening_starts_and_stops() -> None:
    stt = FakeStt("как дела?")
    tts = FakeTts()
    bridge = FakeBridge()
    orch = Orchestrator(Settings(speak=True), stt, tts, bridge)
    started = await orch.toggle_listening()
    assert started == {"ok": True}
    assert orch.snapshot()["phase"] == "listening"
    stopped = await orch.toggle_listening()
    assert stopped["ok"] is True and stopped["text"] == "как дела?"
    await _wait_until(lambda: orch.snapshot()["phase"] == "listening")
    assert bridge.fast[0][0] == "как дела?"
    assert tts.spoken == ["ответ"]
    await orch.cancel()


@pytest.mark.asyncio
async def test_tool_confirmation_sets_permission_state() -> None:
    from orthogonal.tools.registry import ToolRegistry, ToolSpec

    seen: list[tuple[str, str]] = []
    states: list[dict] = []

    async def emit(snapshot: dict) -> None:
        states.append(snapshot)

    class ConfirmBridge(FakeBridge):
        async def confirm(self, text: str, tool: str, args: dict, risk: str) -> bool:
            seen.append((tool, orch.snapshot()["permission"]))
            return True

    async def handler(_args: dict) -> str:
        return "ok"

    registry = ToolRegistry()
    registry.register(ToolSpec("danger", "danger tool", "dangerous", handler))
    orch = Orchestrator(
        Settings(confirm_mode="dangerous"), FakeStt(), FakeTts(), ConfirmBridge(), registry, emit
    )
    assert await orch.call_tool("danger", {}) == "ok"
    assert seen == [("danger", "danger")]
    assert orch.snapshot()["permission"] == ""
    assert any(state["permission"] == "danger" for state in states)


@pytest.mark.asyncio
async def test_action_speaks_generated_progress_phrase_before_reply() -> None:
    class ProgressBridge(FakeBridge):
        def __init__(self) -> None:
            super().__init__()
            self.release = asyncio.Event()

        async def run_action(self, text: str, history: list[dict[str, str]]) -> str:
            self.actions.append((text, history))
            await self.release.wait()
            return "Готово."

        async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str:
            self.fast.append((text, history))
            return "«Сейчас посмотрю прогноз погоды, подожди.»"

    bridge = ProgressBridge()
    tts = FakeTts()
    orch = Orchestrator(Settings(speak=True), FakeStt(), tts, bridge)
    started = await orch.ask("посмотри прогноз погоды", "action")
    assert started["ok"] is True
    await _wait_until(lambda: tts.spoken == ["Сейчас посмотрю прогноз погоды, подожди."])
    assert orch.snapshot()["phase"] == "acting"
    bridge.release.set()
    await _wait_idle(orch)
    assert tts.spoken == ["Сейчас посмотрю прогноз погоды, подожди.", "Готово."]
    assert bridge.actions[0][0] == "посмотри прогноз погоды"


@pytest.mark.asyncio
async def test_reply_is_spoken_sentence_by_sentence() -> None:
    class LongBridge(FakeBridge):
        async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str:
            self.fast.append((text, history))
            return "Первое предложение. Второе предложение!"

    tts = FakeTts()
    orch = Orchestrator(Settings(speak=True), FakeStt(), tts, LongBridge())
    await orch.ask("расскажи")
    await _wait_idle(orch)
    assert tts.spoken == ["Первое предложение.", "Второе предложение!"]
    assert orch.snapshot()["partial"] == "Первое предложение. Второе предложение!"


@pytest.mark.asyncio
async def test_fast_local_action_skips_model_and_handles_media_and_url() -> None:
    from orthogonal.tools.registry import ToolRegistry
    from orthogonal.tools.windows import register_windows_tools

    opened: list[str] = []
    keys: list[str] = []
    registry = ToolRegistry()
    register_windows_tools(registry, opener=opened.append, media_key=keys.append, type_text=lambda _t: None)
    bridge = FakeBridge()
    tts = FakeTts()
    orch = Orchestrator(Settings(speak=True), FakeStt(), tts, bridge, registry)
    started = await orch.ask("открой ютуб")
    assert started["route"] == "fast"
    await _wait_idle(orch)
    assert opened == ["https://www.youtube.com"]
    assert bridge.fast == [] and bridge.actions == []
    assert tts.spoken == ["Открыл сайт"]
    started = await orch.ask("сделай громче")
    assert started["route"] == "fast"
    await _wait_idle(orch)
    assert keys == ["volume_up"] * 5
    started = await orch.ask("поставь на паузу")
    await _wait_idle(orch)
    assert keys.count("play_pause") == 1
    assert bridge.fast == [] and bridge.actions == []


@pytest.mark.asyncio
async def test_explicit_action_mode_bypasses_fast_actions() -> None:
    bridge = FakeBridge()
    orch = Orchestrator(Settings(speak=False), FakeStt(), FakeTts(), bridge)
    started = await orch.ask("сделай громче", "action")
    assert started["route"] == "action"
    await _wait_idle(orch)
    assert bridge.actions[0][0] == "сделай громче"


@pytest.mark.asyncio
async def test_opencode_mention_bypasses_fast_actions() -> None:
    bridge = FakeBridge()
    orch = Orchestrator(Settings(speak=False), FakeStt(), FakeTts(), bridge)
    started = await orch.ask("через ОпенКод сделай громче", "auto")
    assert started["route"] == "action"
    await _wait_idle(orch)
    assert bridge.actions[0][0] == "через ОпенКод сделай громче"


@pytest.mark.asyncio
async def test_empty_transcript_returns_to_idle() -> None:
    stt = FakeStt("")
    orch = Orchestrator(Settings(), stt, FakeTts(), FakeBridge())
    await orch.start_listening()
    result = await orch.stop_listening()
    assert result == {"ok": True, "text": "", "route": ""}
    assert orch.snapshot()["phase"] == "idle"


@pytest.mark.asyncio
async def test_cancel_while_listening_cancels_dictation() -> None:
    stt = FakeStt()
    tts = FakeTts()
    orch = Orchestrator(Settings(), stt, tts, FakeBridge())
    await orch.start_listening()
    result = await orch.cancel()
    assert result["ok"] is True
    assert stt.cancelled == 1
    assert tts.stopped == 1
    assert orch.snapshot()["phase"] == "idle"


@pytest.mark.asyncio
async def test_shutdown_while_listening_cancels_dictation() -> None:
    stt = FakeStt()
    tts = FakeTts()
    orch = Orchestrator(Settings(), stt, tts, FakeBridge())
    await orch.start_listening()
    await orch.shutdown()
    assert stt.cancelled == 1
    assert tts.stopped == 1


@pytest.mark.asyncio
async def test_auto_listen_starts_transcription_during_pause_and_sends_request() -> None:
    started = asyncio.Event()

    class SlowStt(FakeStt):
        async def transcribe_file(self, path: Path) -> str:
            self.transcribed.append(path)
            started.set()
            await asyncio.sleep(0.08)
            return self.text

    stt = SlowStt("привет")
    captures: list[FakeCapture] = []

    def make_capture() -> FakeCapture:
        capture = FakeCapture()
        captures.append(capture)
        return capture

    bridge = FakeBridge()
    orch = Orchestrator(
        Settings(speak=False),
        stt,
        FakeTts(),
        bridge,
        auto_listen=True,
        capture_factory=make_capture,
        pause_seconds=0.25,
        snapshot_delay=0.05,
    )
    assert await orch.start_listening() == {"ok": True}
    captures[0].speech_seen = True
    captures[0].last_loud = time.monotonic()
    await asyncio.wait_for(started.wait(), timeout=1.0)
    assert len(stt.transcribed) == 1
    await _wait_until(lambda: len(captures) == 2 and orch.snapshot()["phase"] == "listening")
    assert stt.started == 0
    assert len(stt.transcribed) == 1
    assert captures[0].stopped == 1
    assert bridge.fast[0][0] == "привет"
    await orch.cancel()


@pytest.mark.asyncio
async def test_voice_turn_resumes_listening_after_answer() -> None:
    captures: list[FakeCapture] = []

    def make_capture() -> FakeCapture:
        capture = FakeCapture()
        captures.append(capture)
        return capture

    stt = FakeStt("привет")
    bridge = FakeBridge()
    orch = Orchestrator(
        Settings(speak=False),
        stt,
        FakeTts(),
        bridge,
        auto_listen=True,
        capture_factory=make_capture,
        pause_seconds=0.1,
        snapshot_delay=0.05,
    )
    await orch.start_listening()
    captures[0].speech_seen = True
    captures[0].last_loud = time.monotonic()
    await _wait_until(lambda: len(captures) == 2 and orch.snapshot()["phase"] == "listening")
    assert bridge.fast[0][0] == "привет"
    await orch.cancel()


@pytest.mark.asyncio
async def test_voice_turn_reuses_capture_started_during_reply() -> None:
    captures: list[FakeCapture] = []

    def make_capture() -> FakeCapture:
        capture = FakeCapture()
        captures.append(capture)
        return capture

    orch = Orchestrator(
        Settings(speak=True),
        FakeStt("привет"),
        FakeTts(),
        FakeBridge(),
        auto_listen=True,
        capture_factory=make_capture,
        pause_seconds=0.1,
        snapshot_delay=0.05,
    )
    await orch.ask("привет", mode="fast", resume_listening=True)
    await _wait_until(lambda: orch.snapshot()["phase"] == "listening")
    assert len(captures) == 1
    assert captures[0].started == 1
    assert captures[0].reset_keep[-1] == 0.0
    await orch.cancel()
    assert captures[0].stopped == 1


@pytest.mark.asyncio
async def test_barge_in_stops_tts_and_keeps_microphone_capture() -> None:
    captures: list[FakeCapture] = []

    def make_capture() -> FakeCapture:
        capture = FakeCapture()
        captures.append(capture)
        return capture

    class BlockingTts(FakeTts):
        def __init__(self) -> None:
            super().__init__()
            self.release = asyncio.Event()
            self.blocked = False

        async def speak(self, text: str) -> None:
            self.spoken.append(text)
            if self.blocked:
                return
            self.blocked = True
            captures[0].speech_seen = True
            captures[0].last_loud = time.monotonic()
            await self.release.wait()

        async def stop(self) -> None:
            self.stopped += 1
            self.release.set()

    tts = BlockingTts()
    stt = FakeStt("привет")
    orch = Orchestrator(
        Settings(speak=True),
        stt,
        tts,
        FakeBridge(),
        auto_listen=True,
        capture_factory=make_capture,
        pause_seconds=0.1,
        snapshot_delay=0.05,
    )
    await orch.ask("привет", mode="fast", resume_listening=True)
    await _wait_until(lambda: len(stt.transcribed) >= 1)
    assert tts.stopped == 1
    assert len(captures) == 1
    assert captures[0].started == 1
    assert 0.35 in captures[0].trim_keep
    await orch.cancel()
    assert captures[0].stopped >= 1


@pytest.mark.asyncio
async def test_barge_in_threshold_accounts_for_loud_tts_echo(monkeypatch: pytest.MonkeyPatch) -> None:
    capture = FakeCapture()
    orch = Orchestrator(
        Settings(speak=True),
        FakeStt(),
        FakeTts(),
        FakeBridge(),
        auto_listen=True,
        capture_factory=lambda: capture,
    )
    orch.state.phase = "speaking"
    monkeypatch.setattr("orthogonal.orchestrator.output_level", lambda: 1.0)
    event = asyncio.Event()
    task = asyncio.create_task(orch._watch_barge_in(capture, event))
    await _wait_until(lambda: bool(capture.rms_values), timeout=1.0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert max(capture.rms_values) >= 0.1
    assert not event.is_set()


def test_default_pause_timings_are_shorter() -> None:
    orch = Orchestrator(Settings(), FakeStt(), FakeTts(), FakeBridge())
    assert orch._pause_seconds == 1.2
    assert orch._snapshot_delay == 0.25


def test_speech_capture_threshold_and_reset() -> None:
    from orthogonal.speech_capture import SpeechCapture

    capture = SpeechCapture()
    capture._audio = bytearray(b"x" * 2000)
    capture._speech_seen = True
    capture._last_loud = 12.0
    capture.set_speech_rms(0.03)
    assert capture._speech_rms == 0.03
    capture.reset(keep_seconds=0.01)
    assert len(capture._audio) == int(capture._rate * 0.01) * 2
    assert capture.activity() == (False, 0.0)
    capture.trim(0.01)
    seen, last_loud = capture.activity()
    assert seen is True and last_loud > 0
    capture.reset()
    assert capture._audio == bytearray()
    assert capture.activity() == (False, 0.0)


@pytest.mark.asyncio
async def test_initial_listening_times_out_without_speech() -> None:
    capture = FakeCapture()
    orch = Orchestrator(
        Settings(),
        FakeStt(),
        FakeTts(),
        FakeBridge(),
        auto_listen=True,
        capture_factory=lambda: capture,
        listen_timeout=0.1,
    )
    assert await orch.start_listening() == {"ok": True}
    await _wait_until(lambda: orch.snapshot()["phase"] == "idle", timeout=1.0)
    assert capture.stopped == 1


@pytest.mark.asyncio
async def test_followup_listening_times_out_without_speech() -> None:
    capture = FakeCapture()
    stt = FakeStt()
    orch = Orchestrator(
        Settings(speak=False),
        stt,
        FakeTts(),
        FakeBridge(),
        auto_listen=True,
        capture_factory=lambda: capture,
        followup_timeout=0.1,
    )
    assert await orch.start_listening(followup=True) == {"ok": True}
    await _wait_until(lambda: orch.snapshot()["phase"] == "idle", timeout=1.0)
    assert capture.stopped == 1
    assert stt.transcribed == []


@pytest.mark.asyncio
async def test_auto_listen_cancel_stops_capture() -> None:
    capture = FakeCapture()
    orch = Orchestrator(
        Settings(),
        FakeStt(),
        FakeTts(),
        FakeBridge(),
        auto_listen=True,
        capture_factory=lambda: capture,
    )
    await orch.start_listening()
    await orch.cancel()
    assert capture.stopped == 1
    assert orch.snapshot()["phase"] == "idle"


@pytest.mark.asyncio
async def test_busy_rejects_second_ask() -> None:
    class SlowBridge(FakeBridge):
        async def fast_answer(self, text: str, history: list[dict[str, str]]) -> str:
            await asyncio.sleep(0.1)
            return "медленно"

    orch = Orchestrator(Settings(speak=False), FakeStt(), FakeTts(), SlowBridge())
    first = await orch.ask("привет")
    second = await orch.ask("ещё")
    assert first["ok"] is True
    assert second["ok"] is False
    await _wait_idle(orch)


@pytest.mark.asyncio
async def test_fast_action_uses_tool_result_for_time() -> None:
    registry = ToolRegistry()

    async def time_handler(_args):
        return "Сейчас 15 часов 5 минут"

    registry.register(ToolSpec("time_date", "time", "safe", time_handler))
    tts = FakeTts()
    orch = Orchestrator(Settings(speak=True), FakeStt(), tts, FakeBridge(), tools=registry)
    started = await orch.ask("который час")
    assert started["route"] == "fast"
    await _wait_idle(orch)
    assert tts.spoken == ["Сейчас 15 часов 5 минут"]


@pytest.mark.asyncio
async def test_timer_reminder_is_announced_and_cancelled_on_shutdown() -> None:
    tts = FakeTts()
    orch = Orchestrator(Settings(speak=True), FakeStt(), tts, FakeBridge())
    started = await orch.ask("поставь таймер на 5 минут")
    assert started["route"] == "fast"
    await _wait_idle(orch)
    assert any("таймер на 5 минут" in text for text in tts.spoken)
    orch._reminders.schedule(200, "Долгий таймер")
    orch._reminders.schedule(0.02, "Проверь плиту")
    await _wait_until(lambda: any("Проверь плиту" in text for text in tts.spoken))
    await _wait_idle(orch)
    assert any(text == "Напоминание: Проверь плиту" for text in tts.spoken)
    assert orch.snapshot()["reply_text"] == "Напоминание: Проверь плиту"
    await _wait_until(lambda: len(orch._reminders) == 2)
    await orch.shutdown()
    assert len(orch._reminders) == 0


def test_timer_parser_action() -> None:
    action = parse_fast_action("напомни через 5 минут выключить плиту")
    assert action is not None and action.tool == "reminder"
    assert action.args["seconds"] == 300 and action.args["message"] == "выключить плиту"
