"""Heuristic router: quick question (fast) vs OpenCode action by explicit mention."""

from __future__ import annotations

import re

_FAST_RE = re.compile(r"^/?(fast|быстро|ответь)\b", re.IGNORECASE)
_OPENCODE_RE = re.compile(
    r"(?<![a-zа-яё])(opencode|open\s+code|опен\s*код[а-яё]*|deskdive|деск\s*драйв[а-яё]*)(?![a-zа-яё])",
    re.IGNORECASE,
)


def mentions_opencode(text: str) -> bool:
    return bool(_OPENCODE_RE.search(text))


def decide_route(text: str, mode: str = "auto", default_mode: str = "auto") -> str:
    if mode in ("fast", "action"):
        return mode
    if default_mode in ("fast", "action"):
        return default_mode
    stripped = text.strip()
    if _FAST_RE.match(stripped):
        return "fast"
    if mentions_opencode(stripped):
        return "action"
    return "fast"
