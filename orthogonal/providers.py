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


def _extract_reply(data: Any) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as err:
        raise ProviderError("Провайдер вернул неожиданный ответ") from err
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return str(content or "").strip()


def _chat_sync(provider: dict[str, Any], messages: list[dict[str, str]], timeout: float) -> str:
    base_url = str(provider.get("base_url") or "").strip()
    model = str(provider.get("model") or "").strip()
    if not base_url or not model:
        raise ProviderError("У провайдера не указаны base_url или модель")
    payload = {"model": model, "messages": messages, "stream": False}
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
    reply = _extract_reply(data)
    if not reply:
        raise ProviderError("Провайдер вернул пустой ответ")
    return reply


async def chat_completion(
    provider: dict[str, Any],
    messages: list[dict[str, str]],
    timeout: float = 60.0,
) -> str:
    return await asyncio.to_thread(_chat_sync, provider, messages, timeout)


__all__ = [
    "SYSTEM_PROMPT",
    "build_messages",
    "build_progress_messages",
    "chat_completion",
    "chat_url",
    "clean_progress_phrase",
    "find_provider",
    "progress_prompt",
]
