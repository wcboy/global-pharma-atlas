"""AgentClient ABC — multi-turn tool-using chat contract.

This is the abstraction every model provider must satisfy to plug into
the AgentRunner loop. It deliberately maps 1:1 to the Anthropic
Messages API conventions (because that's the protocol our GLM gateway
already speaks) but is provider-agnostic in shape — Claude, OpenAI,
and any future gateway can implement it.

Compared to `bot050.llm.LLMProvider`:
  - LLMProvider is single-shot, returns a typed model
  - AgentClient is one-call-per-turn, yields incremental events
  - One AgentRunner.run() call may invoke chat_with_tools N times
    (once per model turn), with tool_result blocks injected between
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from bot050.agents.events import AgentEvent


class AgentClient(ABC):
    """Single abstract method: streamed chat with tool support."""

    @abstractmethod
    def chat_with_tools(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system: str,
        max_tokens: int = 4096,
    ) -> AsyncIterator[AgentEvent]:
        """One model turn against the provider.

        Args:
          messages: Anthropic-format message list. Each item is
            {role: "user"|"assistant", content: list[content_block]}.
          tools: Anthropic-format tool definitions. Each item is
            {name, description, input_schema (JSON Schema)}.
          system: System prompt string.
          max_tokens: Output token budget for this turn.

        Yields:
          AgentEvent stream. The terminal event is always
          MessageCompleteEvent — the runner uses its stop_reason to
          decide whether to continue the loop.

        Raises:
          LLMProviderDownError on transport/5xx
          LLMTimeoutError on per-call timeout
          LLMThinkingRunawayError if extended thinking exceeds budget
        """
        ...
