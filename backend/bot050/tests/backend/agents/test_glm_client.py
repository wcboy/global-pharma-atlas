"""GLMAgentClient — Anthropic SSE → typed AgentEvent stream."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from bot050.agents.events import (
    MessageCompleteEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolUseEvent,
)
from bot050.agents.glm_client import GLMAgentClient
from bot050.llm.errors import (
    LLMProviderDownError,
    LLMThinkingRunawayError,
)


def _make_client(
    transport: httpx.MockTransport,
    *,
    disable_thinking: bool = True,
    max_thinking_chars: int = 20000,
) -> GLMAgentClient:
    return GLMAgentClient(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=10,
        disable_thinking=disable_thinking,
        max_thinking_chars=max_thinking_chars,
        _transport=transport,
    )


def _sse_response(*frames: str) -> httpx.Response:
    body = "".join(frames).encode("utf-8")
    return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})


@pytest.mark.asyncio
async def test_text_only_response_yields_text_then_complete() -> None:
    """Plain text response: 1 text_delta block, no tools."""
    frames = [
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"你好"}}\n\n',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
        'event: message_delta\ndata: {"type":"message_delta",'
        '"delta":{"stop_reason":"end_turn"}}\n\n',
        'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]
    client = _make_client(httpx.MockTransport(lambda req: _sse_response(*frames)))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
    ):
        events.append(ev)

    text_events = [e for e in events if isinstance(e, TextDeltaEvent)]
    assert text_events == [TextDeltaEvent(text="你好")]
    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.stop_reason == "end_turn"
    assert final.content == [{"type": "text", "text": "你好"}]


@pytest.mark.asyncio
async def test_tool_use_response_yields_tool_event() -> None:
    """Tool-use block: input_json_delta accumulates, ToolUseEvent fires
    on content_block_stop with the parsed dict."""
    tool_input = {"pattern": "保险"}
    payload = json.dumps(tool_input)
    frames = [
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"tool_use","id":"tu_x","name":"find_entities","input":{}}}\n\n',
        "event: content_block_delta\ndata: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": payload[:5]},
            }
        )
        + "\n\n",
        "event: content_block_delta\ndata: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": payload[5:]},
            }
        )
        + "\n\n",
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
        'event: message_delta\ndata: {"type":"message_delta",'
        '"delta":{"stop_reason":"tool_use"}}\n\n',
        'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]
    client = _make_client(httpx.MockTransport(lambda req: _sse_response(*frames)))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[{"name": "find_entities", "description": "x", "input_schema": {}}],
        system="x",
    ):
        events.append(ev)

    tool_events = [e for e in events if isinstance(e, ToolUseEvent)]
    assert len(tool_events) == 1
    assert tool_events[0].name == "find_entities"
    assert tool_events[0].input == tool_input
    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.stop_reason == "tool_use"
    # Tool block survives in final content (gets fed back next turn).
    assert any(b.get("type") == "tool_use" for b in final.content)


@pytest.mark.asyncio
async def test_thinking_block_yields_events_but_excluded_from_final_content() -> None:
    """Thinking should be visible to UI (yielded as ThinkingDeltaEvent)
    but MUST NOT appear in MessageCompleteEvent.content (would bloat
    multi-turn context)."""
    frames = [
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"thinking","thinking":""}}\n\n',
        "event: content_block_delta\ndata: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "thinking_delta", "thinking": "let me think"},
            }
        )
        + "\n\n",
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
        'event: content_block_start\ndata: {"type":"content_block_start","index":1,'
        '"content_block":{"type":"text","text":""}}\n\n',
        "event: content_block_delta\ndata: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "text_delta", "text": "ok"},
            }
        )
        + "\n\n",
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":1}\n\n',
        'event: message_delta\ndata: {"type":"message_delta",'
        '"delta":{"stop_reason":"end_turn"}}\n\n',
    ]
    client = _make_client(
        httpx.MockTransport(lambda req: _sse_response(*frames)),
        disable_thinking=False,
    )

    events = []
    async for ev in client.chat_with_tools(messages=[], tools=[], system="x"):
        events.append(ev)

    thinking_events = [e for e in events if isinstance(e, ThinkingDeltaEvent)]
    assert thinking_events == [ThinkingDeltaEvent(text="let me think")]
    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    # The text block is in final content; the thinking block is NOT.
    types = {b.get("type") for b in final.content}
    assert types == {"text"}


@pytest.mark.asyncio
async def test_thinking_runaway_aborts_with_typed_error() -> None:
    """Same defense as Plan C but for the agent path."""
    frames = [
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"thinking","thinking":""}}\n\n',
    ]
    chunk = "x" * 30
    for _ in range(5):
        frames.append(
            "event: content_block_delta\ndata: "
            + json.dumps(
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "thinking_delta", "thinking": chunk},
                }
            )
            + "\n\n"
        )
    client = _make_client(
        httpx.MockTransport(lambda req: _sse_response(*frames)),
        disable_thinking=False,
        max_thinking_chars=80,
    )

    with pytest.raises(LLMThinkingRunawayError) as exc_info:
        async for _ in client.chat_with_tools(messages=[], tools=[], system="x"):
            pass
    assert exc_info.value.thinking_chars >= 80
    assert exc_info.value.limit == 80


@pytest.mark.asyncio
async def test_thinking_disabled_appends_field_to_request_body() -> None:
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured.update(json.loads(req.content))
        return _sse_response(
            'event: message_delta\ndata: {"type":"message_delta",'
            '"delta":{"stop_reason":"end_turn"}}\n\n'
        )

    client = _make_client(httpx.MockTransport(handler), disable_thinking=True)
    async for _ in client.chat_with_tools(messages=[], tools=[], system="x"):
        pass
    assert captured.get("thinking") == {"type": "disabled"}


@pytest.mark.asyncio
async def test_no_tool_choice_when_tools_empty() -> None:
    """Agent loop must allow plain-text answers — never force tool_choice."""
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured.update(json.loads(req.content))
        return _sse_response(
            'event: message_delta\ndata: {"type":"message_delta",'
            '"delta":{"stop_reason":"end_turn"}}\n\n'
        )

    client = _make_client(httpx.MockTransport(handler))
    async for _ in client.chat_with_tools(
        messages=[],
        tools=[{"name": "x", "description": "y", "input_schema": {}}],
        system="x",
    ):
        pass
    # Tools is in body but tool_choice is not.
    assert "tools" in captured
    assert "tool_choice" not in captured


@pytest.mark.asyncio
async def test_5xx_raises_provider_down_error() -> None:
    client = _make_client(
        httpx.MockTransport(lambda req: httpx.Response(503, text="upstream down"))
    )
    with pytest.raises(LLMProviderDownError):
        async for _ in client.chat_with_tools(messages=[], tools=[], system="x"):
            pass


@pytest.mark.asyncio
async def test_message_delta_usage_attaches_to_complete_event() -> None:
    """Anthropic emits per-turn usage on message_delta; the parser must
    surface it on MessageCompleteEvent so the runner can credit the
    session's cumulative counters."""
    frames = [
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"ok"}}\n\n',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
        'event: message_delta\ndata: {"type":"message_delta",'
        '"delta":{"stop_reason":"end_turn"},'
        '"usage":{"input_tokens":1234,"output_tokens":56}}\n\n',
        'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]
    client = _make_client(httpx.MockTransport(lambda req: _sse_response(*frames)))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
    ):
        events.append(ev)

    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.usage == {"input_tokens": 1234, "output_tokens": 56}


@pytest.mark.asyncio
async def test_message_start_usage_seeds_input_tokens() -> None:
    """Some gateway builds emit input_tokens eagerly on message_start.
    The parser must pick that up even when message_delta carries no
    usage block of its own."""
    frames = [
        'event: message_start\ndata: {"type":"message_start",'
        '"message":{"id":"m1","role":"assistant","content":[],'
        '"usage":{"input_tokens":2048,"output_tokens":0}}}\n\n',
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"a"}}\n\n',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
        'event: message_delta\ndata: {"type":"message_delta",'
        '"delta":{"stop_reason":"end_turn"}}\n\n',
        'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]
    client = _make_client(httpx.MockTransport(lambda req: _sse_response(*frames)))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
    ):
        events.append(ev)

    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.usage is not None
    assert final.usage["input_tokens"] == 2048


@pytest.mark.asyncio
async def test_no_usage_block_yields_none() -> None:
    """When the gateway never emits usage (older builds, error paths),
    MessageCompleteEvent.usage stays None — runner skips the
    increment instead of crediting zero."""
    frames = [
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"a"}}\n\n',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
        'event: message_delta\ndata: {"type":"message_delta",'
        '"delta":{"stop_reason":"end_turn"}}\n\n',
        'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]
    client = _make_client(httpx.MockTransport(lambda req: _sse_response(*frames)))

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
    ):
        events.append(ev)

    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.usage is None
