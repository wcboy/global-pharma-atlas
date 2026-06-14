"""Replay local Codex fact extraction tool operations into draft facts."""

from __future__ import annotations

from typing import Any

from bot050.agents.codex_fact_contract import CodexFactExtractionResult
from bot050.agents.tools.registry import ToolContext, tool_registry
from bot050.agents.tools.write import _fact_payload


async def replay_codex_facts(
    ctx: ToolContext, result: CodexFactExtractionResult
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for operation in result.operations:
        definition = tool_registry.get(operation.tool)
        raw_input: Any = operation.input
        if hasattr(raw_input, "model_dump"):
            raw_input = raw_input.model_dump()
        parsed = definition.input_schema.model_validate(raw_input)
        tool_result, sse_events = await definition.handler(ctx, parsed)
        if isinstance(tool_result, dict) and tool_result.get("error"):
            events.append(
                {
                    "type": "recoverable_fact_warning",
                    "tool": operation.tool,
                    "message": str(tool_result["error"]),
                    "skipped": True,
                }
            )
            continue
        events.extend(sse_events)
    return events


__all__ = ["_fact_payload", "replay_codex_facts"]
