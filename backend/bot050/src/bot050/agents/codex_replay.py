from __future__ import annotations

from typing import Any

from bot050.agents.codex_contract import CodexExtractionResult, CodexReadReceipts
from bot050.agents.tools.registry import ToolContext, tool_registry


def seed_read_receipts(ctx: ToolContext, receipts: CodexReadReceipts) -> None:
    # Current BOT050 write tools validate against the session's merged graph
    # view and no longer keep a read-receipt object on ToolContext. Keep the
    # contract field for older Codex prompt bundles, but replay does not need
    # to seed anything here.
    _ = (ctx, receipts)


async def replay_codex_operations(
    ctx: ToolContext, result: CodexExtractionResult
) -> list[dict[str, Any]]:
    seed_read_receipts(ctx, result.read_receipts)
    events: list[dict[str, Any]] = []
    ref_map: dict[str, str] = {}

    def resolve_refs(value: Any) -> Any:
        if isinstance(value, str):
            return ref_map.get(value, value)
        if isinstance(value, list):
            return [resolve_refs(item) for item in value]
        if isinstance(value, dict):
            return {key: resolve_refs(item) for key, item in value.items()}
        return value

    for operation in result.operations:
        definition = tool_registry.get(operation.tool)
        raw_input = operation.input
        if hasattr(raw_input, "model_dump"):
            raw_input = raw_input.model_dump()
        raw_input = resolve_refs(raw_input)
        parsed = definition.input_schema.model_validate(raw_input)
        tool_result, sse_events = await definition.handler(ctx, parsed)
        sanitized_anchor_retries = 0
        while (
            isinstance(tool_result, dict)
            and tool_result.get("error")
            and operation.tool in {"add_issue", "update_issue"}
            and sanitized_anchor_retries < 2
        ):
            error = str(tool_result["error"])
            if "unknown anchored relations" in error and raw_input.get(
                "anchored_relation_ids"
            ):
                events.append(
                    {
                        "type": "recoverable_tool_warning",
                        "tool": operation.tool,
                        "message": error,
                        "sanitized_field": "anchored_relation_ids",
                        "skipped": False,
                    }
                )
                raw_input = {**raw_input, "anchored_relation_ids": []}
            elif "unknown anchored entities" in error and raw_input.get(
                "anchored_entity_ids"
            ):
                events.append(
                    {
                        "type": "recoverable_tool_warning",
                        "tool": operation.tool,
                        "message": error,
                        "sanitized_field": "anchored_entity_ids",
                        "skipped": False,
                    }
                )
                raw_input = {**raw_input, "anchored_entity_ids": []}
            else:
                break
            sanitized_anchor_retries += 1
            parsed = definition.input_schema.model_validate(raw_input)
            tool_result, sse_events = await definition.handler(ctx, parsed)
        if isinstance(tool_result, dict) and tool_result.get("error"):
            error = str(tool_result["error"])
            if operation.tool.startswith("update_") and "not found" in error:
                events.append(
                    {
                        "type": "recoverable_tool_warning",
                        "tool": operation.tool,
                        "message": error,
                        "skipped": True,
                    }
                )
                continue
            if operation.tool == "add_relation" and "no entity matches" in error:
                events.append(
                    {
                        "type": "recoverable_tool_warning",
                        "tool": operation.tool,
                        "message": error,
                        "skipped": True,
                    }
                )
                continue
            raise RuntimeError(f"{operation.tool} failed: {error}")
        if operation.client_ref:
            for key in ("entity_id", "relation_id", "group_id", "issue_id", "solution_id"):
                if isinstance(tool_result, dict) and tool_result.get(key):
                    ref_map[operation.client_ref] = str(tool_result[key])
                    break
        events.extend(sse_events)
    return events
