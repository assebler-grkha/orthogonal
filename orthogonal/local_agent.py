"""Local tool-calling loop for the Bonsai provider."""

from __future__ import annotations

import json
import logging
import re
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
    "что не можешь это сделать. Работа с конкретной программой или её окном (браузер, Telegram, Word, Excel, "
    "Проводник, настройки, любое приложение) — это всегда задача DeskDive: сначала desktop_observe, затем "
    "desktop_act по id из последнего наблюдения. Если просят переключить вкладку, нажать кнопку, написать "
    "сообщение, изменить настройку, пролистать или выделить внутри программы — используй DeskDive, а не "
    "текстовый ответ и не общие инструменты. Общие инструменты (open_app, open_url, media_key, window_control, "
    "type_text, timer, web_search и т.п.) используй только для простых системных команд, запуска/открытия "
    "или когда DeskDive явно не подходит. Если просят просто посмотреть/рассказать, что на экране — вызови "
    "desktop_observe и ответь по его результату. desktop_observe также возвращает скриншот экрана: используй "
    "его, особенно если активное окно (например, Chrome) не отдаёт текстовое дерево элементов — не говори, что "
    "не видишь окно, сначала посмотри на скриншот; если нужная программа видна, но не активна — переключись на "
    "неё и снова вызови desktop_observe. Никогда не используй screenshot, чтобы посмотреть экран, окно, браузер "
    "или программу: screenshot только сохраняет файл по явной просьбе «сделай/сохрани скриншот», а для просмотра "
    "всегда нужен desktop_observe. Не повторяй один и тот же вызов инструмента. Если просят "
    "перечислить инструменты — перечисли доступные, но если просят действие — выполни его вызовом. Никогда "
    "не выдумывай время, дату, погоду и результаты — для них вызывай инструмент. После выполнения инструмента "
    "кратко по-русски сообщи результат. Отвечай 1–2 предложениями."
)

_LIST_TOOLS_RE = re.compile(r"(?i)(какие|список|перечисли|что ты умеешь|что умеешь).*(инструмент|тул|умеешь)")
_OBSERVE_REQUEST_RE = re.compile(
    r"(?i)(посмотри|посмотреть|покажи\s+экран|увидеть\s+экран|прочитай.*экран|"
    r"(что|какие|какое|какая|что\s+там).*(открыто|видно|на\s+экране|в\s+браузере|в\s+окне|в\s+программе))"
)
_TOOL_REQUEST_RE = re.compile(
    r"(?i)(deskdive|деск\s*драйв|нажми|кликни|тапни|открой|закрой|сверни|разверни|переключи|"
    r"посмотри на экран|покажи экран|сделай скриншот|скриншот|напиши|введи|вставь|напечатай|"
    r"заблокируй|поставь таймер|напомни|найди в интернете|загугли|включи|выключи|установи|"
    r"запусти|удали|скопируй|поставь лайк|подпишись|отправь|выбери|пролистни|"
    r"в браузере|в приложении|в программе|в окне|вкладк|кнопк|меню|сообщени|письм|"
    r"таблиц|документ|настройк)"
)


def _requests_action(text: str) -> bool:
    return not _LIST_TOOLS_RE.search(text) and bool(_TOOL_REQUEST_RE.search(text))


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
        result = await call_tool(name, args)
        return result if isinstance(result, str) else str(result)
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
    executed: set[tuple[str, str]] = set()
    cached: dict[tuple[str, str], str] = {}
    for attempt in range(5):
        message = await chat_completion_message(provider, messages, timeout=60.0, tools=tools)
        calls = extract_tool_calls(message)
        if not calls:
            reply = message_text(message).strip()
            if reply:
                if attempt == 0 and tools and _requests_action(text):
                    log.info("Local agent returned text for an action request; asking for a tool call")
                    messages.append({"role": "assistant", "content": reply})
                    hint = "Выполни это действие через подходящий инструмент, не отвечай просто текстом."
                    if "desktop_observe" in available and "desktop_act" in available:
                        hint = (
                            "Выполни это действие через DeskDive: сначала вызови desktop_observe, "
                            "затем desktop_act по id элемента; не отвечай просто текстом."
                        )
                    messages.append({"role": "user", "content": hint})
                    continue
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
        repeated = 0
        for call in calls:
            name, args = parse_tool_call(call)
            if name == "screenshot" and "desktop_observe" in available and _OBSERVE_REQUEST_RE.search(text):
                log.info("Local agent remapped screenshot to desktop_observe for a screen-view request")
                name, args = "desktop_observe", {}
            signature = (name, json.dumps(args, ensure_ascii=False, sort_keys=True))
            call_id = str(call.get("id") or name)
            if signature in executed:
                repeated += 1
                last_result = cached[signature]
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": "Повторный вызов не выполнен: инструмент уже вызывался с теми же аргументами. "
                        "Ответь пользователю по уже полученному результату.",
                    }
                )
                continue
            executed.add(signature)
            log.info("Local tool call: %s %s", name, args)
            last_result = await _run_tool(name, args, available, call_tool, schedule_reminder)
            cached[signature] = last_result
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": str(last_result),
                }
            )
            images = getattr(last_result, "images", ())
            if images:
                parts: list[dict[str, Any]] = [
                    {"type": "text", "text": "Скриншот экрана от DeskDive (последнее наблюдение):"}
                ]
                parts.extend({"type": "image_url", "image_url": {"url": url}} for url in images)
                messages.append({"role": "user", "content": parts})
        if repeated == len(calls) and last_result:
            return last_result
    return last_result or "Не получилось выполнить действие."


__all__ = ["LOCAL_AGENT_SYSTEM_PROMPT", "run_local_agent"]
