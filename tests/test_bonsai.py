import asyncio
import json
import urllib.request
from pathlib import Path

import pytest

from orthogonal.bonsai import BonsaiServer
from orthogonal.errors import ToolDenied, ToolError
from orthogonal.local_agent import run_local_agent
from orthogonal.providers import (
    chat_completion_message,
    extract_tool_calls,
    parse_tool_call,
)
from orthogonal.tool_schemas import build_tool_schemas


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_build_tool_schemas_filters_registry_and_keeps_synthetic() -> None:
    schemas = build_tool_schemas({"open_url", "time_date"})
    names = [schema["function"]["name"] for schema in schemas]
    assert names == ["open_url", "time_date", "timer", "web_search"]
    assert all(schema["type"] == "function" for schema in schemas)


def test_decode_openai_and_xml_tool_calls() -> None:
    openai = {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "time_date", "arguments": '{"kind":"time"}'},
            }
        ],
    }
    calls = extract_tool_calls(openai)
    assert calls == openai["tool_calls"]
    assert parse_tool_call(calls[0]) == ("time_date", {"kind": "time"})

    xml = {
        "role": "assistant",
        "content": '<tool_call>{"name": "open_url", "arguments": {"url": "https://ya.ru"}}</tool_call>',
    }
    xml_calls = extract_tool_calls(xml)
    assert len(xml_calls) == 1
    assert parse_tool_call(xml_calls[0]) == ("open_url", {"url": "https://ya.ru"})
    assert parse_tool_call({"function": {"name": "open_url", "arguments": '{"url":"https://ya.ru"}'}}) == (
        "open_url",
        {"url": "https://ya.ru"},
    )
    assert parse_tool_call({"name": "broken", "arguments": "not-json"}) == ("broken", {})


def test_chat_completion_message_sends_bonsai_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "window_control",
                                        "arguments": '{"action":"minimize"}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = {
        "id": "bonsai",
        "name": "Ternary Bonsai 2B",
        "base_url": "http://127.0.0.1:8099/v1",
        "model": "x",
    }
    tools = build_tool_schemas({"window_control"})
    message = asyncio.run(
        chat_completion_message(
            provider, [{"role": "user", "content": "сверни окно"}], tools=tools, timeout=5
        )
    )
    assert message["tool_calls"][0]["function"]["name"] == "window_control"
    assert captured["url"] == "http://127.0.0.1:8099/v1/chat/completions"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["tools"] == tools
    assert body["tool_choice"] == "auto"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["presence_penalty"] == 1.5


def test_local_agent_executes_tool_and_returns_final_text(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "window_control", "arguments": '{"action":"minimize"}'},
                }
            ],
        },
        {"role": "assistant", "content": "Окно свернуто."},
    ]
    seen_messages: list[list[dict[str, object]]] = []

    async def fake_chat(
        _provider: dict[str, object], messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        seen_messages.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        return responses.pop(0)

    async def call_tool(name: str, args: dict[str, object]) -> str:
        assert (name, args) == ("window_control", {"action": "minimize"})
        return "Окно свернуто"

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "Сверни окно",
            [],
            {"window_control"},
            call_tool,
            lambda _seconds, _message: None,
        )
    )
    assert reply == "Окно свернуто."
    assert seen_messages[1][-1] == {"role": "tool", "tool_call_id": "call_1", "content": "Окно свернуто"}


def test_local_agent_timer_and_search_without_external_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    scheduled: list[tuple[int, str]] = []
    responses = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "timer", "arguments": '{"seconds":300,"message":"проверить чай"}'},
                },
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {"name": "web_search", "arguments": '{"query":"рецепт борща"}'},
                },
            ],
        },
        {"role": "assistant", "content": "Открыл поиск и поставил таймер."},
    ]

    async def fake_chat(
        _provider: dict[str, object], _messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        return responses.pop(0)

    async def call_tool(name: str, args: dict[str, object]) -> str:
        assert name == "open_url"
        assert str(args["url"]).startswith("https://ya.ru/search/?text=")
        return "Открыл поиск"

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "Поставь таймер и найди рецепт",
            [],
            set(),
            call_tool,
            lambda seconds, message: scheduled.append((seconds, message)),
        )
    )
    assert scheduled == [(300, "проверить чай")]
    assert "Открыл поиск" in reply


def test_local_agent_handles_denied_and_unavailable_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    async def denied_chat(
        _provider: dict[str, object], _messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "type_text", "arguments": '{"text":"hi"}'},
                }
            ],
        }

    async def deny_tool(_name: str, _args: dict[str, object]) -> str:
        raise ToolDenied("нет")

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", denied_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "напечатай",
            [],
            {"type_text"},
            deny_tool,
            lambda _seconds, _message: None,
        )
    )
    assert reply == "Пользователь отменил действие."

    async def error_chat(
        _provider: dict[str, object], _messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "open_app", "arguments": '{"name":"x"}'},
                }
            ],
        }

    async def fail_tool(_name: str, _args: dict[str, object]) -> str:
        raise ToolError("нет приложения")

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", error_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "открой",
            [],
            set(),
            fail_tool,
            lambda _seconds, _message: None,
        )
    )
    assert "недоступен" in reply


def test_local_agent_retries_plain_text_for_explicit_deskdive_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = [
        {"role": "assistant", "content": "Я могу посмотреть на экран."},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "desktop_observe", "arguments": "{}"},
                }
            ],
        },
        {"role": "assistant", "content": "На экране открыт редактор."},
    ]
    seen_messages: list[list[dict[str, object]]] = []
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_chat(
        _provider: dict[str, object], messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        seen_messages.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        return responses.pop(0)

    async def call_tool(name: str, args: dict[str, object]) -> str:
        calls.append((name, args))
        return "На экране открыт редактор."

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "ДескДрайв, посмотри на экран",
            [],
            {"desktop_observe", "desktop_act"},
            call_tool,
            lambda _seconds, _message: None,
        )
    )
    assert calls == [("desktop_observe", {})]
    assert reply == "На экране открыт редактор."
    assert any("Выполни это действие" in str(m.get("content")) for m in seen_messages[1])


def test_local_agent_retries_program_ui_request_via_deskdive(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = [
        {"role": "assistant", "content": "Открой вкладку вручную."},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "desktop_observe", "arguments": "{}"},
                }
            ],
        },
        {"role": "assistant", "content": "Переключил вкладку."},
    ]
    seen_messages: list[list[dict[str, object]]] = []
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_chat(
        _provider: dict[str, object], messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        seen_messages.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        return responses.pop(0)

    async def call_tool(name: str, args: dict[str, object]) -> str:
        calls.append((name, args))
        return "Окно браузера"

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "Переключи вкладку в браузере",
            [],
            {"desktop_observe", "desktop_act"},
            call_tool,
            lambda _seconds, _message: None,
        )
    )
    assert calls == [("desktop_observe", {})]
    assert reply == "Переключил вкладку."
    retry = str(seen_messages[1][-1].get("content"))
    assert "DeskDive" in retry and "desktop_observe" in retry


def test_local_agent_prompt_prefers_deskdive_for_programs() -> None:
    from orthogonal.local_agent import LOCAL_AGENT_SYSTEM_PROMPT

    assert "конкретной программой" in LOCAL_AGENT_SYSTEM_PROMPT
    assert "всегда задача DeskDive" in LOCAL_AGENT_SYSTEM_PROMPT


def test_local_agent_does_not_retry_tool_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = [{"role": "assistant", "content": "Доступны desktop_observe и desktop_act."}]
    calls = 0

    async def fake_chat(
        _provider: dict[str, object], _messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return responses.pop(0)

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "Какие инструменты DeskDive доступны?",
            [],
            {"desktop_observe", "desktop_act"},
            lambda _name, _args: asyncio.sleep(0, result=""),
            lambda _seconds, _message: None,
        )
    )
    assert calls == 1
    assert "desktop_observe" in reply


def test_local_agent_skips_repeated_identical_tool_call(monkeypatch: pytest.MonkeyPatch) -> None:
    call = {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "desktop_observe", "arguments": "{}"},
            }
        ],
    }
    responses = [call, call]
    calls = 0

    async def fake_chat(
        _provider: dict[str, object], _messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        return responses.pop(0)

    async def call_tool(_name: str, _args: dict[str, object]) -> str:
        nonlocal calls
        calls += 1
        return "На экране открыт редактор."

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "ДескДрайв, посмотри на экран",
            [],
            {"desktop_observe"},
            call_tool,
            lambda _seconds, _message: None,
        )
    )
    assert calls == 1
    assert reply == "На экране открыт редактор."


def test_local_agent_passes_deskdive_screenshot_to_model(monkeypatch: pytest.MonkeyPatch) -> None:
    from orthogonal.tools.registry import ToolResult

    image = "data:image/jpeg;base64,AAAA"
    responses = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "desktop_observe", "arguments": "{}"},
                }
            ],
        },
        {"role": "assistant", "content": "Вижу открытый GitHub в Chrome."},
    ]
    seen_messages: list[list[dict[str, object]]] = []

    async def fake_chat(
        _provider: dict[str, object], messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        seen_messages.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        return responses.pop(0)

    async def call_tool(name: str, args: dict[str, object]) -> str:
        assert (name, args) == ("desktop_observe", {})
        return ToolResult("Окно chrome.exe", (image,))

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "Что открыто в браузере?",
            [],
            {"desktop_observe"},
            call_tool,
            lambda _seconds, _message: None,
        )
    )
    assert reply == "Вижу открытый GitHub в Chrome."
    parts = seen_messages[1][-1]["content"]
    assert isinstance(parts, list)
    assert parts[1]["image_url"]["url"] == image


def test_local_agent_remaps_screenshot_when_user_asks_to_view_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orthogonal.tools.registry import ToolResult

    responses = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "screenshot", "arguments": "{}"},
                }
            ],
        },
        {"role": "assistant", "content": "Вижу GitHub."},
    ]
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_chat(
        _provider: dict[str, object], _messages: list[dict[str, object]], **_kwargs: object
    ) -> dict[str, object]:
        return responses.pop(0)

    async def call_tool(name: str, args: dict[str, object]) -> str:
        calls.append((name, args))
        return ToolResult("Окно chrome.exe", ("data:image/jpeg;base64,AAAA",))

    monkeypatch.setattr("orthogonal.local_agent.chat_completion_message", fake_chat)
    reply = asyncio.run(
        run_local_agent(
            {"id": "bonsai", "base_url": "http://127.0.0.1:8099/v1", "model": "x"},
            "Посмотри на экран и скажи, что открыто в браузере",
            [],
            {"screenshot", "desktop_observe"},
            call_tool,
            lambda _seconds, _message: None,
        )
    )
    assert calls == [("desktop_observe", {})]
    assert reply == "Вижу GitHub."


def test_bonsai_server_reuses_running_service_and_stops_own_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    server = BonsaiServer(model_dir=tmp_path, runtime_dir=tmp_path)
    assert server.provider()["id"] == "bonsai"
    assert server.base_url == "http://127.0.0.1:8099/v1"
    monkeypatch.setattr(server, "_health_ok", lambda: True)
    server.ensure_running()
    assert server._process is None
    assert server._log_file is None


def test_bonsai_server_requires_model_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    server = BonsaiServer(model_dir=tmp_path, runtime_dir=tmp_path)
    monkeypatch.setattr(server, "_health_ok", lambda: False)
    with pytest.raises(RuntimeError, match="Модель Bonsai не найдена"):
        server.ensure_running()
