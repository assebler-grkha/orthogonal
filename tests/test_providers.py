from __future__ import annotations

import json
import urllib.request

import pytest

from orthogonal.providers import (
    build_messages,
    build_progress_messages,
    chat_completion,
    chat_url,
    clean_progress_phrase,
    find_provider,
)


def test_chat_url_and_find_provider() -> None:
    assert chat_url("http://127.0.0.1:9000/v1/") == "http://127.0.0.1:9000/v1/chat/completions"
    assert chat_url("http://x/v1/chat/completions") == "http://x/v1/chat/completions"
    providers = [{"id": "p1", "name": "Omni"}]
    assert find_provider(providers, "p1") == providers[0]
    assert find_provider(providers, "other") is None


def test_build_messages_keeps_system_history_and_question() -> None:
    messages = build_messages(
        "вопрос",
        [
            {"role": "user", "text": "раньше"},
            {"role": "assistant", "text": "ответ"},
            {"role": "tool", "text": "игнор"},
        ],
    )
    assert messages[0]["role"] == "system"
    assert [item["role"] for item in messages[1:]] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == "вопрос"


def test_progress_prompt_and_cleanup() -> None:
    messages = build_progress_messages("посмотри погоду")
    assert "посмотри погоду" in messages[-1]["content"]
    assert messages[0]["role"] == "system"
    assert clean_progress_phrase(" «Сейчас посмотрю погоду, подожди.» ") == "Сейчас посмотрю погоду, подожди."
    assert (
        clean_progress_phrase("Конечно! Сейчас открою задачу в OpenCode.")
        == "Сейчас открою задачу в OpenCode."
    )


@pytest.mark.asyncio
async def test_chat_completion_posts_openai_compatible_request(monkeypatch) -> None:
    seen: dict = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps({"choices": [{"message": {"content": "Готово"}}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["timeout"] = timeout
        seen["headers"] = dict(request.header_items())
        seen["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = {
        "id": "p1",
        "name": "Omni",
        "base_url": "http://127.0.0.1:9000/v1",
        "api_key": "secret",
        "model": "model-x",
    }
    reply = await chat_completion(provider, [{"role": "user", "content": "привет"}], timeout=5.0)
    assert reply == "Готово"
    assert seen["url"] == "http://127.0.0.1:9000/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer secret"
    assert seen["body"]["model"] == "model-x"
    assert seen["timeout"] == 5.0


@pytest.mark.asyncio
async def test_bonsai_non_tool_request_disables_thinking_and_caps_tokens(monkeypatch) -> None:
    seen: dict = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps({"choices": [{"message": {"content": "Готово"}}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        seen["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = {
        "id": "bonsai",
        "name": "Ternary Bonsai 2B",
        "base_url": "http://127.0.0.1:8099/v1",
        "api_key": "",
        "model": "ternary-bonsai-2-2b",
    }
    await chat_completion(provider, [{"role": "user", "content": "привет"}], timeout=5.0, max_tokens=48)
    body = seen["body"]
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["max_tokens"] == 48
    assert body["presence_penalty"] == 1.5
    await chat_completion(provider, [{"role": "user", "content": "привет"}], timeout=5.0)
    assert seen["body"]["max_tokens"] == 512
