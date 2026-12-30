from __future__ import annotations

from pathlib import Path

import pytest

from orthogonal.errors import SttError
from orthogonal.stt.tinyasr import (
    CommandResult,
    TinyAsrStt,
    find_audiocpp_cli,
    find_tinyasr_model,
    parse_tinyasr_output,
)


def test_parse_tinyasr_output_prefers_text_output() -> None:
    stdout = 'family=tinyasr\ntask=asr\nspeech_segments=[{"text": "Привет"}]\ntext_output=Привет, это Орто.\n'
    assert parse_tinyasr_output(stdout) == "Привет, это Орто."
    assert (
        parse_tinyasr_output('text_output=\nspeech_segments=[{"text":"Раз"},{"text":"два"}]\n') == "Раз два"
    )
    assert parse_tinyasr_output("family=tinyasr\ntask=asr\ntext_output=\n") == ""
    assert parse_tinyasr_output("not json") == "not json"


@pytest.mark.asyncio
async def test_tinyasr_transcribes_file_via_cli(tmp_path: Path) -> None:
    model = tmp_path / "tinyasr.gguf"
    model.write_bytes(b"model")
    cli = tmp_path / "audiocpp_cli.exe"
    cli.write_bytes(b"cli")
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    calls: list[tuple[list[str], float]] = []

    async def fake_runner(args: list[str], timeout: float) -> CommandResult:
        calls.append((args, timeout))
        return CommandResult(0, "text_output=Привет, Орто\n")

    stt = TinyAsrStt(
        model_path=str(model),
        cli_path=str(cli),
        language="ru",
        backend="cpu",
        threads=2,
        runner=fake_runner,
    )
    assert await stt.transcribe_file(audio) == "Привет, Орто"
    assert calls[0][0][0] == str(cli)
    assert "--family" in calls[0][0] and "tinyasr" in calls[0][0]
    assert "--language" in calls[0][0] and "ru" in calls[0][0]
    assert calls[0][1] == 60.0


@pytest.mark.asyncio
async def test_tinyasr_reports_missing_files(tmp_path: Path) -> None:
    stt = TinyAsrStt(
        model_path=str(tmp_path / "missing.gguf"),
        cli_path=str(tmp_path / "missing.exe"),
    )
    with pytest.raises(SttError, match="Модель TinyASR не найдена"):
        await stt.transcribe_file(tmp_path / "audio.wav")
    with pytest.raises(SttError, match="поточную диктовку"):
        await stt.start_dictation()


def test_tinyasr_resolvers_use_env_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = tmp_path / "model.gguf"
    model.write_bytes(b"x")
    cli = tmp_path / "cli.exe"
    cli.write_bytes(b"x")
    monkeypatch.setenv("ORTHOGONAL_TINYASR_MODEL", str(model))
    monkeypatch.setenv("ORTHOGONAL_AUDIOCPP_CLI", str(cli))
    assert find_tinyasr_model() == model
    assert find_audiocpp_cli() == cli
