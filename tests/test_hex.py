from __future__ import annotations

import pytest

from orthogonal.errors import SttError
from orthogonal.stt.hex import CommandResult, HexStt


def _runner(results: list[CommandResult]):
    calls: list[list[str]] = []

    async def run(args: list[str]) -> CommandResult:
        calls.append(args)
        if not results:
            raise AssertionError(f"unexpected call: {args}")
        return results.pop(0)

    return run, calls


@pytest.mark.asyncio
async def test_start_and_stop_dictation() -> None:
    runner, calls = _runner(
        [
            CommandResult(0, '{"ok":true}'),
            CommandResult(0, '{"text":"привет мир"}'),
        ]
    )
    stt = HexStt("hex.com", runner)
    await stt.start_dictation()
    text = await stt.stop_dictation()
    assert text == "привет мир"
    assert calls[0] == ["hex.com", "dictation", "start", "--json"]
    assert calls[1] == ["hex.com", "dictation", "stop", "--print", "--json"]


@pytest.mark.asyncio
async def test_no_speech_exit_code_4_returns_empty() -> None:
    runner, _calls = _runner([CommandResult(4, "", '{"code":"no-speech"}')])
    stt = HexStt("hex.com", runner)
    assert await stt.stop_dictation() == ""


@pytest.mark.asyncio
async def test_stop_failure_raises_with_message() -> None:
    runner, _calls = _runner([CommandResult(1, "", '{"message":"not-recording"}')])
    stt = HexStt("hex.com", runner)
    with pytest.raises(SttError, match="not-recording"):
        await stt.stop_dictation()


@pytest.mark.asyncio
async def test_transcribe_file_nested_json() -> None:
    runner, calls = _runner([CommandResult(0, 'log line\n{"data":{"text":"фраза"},"ok":true}')])
    stt = HexStt("hex.com", runner)
    text = await stt.transcribe_file("C:/tmp/a.wav")  # type: ignore[arg-type]
    assert text == "фраза"
    assert calls == [["hex.com", "transcribe", "C:/tmp/a.wav", "--json"]]


@pytest.mark.asyncio
async def test_transcribe_file_no_speech_returns_empty() -> None:
    runner, _calls = _runner(
        [
            CommandResult(
                4, '{"version":6,"status":"error","code":"no-speech","message":"no speech was heard"}'
            )
        ]
    )
    stt = HexStt("hex.com", runner)
    assert await stt.transcribe_file("C:/tmp/silence.wav") == ""  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_missing_hex_binary_raises_stt_error() -> None:
    from orthogonal.stt.hex import run_subprocess

    with pytest.raises(SttError, match="Hex не найден"):
        await run_subprocess(["C:/definitely/missing/hex.com", "dictation", "start"])
