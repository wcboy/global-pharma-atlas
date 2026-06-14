"""MimoAgentClient — OpenAI SSE → typed AgentEvent stream + budget plumbing.

Mirrors test_glm_client.py's MockTransport pattern. The MiMo gateway is
OpenAI-compatible, so each frame is one `data: {...json...}\\n\\n` block.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from bot050.agents.events import (
    MessageCompleteEvent,
    TextDeltaEvent,
)
from bot050.agents.mimo_client import MimoAgentClient


def _capturing_transport(captured: dict[str, Any], frames: list[str]) -> httpx.MockTransport:
    """MockTransport that records the request body and returns canned SSE."""

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        captured["headers"] = dict(request.headers)
        body_bytes = "".join(frames).encode("utf-8")
        return httpx.Response(
            200,
            content=body_bytes,
            headers={"content-type": "text/event-stream"},
        )

    return httpx.MockTransport(handler)


def _frame(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _make_client(
    transport: httpx.MockTransport,
    *,
    max_completion_tokens: int = 16384,
    max_thinking_chars: int = 20000,
) -> MimoAgentClient:
    return MimoAgentClient(
        base_url="https://gateway.example/v1",
        api_key="tp-test",
        model="mimo-v2.5-pro",
        timeout_seconds=10,
        max_completion_tokens=max_completion_tokens,
        max_thinking_chars=max_thinking_chars,
        _transport=transport,
    )


@pytest.mark.asyncio
async def test_request_body_uses_configured_max_completion_tokens() -> None:
    """The constructor's max_completion_tokens must drive the gateway's
    `max_completion_tokens` field — even when the per-call max_tokens
    arg is small. This is the fix for the file-analysis bug where the
    runner's default max_tokens=4096 was getting reasoning-eaten."""
    captured: dict[str, Any] = {}
    frames = [
        _frame(
            {
                "choices": [
                    {
                        "delta": {"content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1},
            }
        ),
        "data: [DONE]\n\n",
    ]
    client = _make_client(
        _capturing_transport(captured, frames),
        max_completion_tokens=16384,
    )

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
        max_tokens=4096,  # caller asks 4096 — client must lift to 16384
    ):
        events.append(ev)

    assert captured["body"]["max_completion_tokens"] == 16384
    assert any(isinstance(e, TextDeltaEvent) for e in events)


@pytest.mark.asyncio
async def test_caller_passed_max_tokens_wins_when_higher_than_default() -> None:
    """If a caller explicitly asks for MORE budget than the configured
    default, respect it — the floor is a minimum, not a ceiling."""
    captured: dict[str, Any] = {}
    frames = [
        _frame(
            {
                "choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}],
            }
        ),
        "data: [DONE]\n\n",
    ]
    client = _make_client(
        _capturing_transport(captured, frames),
        max_completion_tokens=16384,
    )

    async for _ in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
        max_tokens=32768,
    ):
        pass

    assert captured["body"]["max_completion_tokens"] == 32768


@pytest.mark.asyncio
async def test_reasoning_only_response_yields_empty_final_content_with_max_tokens_stop() -> None:
    """Reproduce the production failure: gateway streams only
    reasoning_content (CoT), never emits content/tool_calls, and ends
    with finish_reason=length. Final content must be empty and
    stop_reason must be 'max_tokens' so the runner can surface a
    budget-exhaustion-specific error."""
    frames = [
        _frame({"choices": [{"delta": {"reasoning_content": "Let me think about this..."}}]}),
        _frame({"choices": [{"delta": {"reasoning_content": " more thinking..."}}]}),
        _frame(
            {
                "choices": [{"delta": {}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 4096},
            }
        ),
        "data: [DONE]\n\n",
    ]
    client = _make_client(
        _capturing_transport({}, frames),
        max_thinking_chars=0,  # disable runaway guard for this scenario
    )

    events = []
    async for ev in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        tools=[],
        system="x",
    ):
        events.append(ev)

    final = events[-1]
    assert isinstance(final, MessageCompleteEvent)
    assert final.content == []
    assert final.stop_reason == "max_tokens"
