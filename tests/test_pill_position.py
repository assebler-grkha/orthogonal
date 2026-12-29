from __future__ import annotations

from orthogonal.pill import load_position, save_position


def test_position_roundtrip(tmp_path) -> None:
    path = tmp_path / "nested" / "pill_state.json"
    save_position(path, 320, 140)
    assert load_position(path) == (320, 140)


def test_position_missing_or_broken_returns_none(tmp_path) -> None:
    assert load_position(tmp_path / "absent.json") is None
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert load_position(broken) is None
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"x": "a", "y": 1}', encoding="utf-8")
    assert load_position(invalid) is None
