"""Agent runtime — multi-turn conversational graph editing.

This package is intentionally separate from `bot050.llm`:
  - `bot050.llm` is one-shot extraction (single request → ExtractionResult)
  - `bot050.agents` is multi-turn tool-use loops (model→tool→model→...)

The two share the same network layer (httpx + SSE parsing) but require
fundamentally different contracts. `LLMProvider.generate_initial_scene`
returns a typed Pydantic model; `AgentClient.chat_with_tools` returns a
stream of events because tool calls land in flight and need to be
acted on before the next model turn can be requested.

Phase A scope: read-only tools + chat-only UI. Write tools and sandbox
land in Phase B; UX polish in Phase C. See project_bot050_agent_architecture
in user memory for the durable design decisions.
"""

from bot050.agents.client import AgentClient
from bot050.agents.events import (
    AgentEvent,
    MessageCompleteEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolUseEvent,
)
from bot050.agents.tools.registry import ToolContext, ToolDefinition, tool_registry

__all__ = [
    "AgentClient",
    "AgentEvent",
    "MessageCompleteEvent",
    "TextDeltaEvent",
    "ThinkingDeltaEvent",
    "ToolContext",
    "ToolDefinition",
    "ToolUseEvent",
    "tool_registry",
]
