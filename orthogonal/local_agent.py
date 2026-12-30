"""Local tool-calling loop for the Bonsai provider."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote_plus

from orthogonal.errors import ProviderError, ToolDenied, ToolError
from orthogonal.providers import (
    build_messages,
    chat_completion_message,
    extract_tool_calls,
    message_text,
    parse_tool_call,
)
from orthogonal.tool_schemas import build_tool_schemas

log = logging.getLogger(__name__)

LOCAL_AGENT_SYSTEM_PROMPT = (
    "Ты — Орто, голосовой ассистент. Ты управляешь компьютером через предоставленные инструменты. "
    "Когда пользователь просит действие, всегда вызывай подходящий инструмент, не отказывайся и не говори, "
    "что не можешь это сделать. Никогда не выдумывай время, дату, погоду и результаты — для них вызывай "
    "инструмент. После выполнения инструмента кратко по-русски сообщи результат. Отвечай 1–2 предложениями."
)

ToolCaller = Callable[[str, dict[str, Any]], Awaitable[str]]
ReminderScheduler = Callable[[int, str], None]


async def _run_tool(
    name: str,
    args: dict[str, Any],
    available: set[str],
    call_tool: ToolCaller,
    schedule_reminder: ReminderScheduler,
) -> str:
    if not name:
        return "Ошибка: не удалось разобрать вызов инструмента."
    if name == "timer":
        try:
            seconds = int(args.get("seconds") or 0)
        except (TypeError, ValueError):
            seconds = 0
        if seconds <= 0:
            return "Ошибка: неверная длительность таймера."
        message = str(args.get("message") or "Таймер сработал")
        schedule_reminder(seconds, message)
        return f"Таймер установлен на {seconds} секунд."
    if name == "web_search":
        query = str(args.get("query") or "").strip()
        if not query:
            return "Ошибка: пустой поисковый запрос."
        try:
            # AGENT:HARDCODE [local_agent]: Russian web search uses Yandex by default.
            await call_tool("open_url", {"url": f"https://ya.ru/search/?text={quote_plus(query)}"})
        except ToolDenied:
            return "Пользователь отменил действие."
        except ToolError as err:
            return f"Ошибка: {err}"
        return f"Открыл поиск в интернете: {query}"
    if name not in available:
        return f"Ошибка: инструмент {name} недоступен."
    try:
        return str(await call_tool(name, args))
    except ToolDenied:
        return "Пользователь отменил действие."
    except ToolError as err:
        return f"Ошибка: {err}"


async def run_local_agent(
    provider: dict[str, Any],
    text: str,
    history: list[dict[str, str]],
    available: set[str],
    call_tool: ToolCaller,
    schedule_reminder: ReminderScheduler,
) -> str:
    messages = build_messages(text, history)
    if messages and messages[0].get("role") == "system":
        messages[0]["content"] = LOCAL_AGENT_SYSTEM_PROMPT
    tools = build_tool_schemas(available)
    last_result = ""
    for _ in range(5):
        message = await chat_completion_message(provider, messages, timeout=60.0, tools=tools)
        calls = extract_tool_calls(message)
        if not calls:
            reply = message_text(message).strip()
            if reply:
                return reply
            if last_result:
                return last_result
            raise ProviderError("Модель вернула пустой ответ")
        messages.append(
            {
                "role": "assistant",
                "content": str(message.get("content") or ""),
                "tool_calls": calls,
            }
        )
        for call in calls:
            name, args = parse_tool_call(call)
            log.info("Local tool call: %s %s", name, args)
            last_result = await _run_tool(name, args, available, call_tool, schedule_reminder)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": str(call.get("id") or name),
                    "content": last_result,
                }
            )
    return last_result or "Не получилось выполнить действие."


__all__ = ["LOCAL_AGENT_SYSTEM_PROMPT", "run_local_agent"]
