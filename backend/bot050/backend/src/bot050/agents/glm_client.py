"""GLMAgentClient — AgentClient impl over the GLM-5.1 gateway.

Wire format identical to GLMProvider (the same api.svips.org endpoint).
Differences:
  - Multi-turn `messages` array (one item per past turn) vs single user prompt
  - Multiple tools allowed (not forced via tool_choice — model picks)
  - Streams typed AgentEvents instead of accumulating one ExtractionResult
  - Inherits Plan-C tactical fixes: thinking:disabled, runaway abort,
    accept-encoding:identity (no gzip buffering)

Why not subclass GLMProvider: their public methods are wrong shape
(generate_initial_scene returns ExtractionResult). We share network
plumbing by inlining it — small enough that a base class would be
ceremony without payoff.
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


class GLMAgentClient(AgentClient):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str = "GLM-5.1",
        timeout_seconds: int = 300,
        disable_thinking: bool = True,
        max_thinking_chars: int = 20000,
        _transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._disable_thinking = disable_thinking
        self._max_thinking_chars = max_thinking_chars
        self._transport = _transport

    async def chat_with_tools(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system: str,
        max_tokens: int = 4096,
    ) -> AsyncIterator[AgentEvent]:
        body: dict[str, Any] = {
            "model": self._model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": messages,
            "stream": True,
        }
        if tools:
            body["tools"] = tools
            # Note: NO `tool_choice` here. Single-shot extraction forces
            # the tool, but in agent mode the model must be free to
            # answer in plain text when no tool is needed (e.g. final
            # summary turn). Forcing would break the loop's exit path.
        if self._disable_thinking:
            body["thinking"] = {"type": "disabled"}

        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            "accept": "text/event-stream",
            "accept-encoding": "identity",
            "cache-control": "no-cache",
        }

        # T4.9: retry the stream only before the first SSE delta is yielded.
        async for event in async_iter_with_transient_retry(
            lambda b=body, h=headers: self._stream_message_events(body=b, headers=h),
            label="glm_agent_stream",
        ):
            yield event

    async def _stream_message_events(
        self,
        *,
        body: dict[str, Any],
        headers: dict[str, str],
    ) -> AsyncIterator[AgentEvent]:
        """Consume the GLM /v1/messages SSE stream and yield AgentEvents."""
        # Per-block accumulators. content_block_start tells us which
        # index belongs to which type (thinking / text / tool_use); the
        # subsequent deltas use the same index. We key state by index
        # so multi-block responses (e.g. thinking-then-tool_use) parse
        # cleanly without inferring from delta types alone.
        block_meta: dict[int, dict[str, Any]] = {}
        accumulated_thinking_total = 0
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
                client.stream("POST", "/v1/messages", json=body, headers=headers) as resp,
            ):
                if resp.status_code >= 400:
                    body_bytes = await resp.aread()
                    text = body_bytes.decode("utf-8", errors="replace")[:500]
                    raise LLMProviderDownError(f"gateway returned {resp.status_code}: {text}")

                buffer = ""
                async for chunk in resp.aiter_text():
                    buffer += chunk
                    while True:
                        sep = buffer.find("\n\n")
                        if sep == -1:
                            break
                        block = buffer[:sep]
                        buffer = buffer[sep + 2 :]
                        event_name = "message"
                        data_str = ""
                        for line in block.split("\n"):
                            if line.startswith("event:"):
                                event_name = line[6:].strip()
                            elif line.startswith("data:"):
                                data_str += line[5:].lstrip()
                        if not data_str:
                            continue
                        try:
                            data = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        if event_name == "content_block_start":
                            idx = int(data.get("index", 0))
                            cb = data.get("content_block", {})
                            cb_type = cb.get("type", "unknown")
                            block_meta[idx] = {
                                "type": cb_type,
                                "text": "",
                                "partial_json": "",
                                "tool_id": cb.get("id"),
                                "tool_name": cb.get("name"),
                            }
                        elif event_name == "content_block_delta":
                            idx = int(data.get("index", 0))
                            meta = block_meta.setdefault(
                                idx,
                                {
                                    "type": "unknown",
                                    "text": "",
                                    "partial_json": "",
                                    "tool_id": None,
                                    "tool_name": None,
                                },
                            )
                            delta = data.get("delta", {})
                            dt = delta.get("type")
                            if dt == "thinking_delta":
                                text = delta.get("thinking", "")
                                meta["text"] += text
                                accumulated_thinking_total += len(text)
                                if (
                                    self._max_thinking_chars > 0
                                    and accumulated_thinking_total >= self._max_thinking_chars
                                ):
                                    raise LLMThinkingRunawayError(
                                        "GLM 思考已达 "
                                        + str(accumulated_thinking_total)
                                        + " 字仍未给出工具调用或文本回复"
                                        "（上限 "
                                        + str(self._max_thinking_chars)
                                        + " 字）。请缩窄你的问题。",
                                        thinking_chars=accumulated_thinking_total,
                                        limit=self._max_thinking_chars,
                                    )
                                if text:
                                    yield ThinkingDeltaEvent(text=text)
                            elif dt == "text_delta":
                                text = delta.get("text", "")
                                meta["text"] += text
                                if text:
                                    yield TextDeltaEvent(text=text)
                            elif dt == "input_json_delta":
                                meta["partial_json"] += delta.get("partial_json", "")
                        elif event_name == "content_block_stop":
                            idx = int(data.get("index", 0))
                            meta = block_meta.get(idx)
                            if not meta:
                                continue
                            if meta["type"] == "tool_use":
                                raw = meta["partial_json"] or "{}"
                                try:
                                    tool_input = json.loads(raw)
                                except json.JSONDecodeError:
                                    tool_input = {"_malformed": raw[:500]}
                                block_dict = {
                                    "type": "tool_use",
                                    "id": meta["tool_id"],
                                    "name": meta["tool_name"],
                                    "input": tool_input,
                                }
                                final_content.append(block_dict)
                                yield ToolUseEvent(
                                    id=meta["tool_id"] or "",
                                    name=meta["tool_name"] or "",
                                    input=tool_input,
                                )
                            elif meta["type"] == "text":
                                final_content.append({"type": "text", "text": meta["text"]})
                            # thinking blocks are deliberately NOT
                            # added to final_content — thinking is
                            # ephemeral and must NOT be sent back to
                            # the model on subsequent turns (would
                            # rapidly bloat context and confuse the
                            # model about its own past actions).
                        elif event_name == "message_delta":
                            sr = data.get("delta", {}).get("stop_reason")
                            if sr:
                                stop_reason = sr
                            # Anthropic emits the FINAL usage block
                            # on message_delta. Some providers also
                            # emit partial usage on message_start
                            # (input_tokens only); we pick the last
                            # non-zero value seen.
                            usage = data.get("usage") or {}
                            if isinstance(usage, dict):
                                if usage.get("input_tokens") is not None:
                                    usage_input_tokens = int(usage["input_tokens"])
                                if usage.get("output_tokens") is not None:
                                    usage_output_tokens = int(usage["output_tokens"])
                        elif event_name == "message_start":
                            # Some gateway builds report input_tokens
                            # eagerly on message_start. Keep the
                            # tightest count we see overall.
                            msg = data.get("message") or {}
                            start_usage = msg.get("usage") or {}
                            if isinstance(start_usage, dict):
                                if start_usage.get("input_tokens") is not None:
                                    usage_input_tokens = int(start_usage["input_tokens"])
                        elif event_name == "message_stop":
                            pass
                        elif event_name == "error":
                            err = data.get("error", {})
                            err_type = err.get("type", "unknown")
                            err_msg = err.get("message", str(data))
                            raise LLMProviderDownError(
                                f"gateway error event ({err_type}): {err_msg}"
                            )
                        else:
                            logger.debug(
                                "unknown SSE event type=%r data=%s",
                                event_name,
                                data_str[:200],
                            )
        except httpx.TimeoutException as te:
            raise LLMTimeoutError(
                f"agent chat exceeded {self._timeout}s", seconds=self._timeout
            ) from te
        except httpx.HTTPError as he:
            raise LLMProviderDownError(f"transport error: {he!r}") from he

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
