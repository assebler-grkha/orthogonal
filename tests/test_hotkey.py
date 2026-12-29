from __future__ import annotations

from orthogonal.hotkey import MOD_ALT, MOD_CONTROL, parse_hotkey


def test_parse_hotkey_ctrl_alt_space() -> None:
    assert parse_hotkey("Ctrl+Alt+Space") == (MOD_CONTROL | MOD_ALT, 0x20)


def test_parse_hotkey_letters_and_function_keys() -> None:
    assert parse_hotkey("Ctrl+Shift+K") == (MOD_CONTROL | 0x0004, ord("K"))
    assert parse_hotkey("Alt+F9") == (MOD_ALT, 0x78)


def test_parse_hotkey_rejects_invalid() -> None:
    assert parse_hotkey("") is None
    assert parse_hotkey("Ctrl+Unknown") is None
    assert parse_hotkey("Ctrl+Alt") is None
