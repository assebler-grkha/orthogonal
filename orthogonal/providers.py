"""OpenAI-compatible external providers for fast answers."""

from __future__ import annotations

import asyncio
import json
import re
import urllib.error
import urllib.request
from typing import Any

from orthogonal.errors import ProviderError

SYSTEM_PROMPT = (
    "Ты — Орто, голосовой ассистент в OpenCode. Отвечай кратко и по делу на русском языке, "
    "1–3 предложениями, без списков и разметки."
)


def find_provider(providers: list[dict[str, Any]], provider_id: str) -> dict[str, Any] | None:
    for provider in providers:
        if provider.get("id") == provider_id:
            return provider
    return None


def build_messages(text: str, history: list[dict[str, str]]) -> list[dict[str, str]]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in history:
        role = item.get("role")
        content = str(item.get("text") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": text})
    return messages


def progress_prompt(text: str) -> str:
    return (
        f"Служебная задача: пользователь просит: «{text}». "
        "Ты ещё не выполняешь просьбу, а одной короткой фразой (до 8 слов) по-русски сообщаешь, "
        "что начинаешь её выполнять. Например: «Сейчас посмотрю прогноз погоды, подожди» "
        "или «Сейчас открою задачу в OpenCode». Ответь только этой фразой, без кавычек и пояснений."
    )


def build_progress_messages(text: str) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": "Ты — голосовой ассистент «Орто». Ответь только короткой промежуточной фразой на русском.",
        },
        {"role": "user", "content": progress_prompt(text)},
    ]


def clean_progress_phrase(raw: str) -> str:
    text = " ".join(str(raw or "").split()).strip(" \"'«»`*")
    if not text:
        return ""
    parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
    if parts and len(parts[0].split()) <= 2 and len(parts) > 1:
        text = parts[1]
    elif parts:
        text = parts[0]
    text = text.strip(" \"'«»`*")
    if len(text) > 120:
        text = text[:120].rsplit(" ", 1)[0].rstrip(",;:-")
    return text


def chat_url(base_url: str) -> str:
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        return url
    return f"{url}/chat/completions"


def _extract_message(data: Any) -> dict[str, Any]:
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as err:
        raise ProviderError("Провайдер вернул неожиданный ответ") from err
    if not isinstance(message, dict):
        raise ProviderError("Провайдер вернул неожиданный ответ")
    return message


def message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return str(content or "").strip()


def _extract_reply(data: Any) -> str:
    return message_text(_extract_message(data))


def extract_tool_calls(message: dict[str, Any]) -> list[dict[str, Any]]:
    raw = message.get("tool_calls")
    if isinstance(raw, list):
        calls = [item for item in raw if isinstance(item, dict)]
        if calls:
            return calls
    content = message.get("content")
    if not isinstance(content, str):
        return []
    calls = []
    for match in re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", content, re.DOTALL):
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        function = payload.get("function") if isinstance(payload.get("function"), dict) else payload
        name = str(function.get("name") or payload.get("name") or "").strip()
        if not name:
            continue
        arguments = function.get("arguments", function.get("parameters", {}))
        encoded = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)
        calls.append(
            {
                "id": f"call_{len(calls)}",
                "type": "function",
                "function": {"name": name, "arguments": encoded},
            }
        )
    return calls


def parse_tool_call(call: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    function = call.get("function") if isinstance(call.get("function"), dict) else call
    name = str(function.get("name") or call.get("name") or "").strip()
    raw_arguments = function.get("arguments", function.get("parameters", {}))
    if isinstance(raw_arguments, str):
        text = raw_arguments.strip()
        if not text:
            return name, {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return name, {}
        raw_arguments = parsed
    if isinstance(raw_arguments, dict):
        return name, raw_arguments
    return name, {}


def _is_bonsai(provider: dict[str, Any]) -> bool:
    joined = " ".join(str(provider.get(key) or "") for key in ("id", "name", "model", "base_url")).lower()
    return "bonsai" in joined


def _chat_request(
    provider: dict[str, Any],
    messages: list[dict[str, Any]],
    timeout: float,
    tools: list[dict[str, Any]] | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any]:
    base_url = str(provider.get("base_url") or "").strip()
    model = str(provider.get("model") or "").strip()
    if not base_url or not model:
        raise ProviderError("У провайдера не указаны base_url или модель")
    payload: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if _is_bonsai(provider):
        payload.update(
            {
                "temperature": 0.7,
                "top_p": 0.8,
                "top_k": 20,
                "min_p": 0.0,
                "presence_penalty": 1.5,
                "repeat_penalty": 1.0,
                "chat_template_kwargs": {"enable_thinking": False},
                "max_tokens": 512,
            }
        )
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    headers = {"Content-Type": "application/json"}
    api_key = str(provider.get("api_key") or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        chat_url(base_url),
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = ""
        try:
            detail = err.read().decode("utf-8", errors="replace")[:300]
        except OSError:
            detail = str(err)
        raise ProviderError(f"Провайдер вернул HTTP {err.code}: {detail}") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise ProviderError(f"Провайдер недоступен: {err}") from err
    except ValueError as err:
        raise ProviderError("Провайдер вернул не JSON") from err
    return _extract_message(data)


def _chat_sync(
    provider: dict[str, Any],
    messages: list[dict[str, Any]],
    timeout: float,
    max_tokens: int | None = None,
) -> str:
    message = _chat_request(provider, messages, timeout, max_tokens=max_tokens)
    reply = message_text(message)
    if not reply:
        raise ProviderError("Провайдер вернул пустой ответ")
    return reply


async def chat_completion(
    provider: dict[str, Any],
    messages: list[dict[str, Any]],
    timeout: float = 60.0,
    max_tokens: int | None = None,
) -> str:
    return await asyncio.to_thread(_chat_sync, provider, messages, timeout, max_tokens)


async def chat_completion_message(
    provider: dict[str, Any],
    messages: list[dict[str, Any]],
    timeout: float = 60.0,
    tools: list[dict[str, Any]] | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(_chat_request, provider, messages, timeout, tools, max_tokens)


__all__ = [
    "SYSTEM_PROMPT",
    "build_messages",
    "build_progress_messages",
    "chat_completion",
    "chat_completion_message",
    "chat_url",
    "clean_progress_phrase",
    "extract_tool_calls",
    "find_provider",
    "message_text",
    "parse_tool_call",
    "progress_prompt",
]
