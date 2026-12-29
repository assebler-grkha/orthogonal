"""Heuristic router: quick question (fast) vs action/tooling (action)."""

from __future__ import annotations

import re

_FAST_RE = re.compile(r"^/?(fast|быстро|ответь)\b", re.IGNORECASE)
_ACTION_RE = re.compile(
    r"(^|[\s,])"
    r"(открой|запусти|включи|выключи|поставь|вставь|скопируй|переключи|"
    r"отправь|напиши|создай|удали|исправь|замени|сделай|выполни|"
    r"найди|покажи|прочитай|запомни|напомни|установи|скачай|"
    r"open|launch|run|start|create|delete|fix|find|show|read|play|pause|"
    r"search|remember|remind|set)\b",
    re.IGNORECASE,
)
_SYSTEM_RE = re.compile(
    r"(громкост|звук|медиа|трек|плейлист|скриншот|буфер|обмена|"
    r"deja|agentdb|mcp|плагин|инструмент|файл|папк|проект|ссылк|сайт|url|"
    r"volume|clipboard|screenshot|plugin|tool)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def decide_route(text: str, mode: str = "auto", default_mode: str = "auto") -> str:
    if mode in ("fast", "action"):
        return mode
    if default_mode in ("fast", "action"):
        return default_mode
    stripped = text.strip()
    lower = stripped.lower()
    if _FAST_RE.match(lower):
        return "fast"
    if len(stripped) > 220:
        return "action"
    if _URL_RE.search(stripped) or _ACTION_RE.search(lower) or _SYSTEM_RE.search(lower):
        return "action"
    return "fast"
