"""MimoAgentClient — AgentClient impl over Xiaomi MiMo's OpenAI-compatible
chat-completions API.

Targets `<base>/chat/completions` where `<base>` is one of the Token
Plan (订阅制) gateways:
  - https://token-plan-cn.xiaomimimo.com/v1     (mainland China)
  - https://token-plan-sgp.xiaomimimo.com/v1    (Singapore — default)
  - https://token-plan-ams.xiaomimimo.com/v1    (Amsterdam / EU)

All three accept a `tp-` key. The 按量付费 endpoint
`api.xiaomimimo.com` (sk- key) is intentionally NOT supported here —
Token Plan is the sanctioned billing path for this project.

Why OpenAI protocol (and not Anthropic-compat):
  - Token Plan's `/v1` accepts the OpenAI request shape with a `tp-`
    key, so switching regions is a one-line base_url change.
  - OpenAI protocol skips MiMo's Anthropic-only quirks (reversed
    content[] order, empty `signature` field, hidden 190-token system
    template — see xiaomi-token-plan skill gotchas #3-#5).

Internal contract: AgentClient.chat_with_tools speaks Anthropic content
blocks both inbound (messages[]) and outbound (final_content). This
class translates at both edges:
  - Anthropic message+tool shape → OpenAI request shape (`_to_openai_*`)
  - OpenAI streaming chunks → Anthropic-shape AgentEvents (the loop)

`reasoning_content` (MiMo's chain-of-thought field) maps to
ThinkingDeltaEvent so the chat panel's existing thinking-trail UI works
unchanged.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

import httpx

from bot050.agents.client import AgentClient
from bot050.agents.events import (
    AgentEvent,
    MessageCompleteEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolUseEvent,
)
from bot050.llm.errors import (
    LLMProviderDownError,
    LLMThinkingRunawayError,
    LLMTimeoutError,
)
from bot050.llm.retry import async_iter_with_transient_retry

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)

# Per the xiaomi-token-plan skill (gotcha #1): a reasoning model whose
# `max_completion_tokens` is small gets fully consumed by CoT and emits
# zero content/tool_calls. 1024 is the gateway-documented floor — but
# real prompts (file analysis, multi-step reasoning) routinely need
# 16k+. The constructor's `max_completion_tokens` arg sets the practical
# floor; this constant is only the absolute hard minimum the gateway
# accepts.
MIMO_GATEWAY_MIN_COMPLETION_TOKENS = 1024


def _to_openai_messages(
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Convert Anthropic content-block messages into OpenAI flat messages.

    Mapping rules:
      - assistant message with text + tool_use blocks → one assistant
        message with `content` (text) + `tool_calls` array.
      - user message with tool_result blocks → one OpenAI `tool` message
        per tool_result (OpenAI doesn't bundle multiple tool results in
        one message; each carries its own `tool_call_id`).
      - plain text content → flat string in `content`.

    The runner persists in Anthropic shape, so we translate fresh each
    call rather than caching a parallel OpenAI history.
    """
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        # Plain string content (e.g. compaction summary) — pass through.
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue

        if not isinstance(content, list):
            # Defensive: unknown shape — coerce to empty.
            out.append({"role": role, "content": ""})
            continue

        if role == "user":
            # User messages can be a mix of text blocks and tool_result
            # blocks. tool_results MUST become standalone `tool` messages
            # in OpenAI; text accumulates into a regular user message.
            text_parts: list[str] = []
            for block in content:
                btype = block.get("type")
                if btype == "text":
                    text_parts.append(block.get("text", ""))
                elif btype == "tool_result":
                    # Flush pending text first so ordering is preserved.
                    if text_parts:
                        out.append(
                            {
                                "role": "user",
                                "content": "\n".join(text_parts),
                            }
                        )
                        text_parts = []
                    raw = block.get("content", "")
                    if not isinstance(raw, str):
                        raw = json.dumps(raw, ensure_ascii=False)
                    out.append(
                        {
                            "role": "tool",
                            "tool_call_id": block.get("tool_use_id", ""),
                            "content": raw,
                        }
                    )
            if text_parts:
                out.append({"role": "user", "content": "\n".join(text_parts)})
            continue

        if role == "assistant":
            text_parts = []
            tool_calls: list[dict[str, Any]] = []
            for block in content:
                btype = block.get("type")
                if btype == "text":
                    text_parts.append(block.get("text", ""))
                elif btype == "tool_use":
                    tool_calls.append(
                        {
                            "id": block.get("id", ""),
                            "type": "function",
                            "function": {
                                "name": block.get("name", ""),
                                "arguments": json.dumps(
                                    block.get("input", {}),
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    )
            text = "\n".join(p for p in text_parts if p)
            # MiMo's OpenAI gateway rejects assistant rows that have
            # neither content nor tool_calls with HTTP 400. Such rows
            # come from interrupted turns or thinking-only responses
            # (CoT consumed the entire token budget). Skip them on
            # replay — they carry no information the model can use.
            if not text and not tool_calls:
                continue
            entry: dict[str, Any] = {"role": "assistant", "content": text or None}
            if tool_calls:
                entry["tool_calls"] = tool_calls
            out.append(entry)
            continue

        # Fallback for unknown roles — pass through.
        out.append({"role": role, "content": str(content)})
    return out


def _to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic tool spec → OpenAI function spec.

    Anthropic: {name, description, input_schema}
    OpenAI:    {type: "function", function: {name, description, parameters}}
    """
    out: list[dict[str, Any]] = []
    for t in tools:
        out.append(
            {
                "type": "function",
                "function": {
                    "name": t.get("name", ""),
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema", {}),
                },
            }
        )
    return out


def _map_finish_reason(reason: str | None) -> str:
    """OpenAI's finish_reason → Anthropic's stop_reason vocabulary so the
    runner's `if stop_reason == "tool_use"` checks (well, actually it
    inspects content for tool_use blocks, so this is informational only)
    stay consistent with the GLM path."""
    if reason == "tool_calls":
        return "tool_use"
    if reason == "stop":
        return "end_turn"
    if reason == "length":
        return "max_tokens"
    return reason or "unknown"


class MimoAgentClient(AgentClient):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str = "mimo-v2.5-pro",
        timeout_seconds: int = 300,
        max_thinking_chars: int = 20000,
        max_completion_tokens: int = 16384,
        _transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._max_thinking_chars = max_thinking_chars
        # Practical floor for `max_completion_tokens`. The runner passes
        # max_tokens=4096 by default, which on a reasoning model leaves
        # zero budget after CoT — see module-level constant comment.
        self._max_completion_tokens = max(max_completion_tokens, MIMO_GATEWAY_MIN_COMPLETION_TOKENS)
        self._transport = _transport

    async def chat_with_tools(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system: str,
        max_tokens: int = 4096,
    ) -> AsyncIterator[AgentEvent]:
        openai_messages: list[dict[str, Any]] = []
        if system:
            openai_messages.append({"role": "system", "content": system})
        openai_messages.extend(_to_openai_messages(messages))

        body: dict[str, Any] = {
            "model": self._model,
            "messages": openai_messages,
            # MiMo is OpenAI-compatible but uses the o1-family parameter
            # name (max_completion_tokens) rather than max_tokens. Per
            # the skill: max_tokens IS also accepted for backward compat,
            # but max_completion_tokens is the documented choice.
            #
            # Take max of the constructor's floor and the per-call value
            # so callers asking for MORE budget get it, while callers
            # using the AgentClient default (4096) get lifted to the
            # configured floor — preventing CoT-eats-budget silent fail.
            "max_completion_tokens": max(max_tokens, self._max_completion_tokens),
            "stream": True,
        }
        if tools:
            body["tools"] = _to_openai_tools(tools)
            # tool_choice omitted — let the model pick (matches GLM path).

        headers = {
            # `api-key` is the gateway-recommended portable header that
            # works on BOTH the Token Plan and the platform-direct
            # endpoint. Authorization: Bearer also works but adds no
            # value here.
            "api-key": self._api_key,
            "content-type": "application/json",
            "accept": "text/event-stream",
            "accept-encoding": "identity",
            "cache-control": "no-cache",
        }

        async for event in async_iter_with_transient_retry(
            lambda b=body, h=headers: self._stream_chat_completion_events(body=b, headers=h),
            label="mimo_agent_stream",
        ):
            yield event

    async def _stream_chat_completion_events(
        self,
        *,
        body: dict[str, Any],
        headers: dict[str, str],
    ) -> AsyncIterator[AgentEvent]:
        """Consume the MiMo /chat/completions SSE stream and yield AgentEvents."""
        # Per-tool_call accumulators keyed by index (OpenAI streams a
        # tool_calls array where each call accumulates fragments across
        # many delta events; we key by index per the spec).
        pending_tool_calls: dict[int, dict[str, Any]] = {}
        accumulated_thinking_total = 0
        final_text_parts: list[str] = []
        final_content: list[dict[str, Any]] = []
        stop_reason = "unknown"
        usage_input_tokens = 0
        usage_output_tokens = 0

        try:
            async with (
                httpx.AsyncClient(
                    base_url=self._base_url,
                    timeout=self._timeout,
                    transport=self._transport,
                    headers={"user-agent": "BOT050/0.0.1"},
                ) as client,
                client.stream(
                    "POST",
                    "/chat/completions",
                    json=body,
                    headers=headers,
                ) as resp,
            ):
                if resp.status_code >= 400:
                    body_bytes = await resp.aread()
                    text = body_bytes.decode("utf-8", errors="replace")[:500]
                    raise LLMProviderDownError(f"mimo gateway returned {resp.status_code}: {text}")

                buffer = ""
                async for chunk in resp.aiter_text():
                    buffer += chunk
                    # OpenAI SSE is one event per `\n\n`-separated
                    # block; each block has one `data: ...` line.
                    while True:
                        sep = buffer.find("\n\n")
                        if sep == -1:
                            break
                        block = buffer[:sep]
                        buffer = buffer[sep + 2 :]
                        data_str = ""
                        for line in block.split("\n"):
                            if line.startswith("data:"):
                                data_str += line[5:].lstrip()
                        if not data_str:
                            continue
                        if data_str == "[DONE]":
                            continue
                        try:
                            data = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        choices = data.get("choices") or []
                        if choices:
                            choice = choices[0]
                            delta = choice.get("delta") or {}

                            # 1. Content delta → text
                            content_piece = delta.get("content")
                            if content_piece:
                                final_text_parts.append(content_piece)
                                yield TextDeltaEvent(text=content_piece)

                            # 2. reasoning_content delta → thinking
                            #    (MiMo-specific extension)
                            reasoning_piece = delta.get("reasoning_content")
                            if reasoning_piece:
                                accumulated_thinking_total += len(reasoning_piece)
                                if (
                                    self._max_thinking_chars > 0
                                    and accumulated_thinking_total >= self._max_thinking_chars
                                ):
                                    raise LLMThinkingRunawayError(
                                        "MiMo 思考已达 "
                                        + str(accumulated_thinking_total)
                                        + " 字仍未给出工具调用或文本回复"
                                        "（上限 "
                                        + str(self._max_thinking_chars)
                                        + " 字）。请缩窄你的问题。",
                                        thinking_chars=accumulated_thinking_total,
                                        limit=self._max_thinking_chars,
                                    )
                                yield ThinkingDeltaEvent(text=reasoning_piece)

                            # 3. tool_calls delta — accumulate per index
                            tool_calls_delta = delta.get("tool_calls") or []
                            for tc in tool_calls_delta:
                                idx = int(tc.get("index", 0))
                                slot = pending_tool_calls.setdefault(
                                    idx,
                                    {
                                        "id": "",
                                        "name": "",
                                        "arguments": "",
                                    },
                                )
                                if tc.get("id"):
                                    slot["id"] = tc["id"]
                                fn = tc.get("function") or {}
                                if fn.get("name"):
                                    slot["name"] = fn["name"]
                                if fn.get("arguments"):
                                    slot["arguments"] += fn["arguments"]

                            # 4. finish_reason → stop_reason
                            fr = choice.get("finish_reason")
                            if fr:
                                stop_reason = _map_finish_reason(fr)

                        # Usage is sometimes streamed on the final
                        # chunk (with stream_options) or omitted.
                        usage = data.get("usage") or {}
                        if isinstance(usage, dict):
                            if usage.get("prompt_tokens") is not None:
                                usage_input_tokens = int(usage["prompt_tokens"])
                            if usage.get("completion_tokens") is not None:
                                usage_output_tokens = int(usage["completion_tokens"])
        except httpx.TimeoutException as te:
            raise LLMTimeoutError(
                f"mimo agent chat exceeded {self._timeout}s",
                seconds=self._timeout,
            ) from te
        except httpx.HTTPError as he:
            raise LLMProviderDownError(f"mimo transport error: {he!r}") from he

        # Flush accumulated tool_calls. ToolUseEvent fires HERE (not on
        # the streaming arguments delta) because the runner needs the
        # full input dict in one shot to look up the tool spec and call
        # the handler.
        for idx in sorted(pending_tool_calls.keys()):
            slot = pending_tool_calls[idx]
            raw_args = slot["arguments"] or "{}"
            try:
                tool_input = json.loads(raw_args)
            except json.JSONDecodeError:
                tool_input = {"_malformed": raw_args[:500]}
            final_content.append(
                {
                    "type": "tool_use",
                    "id": slot["id"],
                    "name": slot["name"],
                    "input": tool_input,
                }
            )
            yield ToolUseEvent(
                id=slot["id"],
                name=slot["name"],
                input=tool_input,
            )

        # Persist text last so its position relative to tool_use blocks
        # mirrors what the GLM client emits.
        text_str = "".join(final_text_parts)
        if text_str:
            final_content.append({"type": "text", "text": text_str})

        usage_block: dict[str, int] | None = None
        if usage_input_tokens or usage_output_tokens:
            usage_block = {
                "input_tokens": usage_input_tokens,
                "output_tokens": usage_output_tokens,
            }
        yield MessageCompleteEvent(
            stop_reason=stop_reason,
            content=final_content,
            usage=usage_block,
        )
