"""Event types yielded by AgentClient.chat_with_tools.

The wire-format equivalent on the gateway side is Anthropic SSE; we
normalize it to a Pydantic-tagged union so multiple providers (Claude,
GLM, future GPT) can yield the same event shape regardless of how
their native protocol packages tokens.

Why a discriminated union vs plain dicts: type-safety for the runner
and the route layer (which converts these to outbound SSE frames).
The runner does ~5 isinstance checks per event; tagged unions make
that exhaustive at the type-checker level.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _BaseEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ThinkingDeltaEvent(_BaseEvent):
    """Chain-of-thought tokens. GLM-5.1 emits these freely; Claude emits
    them only when extended thinking is enabled. Surface them so the
    UI shows progress; never feed them back to the model."""

    type: Literal["thinking_delta"] = "thinking_delta"
    text: str


class TextDeltaEvent(_BaseEvent):
    """Plain text response tokens (the assistant's natural-language
    answer to the user). Streamed character-by-character."""

    type: Literal["text_delta"] = "text_delta"
    text: str


class ToolUseEvent(_BaseEvent):
    """Complete tool-use block — emitted once after the model has
    finished streaming the tool's input JSON. Contains the fully
    accumulated input dict, ready for the runner to execute.

    We deliberately don't surface the per-token input_json_delta stream
    (it's hard to use partial JSON for anything meaningful); we wait
    for the block to close, then yield once."""

    type: Literal["tool_use"] = "tool_use"
    id: str
    name: str
    input: dict[str, Any]


class MessageCompleteEvent(_BaseEvent):
    """End-of-message marker. stop_reason mirrors Anthropic:
      - end_turn: model is done (final text response, no more tools needed)
      - tool_use: model called tools and is waiting for results
      - max_tokens: model hit the output limit (truncated)
      - stop_sequence: rare — model hit a configured stop sequence
    The runner uses stop_reason to decide whether to loop.

    `usage` carries the gateway's per-turn token counts, surfaced from
    Anthropic's `message_delta.usage` block. `None` when the provider
    didn't emit a usage block (older gateway builds, error paths)."""

    type: Literal["message_complete"] = "message_complete"
    stop_reason: str
    content: list[dict[str, Any]]
    usage: dict[str, int] | None = None


AgentEvent = ThinkingDeltaEvent | TextDeltaEvent | ToolUseEvent | MessageCompleteEvent
