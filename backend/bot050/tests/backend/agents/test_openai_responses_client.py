"""OpenAI Responses AgentClient — non-streaming Responses API bridge."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from bot050.agents.events import MessageCompleteEvent, TextDeltaEvent, ToolUseEvent
from bot050.agents.openai_responses_client import OpenAIResponsesAgentClient


def _capturing_transport(captured: dict[str, Any], payload: dict[str, Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler)


def _make_client(transport: httpx.MockTransport) -> OpenAIResponsesAgentClient:
    return OpenAIResponsesAgentClient(
        base_url="https://gateway.example/v1",
        api_key="sk-test",
        model="gpt-5.5",
        reasoning_effort="xhigh",
        store=False,
        timeout_seconds=10,
        _transport=transport,
    )


@pytest.mark.asyncio
async def test_text_response_yields_text_and_complete() -> None:
    captured: dict[str, Any] = {}
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "OK"}],
            }
        ],
        "usage": {"input_tokens": 10, "output_tokens": 1},
    }
    client = _make_client(_capturing_transport(captured, payload))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="sys",
        max_tokens=64,
    ):
        events.append(ev)

    assert captured["body"]["model"] == "gpt-5.5"
    assert captured["body"]["instructions"] == "sys"
    assert captured["body"]["reasoning"] == {"effort": "xhigh"}
    assert captured["body"]["store"] is False
    assert captured["body"]["max_output_tokens"] == 64
    assert captured["headers"]["authorization"] == "Bearer sk-test"
    assert [e for e in events if isinstance(e, TextDeltaEvent)] == [TextDeltaEvent(text="OK")]
    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.stop_reason == "end_turn"
    assert final.content == [{"type": "text", "text": "OK"}]
    assert final.usage == {"input_tokens": 10, "output_tokens": 1}


@pytest.mark.asyncio
async def test_image_blocks_convert_to_responses_input_image() -> None:
    captured: dict[str, Any] = {}
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "seen"}],
            }
        ],
    }
    client = _make_client(_capturing_transport(captured, payload))

    async for _ in client.chat_with_tools(
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请看这张图"},
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": "iVBORw0KGgo=",
                        },
                    },
                ],
            }
        ],
        tools=[],
        system="sys",
    ):
        pass

    assert captured["body"]["input"] == [
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": "请看这张图"},
                {
                    "type": "input_image",
                    "image_url": "data:image/png;base64,iVBORw0KGgo=",
                },
            ],
        }
    ]


@pytest.mark.asyncio
async def test_function_call_response_yields_tool_use() -> None:
    captured: dict[str, Any] = {}
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "find_entities",
                "arguments": "{\"pattern\":\"医保\"}",
            }
        ],
        "usage": {"input_tokens": 20, "output_tokens": 5},
    }
    client = _make_client(_capturing_transport(captured, payload))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "找医保"}]}],
        tools=[{"name": "find_entities", "description": "Find", "input_schema": {}}],
        system="sys",
    ):
        events.append(ev)

    assert captured["body"]["tools"] == [
        {"type": "function", "name": "find_entities", "description": "Find", "parameters": {}}
    ]
    tool_events = [e for e in events if isinstance(e, ToolUseEvent)]
    assert len(tool_events) == 1
    assert tool_events[0].id == "call_1"
    assert tool_events[0].name == "find_entities"
    assert tool_events[0].input == {"pattern": "医保"}
    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.stop_reason == "tool_use"
    assert final.content == [
        {
            "type": "tool_use",
            "id": "call_1",
            "name": "find_entities",
            "input": {"pattern": "医保"},
        }
    ]


@pytest.mark.asyncio
async def test_tool_result_history_converts_to_responses_input() -> None:
    captured: dict[str, Any] = {}
    payload = {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Done."}],
            }
        ],
    }
    client = _make_client(_capturing_transport(captured, payload))

    async for _ in client.chat_with_tools(
        messages=[
            {"role": "user", "content": [{"type": "text", "text": "call tool"}]},
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "call_1",
                        "name": "find_entities",
                        "input": {"pattern": "医保"},
                    }
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "call_1",
                        "content": "{\"items\":[]}",
                    }
                ],
            },
        ],
        tools=[],
        system="sys",
    ):
        pass

    assert captured["body"]["input"] == [
        {"role": "user", "content": [{"type": "input_text", "text": "call tool"}]},
        {
            "type": "function_call",
            "call_id": "call_1",
            "name": "find_entities",
            "arguments": "{\"pattern\": \"医保\"}",
        },
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": "{\"items\":[]}",
        },
    ]
