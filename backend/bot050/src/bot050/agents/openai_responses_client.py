"""OpenAIResponsesAgentClient — AgentClient over OpenAI's Responses API.

The AgentRunner stores conversation history in Anthropic-style content
blocks because GLM/Claude clients already use that protocol. This client
translates that local shape to Responses input items on every turn:
  - text blocks -> input/output text messages
  - tool_use blocks -> function_call items
  - tool_result blocks -> function_call_output items

Responses calls are currently non-streaming. The class still yields the
same AgentEvent sequence as streaming clients so the rest of BOT050 stays
provider-agnostic.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

import httpx

from bot050.agents.client import AgentClient
from bot050.agents.events import AgentEvent, MessageCompleteEvent, TextDeltaEvent, ToolUseEvent
from bot050.llm.errors import LLMProviderDownError, LLMTimeoutError
from bot050.llm.retry import with_transient_retry_async

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)


def _text_message(role: str, text: str) -> dict[str, Any]:
    content_type = "input_text" if role == "user" else "output_text"
    return {"role": role, "content": [{"type": content_type, "text": text}]}


def _image_content(block: dict[str, Any]) -> dict[str, Any] | None:
    source = block.get("source")
    if not isinstance(source, dict):
        return None
    if source.get("type") != "base64":
        return None
    media_type = source.get("media_type")
    data = source.get("data")
    if not isinstance(media_type, str) or not isinstance(data, str) or not data:
        return None
    return {
        "type": "input_image",
        "image_url": f"data:{media_type};base64,{data}",
    }


def _to_responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if isinstance(content, str):
            if content:
                out.append(_text_message(str(role or "user"), content))
            continue
        if not isinstance(content, list):
            continue

        if role == "user":
            content_parts: list[dict[str, Any]] = []

            def flush_content_parts() -> None:
                nonlocal content_parts
                if content_parts:
                    out.append({"role": "user", "content": content_parts})
                    content_parts = []

            for block in content:
                btype = block.get("type")
                if btype == "text":
                    text = block.get("text", "")
                    if text:
                        content_parts.append({"type": "input_text", "text": text})
                    continue
                if btype == "image":
                    image = _image_content(block)
                    if image is not None:
                        content_parts.append(image)
                    continue
                if btype == "tool_result":
                    flush_content_parts()
                    raw = block.get("content", "")
                    if not isinstance(raw, str):
                        raw = json.dumps(raw, ensure_ascii=False)
                    out.append(
                        {
                            "type": "function_call_output",
                            "call_id": block.get("tool_use_id", ""),
                            "output": raw,
                        }
                    )
            flush_content_parts()
            continue

        if role == "assistant":
            text_parts = []
            for block in content:
                btype = block.get("type")
                if btype == "text":
                    text_parts.append(block.get("text", ""))
                    continue
                if btype == "tool_use":
                    if text_parts:
                        out.append(_text_message("assistant", "\n".join(text_parts)))
                        text_parts = []
                    out.append(
                        {
                            "type": "function_call",
                            "call_id": block.get("id", ""),
                            "name": block.get("name", ""),
                            "arguments": json.dumps(
                                block.get("input", {}),
                                ensure_ascii=False,
                            ),
                        }
                    )
            if text_parts:
                out.append(_text_message("assistant", "\n".join(text_parts)))
    return out


def _to_responses_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": t.get("name", ""),
            "description": t.get("description", ""),
            "parameters": t.get("input_schema", {}),
        }
        for t in tools
    ]


def _usage_block(usage: dict[str, Any]) -> dict[str, int] | None:
    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    if not input_tokens and not output_tokens:
        return None
    return {"input_tokens": input_tokens, "output_tokens": output_tokens}


def _stop_reason(data: dict[str, Any], final_content: list[dict[str, Any]]) -> str:
    if any(block.get("type") == "tool_use" for block in final_content):
        return "tool_use"
    if data.get("status") == "incomplete":
        reason = (data.get("incomplete_details") or {}).get("reason")
        if reason in {"max_output_tokens", "max_tokens"}:
            return "max_tokens"
        return reason or "incomplete"
    return "end_turn"


class OpenAIResponsesAgentClient(AgentClient):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str = "gpt-5.5",
        reasoning_effort: str = "xhigh",
        store: bool = False,
        timeout_seconds: int = 300,
        _transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._store = store
        self._timeout = timeout_seconds
        self._transport = _transport

    async def _post_to_gateway(
        self,
        *,
        body: dict[str, Any],
        headers: dict[str, str],
    ) -> dict[str, Any]:
        """Single attempt at the Responses POST. Caller wraps this in
        :func:`with_transient_retry_async` to add the T3.5 retry policy.

        Raises:
          - :class:`LLMTimeoutError` if the gateway exceeds ``self._timeout``.
          - :class:`LLMProviderDownError` for any 4xx/5xx response body or
            transport-level httpx error. The retry policy distinguishes
            this from auth-style failures only by the wrapping decorator's
            retryable list — currently both are retried because we can't
            cheaply tell them apart without parsing every gateway's error
            shape. Tradeoff is documented in
            :mod:`bot050.llm.retry`.
        """
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
                transport=self._transport,
                headers={"user-agent": "BOT050/0.0.1"},
            ) as client:
                resp = await client.post("/responses", json=body, headers=headers)
                if resp.status_code >= 400:
                    text = resp.text[:500]
                    raise LLMProviderDownError(
                        f"openai responses gateway returned {resp.status_code}: {text}"
                    )
                return resp.json()
        except httpx.TimeoutException as te:
            raise LLMTimeoutError(
                f"openai responses agent chat exceeded {self._timeout}s",
                seconds=self._timeout,
            ) from te
        except httpx.HTTPError as he:
            raise LLMProviderDownError(f"openai responses transport error: {he!r}") from he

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
            "input": _to_responses_input(messages),
            "max_output_tokens": max_tokens,
            "store": self._store,
        }
        if system:
            body["instructions"] = system
        if self._reasoning_effort:
            body["reasoning"] = {"effort": self._reasoning_effort}
        if tools:
            body["tools"] = _to_responses_tools(tools)

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "content-type": "application/json",
        }

        # T3.5: wrap the gateway POST in a transient-retry helper. The
        # call is atomic (single request, single JSON response — no
        # mid-flight chunks to duplicate), so retry semantics are clean:
        # if the gateway returns 5xx / times out / drops connection,
        # we back off and try up to 3 times before propagating.
        data = await with_transient_retry_async(self._post_to_gateway)(
            body=body, headers=headers
        )

        final_content: list[dict[str, Any]] = []
        for item in data.get("output") or []:
            item_type = item.get("type")
            if item_type == "function_call":
                raw_args = item.get("arguments") or "{}"
                try:
                    tool_input = json.loads(raw_args)
                except json.JSONDecodeError:
                    tool_input = {"_malformed": raw_args[:500]}
                block = {
                    "type": "tool_use",
                    "id": item.get("call_id") or item.get("id") or "",
                    "name": item.get("name") or "",
                    "input": tool_input,
                }
                final_content.append(block)
                yield ToolUseEvent(id=block["id"], name=block["name"], input=tool_input)
                continue
            if item_type != "message":
                logger.debug("unknown Responses output item type=%r item=%s", item_type, item)
                continue
            text_parts: list[str] = []
            for content in item.get("content") or []:
                ctype = content.get("type")
                if ctype in {"output_text", "text"}:
                    text_parts.append(content.get("text", ""))
            text = "".join(text_parts)
            if text:
                final_content.append({"type": "text", "text": text})
                yield TextDeltaEvent(text=text)

        yield MessageCompleteEvent(
            stop_reason=_stop_reason(data, final_content),
            content=final_content,
            usage=_usage_block(data.get("usage") or {}),
        )
