"""Local tool-calling loop for the Bonsai provider."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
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
    "всегда нужен desktop_observe. Если активное окно не та программа, которую просит пользователь, сначала "
    "переключись/открой её (open_app, window_control) или скажи, что она не открыта; не выдумывай содержимое "
    "экрана и не описывай то, чего нет в window/наблюдении/скриншоте. Не повторяй один и тот же вызов инструмента. Если просят "
    "перечислить инструменты — перечисли доступные, но если просят действие — выполни его вызовом. Никогда "
    "не выдумывай время, дату, погоду и результаты — для них вызывай инструмент. После выполнения инструмента "
    "кратко по-русски сообщи результат. Отвечай 1–2 предложениями."
)

_LIST_TOOLS_RE = re.compile(r"(?i)(какие|список|перечисли|что ты умеешь|что умеешь).*(инструмент|тул|умеешь)")
_DESKDIVE_APP_RE = re.compile(
    r"(?i)(deskdive|деск\s*драйв|браузер|chrome|хром|firefox|firefox|edge|telegram|телеграм|"
    r"whatsapp|word|excel|проводник|блокнот|настройк|вкладк|страниц|сайт|приложени|программ|"
    r"окн|экран|кнопк|меню|сообщени|письм|таблиц|документ|чат)"
)
_DESKDIVE_ACTION_RE = re.compile(
    r"(?i)(нажми|кликни|тапни|напиши|введи|вставь|напечатай|отправь|переключ|закрой|открой|"
    r"сверни|разверн|пролист|прокрут|выбер|поставь|перейд|зайди|запусти|сделай|посмотр|"
    r"покажи|прочитай|опиши)"
)
_VIEW_QUERY_RE = re.compile(
    r"(?i)(что\s+(?:сейчас\s+)?(?:открыто|видно|на\s+экране|в\s+браузере|в\s+окне|в\s+программе|на\s+странице)|"
    r"какое\s+(?:окно|приложение)|какая\s+(?:страница|вкладка|программа)|что\s+там)"
)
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


def _deskdive_request(text: str) -> bool:
    if _LIST_TOOLS_RE.search(text):
        return False
    return bool(
        _DESKDIVE_APP_RE.search(text) and (_DESKDIVE_ACTION_RE.search(text) or _VIEW_QUERY_RE.search(text))
    )


def _view_only_request(text: str) -> bool:
    if not _deskdive_request(text):
        return False
    without_view = re.sub(r"(?i)(посмотр\w*|покажи\w*|прочитай\w*|опиши\w*|расскажи\w*)", "", text)
    return not _DESKDIVE_ACTION_RE.search(without_view)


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


def _looks_like_json_observation(text: str) -> bool:
    stripped = text.strip()
    if not stripped.startswith("{"):
        return False
    return any(key in stripped for key in ('"window"', '"nodes"', '"semantic"', '"active_window"'))


def _fallback_reply(result: str) -> str:
    text = str(result).strip()
    if not text:
        return "Готово."
    if _looks_like_json_observation(text):
        return "Посмотрел экран."
    return text


def _append_tool_images(messages: list[dict[str, Any]], result: str) -> None:
    images = getattr(result, "images", ())
    if not images:
        return
    parts: list[dict[str, Any]] = [
        {"type": "text", "text": "Скриншот экрана от DeskDive (последнее наблюдение):"}
    ]
    parts.extend({"type": "image_url", "image_url": {"url": url}} for url in images)
    messages.append({"role": "user", "content": parts})


@dataclass
class _AgentRun:
    text: str
    messages: list[dict[str, Any]]
    available: set[str]
    call_tool: ToolCaller
    schedule_reminder: ReminderScheduler
    deskdive: bool
    view_only: bool
    allowed: set[str]
    tools: list[dict[str, Any]]
    last_result: str = ""
    executed: set[tuple[str, str]] = field(default_factory=set)
    cached: dict[tuple[str, str], str] = field(default_factory=dict)


def _select_agent_tools(text: str, available: set[str]) -> tuple[bool, bool, set[str], list[dict[str, Any]]]:
    deskdive = "desktop_observe" in available and "desktop_act" in available and _deskdive_request(text)
    view_only = deskdive and _view_only_request(text)
    if not deskdive:
        return False, False, set(), build_tool_schemas(available)
    allowed = (
        {"desktop_observe"} if view_only else {"desktop_observe", "desktop_act", "open_app", "window_control"}
    )
    tools = [item for item in build_tool_schemas(available) if item["function"]["name"] in allowed]
    return True, view_only, allowed, tools


async def _prepare_deskdive(run: _AgentRun, focus_window: Callable[[str], str | None] | None) -> str:
    if focus_window is not None:
        try:
            focused = await asyncio.to_thread(focus_window, run.text)
            if focused:
                log.info("Focused window for DeskDive: %s", focused)
        except Exception as err:  # noqa: BLE001 - window focus is best-effort
            log.debug("DeskDive focus failed: %s", err)
    log.info("DeskDive pre-observe: %s", run.text[:160])
    observation = await _run_tool("desktop_observe", {}, run.available, run.call_tool, run.schedule_reminder)
    run.messages.append(
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_observe",
                    "type": "function",
                    "function": {"name": "desktop_observe", "arguments": "{}"},
                }
            ],
        }
    )
    run.messages.append({"role": "tool", "tool_call_id": "call_observe", "content": str(observation)})
    _append_tool_images(run.messages, observation)
    return observation


def _handle_no_calls(run: _AgentRun, message: dict[str, Any], attempt: int) -> str | None:
    reply = message_text(message).strip()
    if reply:
        if _looks_like_json_observation(reply) and attempt < 4:
            run.messages.append({"role": "assistant", "content": reply})
            run.messages.append(
                {
                    "role": "user",
                    "content": "Не выводи JSON и технические поля. Ответь пользователю кратко по-русски.",
                }
            )
            return None
        if (
            attempt == 0
            and run.tools
            and not run.view_only
            and not _view_only_request(run.text)
            and _requests_action(run.text)
        ):
            log.info("Local agent returned text for an action request; asking for a tool call")
            run.messages.append({"role": "assistant", "content": reply})
            hint = "Выполни это действие через подходящий инструмент, не отвечай просто текстом."
            if run.deskdive:
                hint = (
                    "Посмотри на результат desktop_observe выше и скриншот и выполни действие "
                    "через DeskDive (desktop_observe/desktop_act с id или point); не отвечай просто текстом."
                )
            run.messages.append({"role": "user", "content": hint})
            return None
        return reply
    if run.last_result and attempt < 4:
        run.messages.append(
            {
                "role": "user",
                "content": "Ответь пользователю кратко по-русски на основе результата инструмента; не выводи JSON.",
            }
        )
        return None
    if run.last_result:
        return _fallback_reply(run.last_result)
    raise ProviderError("Модель вернула пустой ответ")


async def _execute_calls(run: _AgentRun, calls: list[dict[str, Any]]) -> tuple[str, int]:
    repeated = 0
    last_result = run.last_result
    for call in calls:
        name, args = parse_tool_call(call)
        if (
            name == "screenshot"
            and "desktop_observe" in run.available
            and _OBSERVE_REQUEST_RE.search(run.text)
        ):
            log.info("Local agent remapped screenshot to desktop_observe for a screen-view request")
            name, args = "desktop_observe", {}
        if run.deskdive and name not in run.allowed:
            log.info("DeskDive request restricted tool %s -> desktop_observe", name)
            name, args = "desktop_observe", {}
        signature = (name, json.dumps(args, ensure_ascii=False, sort_keys=True))
        call_id = str(call.get("id") or name)
        if signature in run.executed:
            repeated += 1
            last_result = run.cached[signature]
            run.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": "Повторный вызов не выполнен: инструмент уже вызывался с теми же аргументами. "
                    "Ответь пользователю по уже полученному результату.",
                }
            )
            continue
        run.executed.add(signature)
        log.info("Local tool call: %s %s", name, args)
        last_result = await _run_tool(name, args, run.available, run.call_tool, run.schedule_reminder)
        run.cached[signature] = last_result
        run.messages.append({"role": "tool", "tool_call_id": call_id, "content": str(last_result)})
        _append_tool_images(run.messages, last_result)
    run.last_result = last_result
    return last_result, repeated


async def run_local_agent(
    provider: dict[str, Any],
    text: str,
    history: list[dict[str, str]],
    available: set[str],
    call_tool: ToolCaller,
    schedule_reminder: ReminderScheduler,
    focus_window: Callable[[str], str | None] | None = None,
) -> str:
    messages = build_messages(text, history)
    if messages and messages[0].get("role") == "system":
        messages[0]["content"] = LOCAL_AGENT_SYSTEM_PROMPT
    deskdive, view_only, allowed, tools = _select_agent_tools(text, available)
    run = _AgentRun(
        text, messages, available, call_tool, schedule_reminder, deskdive, view_only, allowed, tools
    )
    if deskdive:
        run.last_result = await _prepare_deskdive(run, focus_window)
    for attempt in range(5):
        message = await chat_completion_message(provider, run.messages, timeout=60.0, tools=run.tools)
        calls = extract_tool_calls(message)
        if not calls:
            handled = _handle_no_calls(run, message, attempt)
            if handled is not None:
                return handled
            continue
        run.messages.append(
            {
                "role": "assistant",
                "content": str(message.get("content") or ""),
                "tool_calls": calls,
            }
        )
        last_result, repeated = await _execute_calls(run, calls)
        if repeated == len(calls) and last_result:
            if attempt < 4:
                run.messages.append(
                    {
                        "role": "user",
                        "content": "Ты уже вызывал этот инструмент. Ответь пользователю по-русски по полученному результату, не выводи JSON.",
                    }
                )
                continue
            return _fallback_reply(last_result)
    return _fallback_reply(run.last_result) if run.last_result else "Не получилось выполнить действие."


__all__ = ["LOCAL_AGENT_SYSTEM_PROMPT", "run_local_agent"]
