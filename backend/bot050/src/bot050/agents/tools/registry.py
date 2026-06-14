"""Tool registry primitives — ToolDefinition, ToolContext, registration.

A tool is a 4-tuple:
  - name: short identifier the model uses to call it
  - description: model-facing prose that disambiguates when to call
  - input_schema: Pydantic model that validates the model's arguments
  - handler: async function that executes the tool

Handler signature::

    async def handler(ctx: ToolContext, input: BaseModel)
        -> tuple[Any, list[dict[str, Any]]]

It returns `(result, sse_events)` where:
  - `result` is the JSON-serializable payload sent back to the model as a
    tool_result content block.
  - `sse_events` is a list of additional SSE frames the runner emits to the
    browser BEFORE the standard tool_call_completed frame. Read tools always
    return `(result, [])`. Write tools return draft_* events carrying the
    full payload of the affected row so the canvas can apply changes
    without a re-fetch (see Q3=b in AGENT_HANDOFF.md).

Why one global registry per process: tools are stateless code; binding
them per-request would just mean re-importing modules. The registry
is populated at import time via `register()` decorators.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    import duckdb
    from pydantic import BaseModel


# A handler returns (model-facing result, list of side-effect SSE events).
# Both halves are JSON-serializable dicts (or lists thereof). The runner
# emits each entry of the events list as an SSE frame BEFORE the standard
# tool_call_completed frame so the canvas reacts in order.
ToolReturn = tuple[Any, list[dict[str, Any]]]


@dataclass
class ToolContext:
    """Plumbed into every handler invocation.

    `conn` and `scene_id` are obvious. `session_id` is included so
    write tools (Phase B) can stamp draft_session_id on rows they
    create — read tools ignore it.
    """

    conn: duckdb.DuckDBPyConnection
    scene_id: str
    session_id: str


@dataclass
class ToolDefinition:
    name: str
    description: str
    input_schema: type[BaseModel]
    handler: Callable[[ToolContext, BaseModel], Awaitable[ToolReturn]]

    def to_anthropic_spec(self) -> dict[str, Any]:
        """Convert to the dict shape Anthropic Messages API expects.

        Pydantic's `model_json_schema()` returns a JSON-Schema dict;
        Anthropic's `input_schema` field accepts exactly that, plus
        Anthropic ignores any extra `$defs` / `title` keys at the top
        level (they don't affect tool calling).
        """
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema.model_json_schema(),
        }


class _ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if definition.name in self._tools:
            raise ValueError(f"tool {definition.name!r} already registered")
        self._tools[definition.name] = definition

    def get(self, name: str) -> ToolDefinition:
        if name not in self._tools:
            raise KeyError(f"tool {name!r} not registered")
        return self._tools[name]

    def all(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def to_anthropic_specs(self) -> list[dict[str, Any]]:
        return [t.to_anthropic_spec() for t in self._tools.values()]

    def clear(self) -> None:
        """Reset the registry — only used by tests to guarantee
        deterministic state across sessions."""
        self._tools.clear()


tool_registry = _ToolRegistry()
