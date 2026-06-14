from __future__ import annotations

import duckdb
import pytest

from bot050.agents.codex_contract import CodexExtractionResult
from bot050.agents.codex_replay import replay_codex_operations
from bot050.agents.tools.registry import ToolContext
from bot050.persistence.repositories.issues import IssuesRepo


@pytest.mark.asyncio
async def test_replay_drops_unknown_issue_relation_anchor(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    result = CodexExtractionResult.model_validate(
        {
            "summary": "抽取 1 条问题。",
            "read_receipts": {
                "entity_ids": [],
                "relation_ids": [],
                "group_ids": [],
                "issue_ids": [],
                "solution_ids": [],
            },
            "operations": [
                {
                    "tool": "add_issue",
                    "client_ref": "issue_1",
                    "input": {
                        "label": "价格调整周期不稳定",
                        "severity": "medium",
                        "description": "政策文本提到价格调整频繁带来企业预期不稳。",
                        "anchored_relation_ids": ["rel_1"],
                        "source_doc_ids": ["att_1"],
                        "attributes": {
                            "policy_tools": ["药价调整机制"],
                            "policy_tool_match_source": "agent_extraction",
                        },
                        "citations": [
                            {
                                "doc_id": "att_1",
                                "snippet": "价格调整频繁，影响企业预期。",
                            }
                        ],
                    },
                }
            ],
            "warnings": [],
        }
    )
    ctx = ToolContext(
        conn=conn,
        scene_id=populated_scene["scene_id"],
        session_id=populated_scene["session_id"],
    )

    events = await replay_codex_operations(ctx, result)

    assert any(event["type"] == "recoverable_tool_warning" for event in events)
    issue = IssuesRepo(conn).list_drafts(populated_scene["session_id"])[0]
    assert issue.label == "价格调整周期不稳定"
    assert issue.anchored_relation_ids == []
