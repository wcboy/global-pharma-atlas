"""Tests for BOT100's read-only BOT050 bridge tools.

The tools are intentionally HTTP read-through wrappers: BOT100 can inspect
BOT050 Policy Graph scenes, but cannot create, patch, delete, ingest, upload,
or draft graph changes through this bridge.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest

_BOT100_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_BOT100_SRC) not in sys.path:
    sys.path.insert(0, str(_BOT100_SRC))

from bot100.harness.integration import _register_bot050_read_tools  # noqa: E402
from bot100.harness.models import ToolPermission  # noqa: E402
from bot100.harness.runtime import HarnessRuntime  # noqa: E402
from bot100.harness.tools.bot050_read import (  # noqa: E402
    BOT050_READ_TOOL_CLASSES,
    Bot050FindEntitiesTool,
    Bot050GetGraphSnapshotTool,
    Bot050GetSceneGraphTool,
    Bot050InspectEntityTool,
    Bot050InspectRelationTool,
    Bot050ListIssuesTool,
    Bot050ListRelationsTool,
    Bot050ListScenesTool,
)
from bot100.harness.tools.config import ToolConfig  # noqa: E402
from bot100.mcp_server import MCPServer  # noqa: E402

EXPECTED_TOOL_NAMES = {
    "bot050_list_scenes",
    "bot050_get_scene_graph",
    "bot050_find_entities",
    "bot050_inspect_entity",
    "bot050_list_relations",
    "bot050_inspect_relation",
    "bot050_list_issues",
    "bot050_get_graph_snapshot",
}


def _entity(
    entity_id: str,
    label: str,
    actor_type: str,
    *,
    aliases: list[str] | None = None,
    source_refs: list[str] | None = None,
    citations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": entity_id,
        "label": label,
        "node_kind": "actor",
        "actor_type": actor_type,
        "description_short": f"{label} description",
        "aliases": aliases or [],
        "source_refs": source_refs or [],
        "created_via": "manual",
        "attributes": {"source": "fixture"},
        "tags": ["fixture"],
        "extra": {},
        "sub_entity_ids": [],
        "secondary_actor_types": [],
        "citations": citations or [],
        "schema_version": 1,
        "created_at": "2026-05-13T00:00:00Z",
        "updated_at": "2026-05-13T00:00:00Z",
    }


def _relation(
    relation_id: str,
    src_id: str,
    dst_id: str,
    label: str,
    interaction_type: str,
) -> dict[str, Any]:
    return {
        "id": relation_id,
        "src_id": src_id,
        "dst_id": dst_id,
        "scene_ids": ["scene-1"],
        "label": label,
        "interaction_type": interaction_type,
        "direction": "directed",
        "description_short": f"{label} description",
        "source_refs": ["doc#rel"],
        "created_via": "manual",
        "attributes": {"source": "fixture"},
        "tags": ["fixture"],
        "extra": {},
        "citations": [{"source": "policy-doc"}],
        "schema_version": 1,
        "created_at": "2026-05-13T00:00:00Z",
        "updated_at": "2026-05-13T00:00:00Z",
    }


GRAPH_EXPORT = {
    "scene": {
        "id": "scene-1",
        "name": "口腔种植体集采",
        "description": "fixture scene",
        "attributes": {},
        "tags": [],
        "extra": {},
        "schema_version": 1,
        "created_at": "2026-05-13T00:00:00Z",
        "updated_at": "2026-05-13T00:00:00Z",
    },
    "entities": [
        _entity(
            "e1",
            "国家医保局",
            "government_regulator",
            aliases=["国家医疗保障局"],
            source_refs=["doc#entity"],
            citations=[{"source": "policy-doc"}],
        ),
        _entity("e2", "省级医保局", "government_regulator"),
        _entity("e3", "Straumann", "industry_company", aliases=["士卓曼"]),
    ],
    "relations": [
        _relation("r1", "e1", "e3", "制定集采规则", "policy_flow"),
        _relation("r2", "e2", "e1", "执行监管要求", "policy_flow"),
    ],
    "groups": [
        {
            "id": "g1",
            "label": "政府监管",
            "member_node_ids": ["e1", "e2"],
            "scene_ids": ["scene-1"],
            "description": "政府监管机构集合",
            "semantic_type": "institutional",
            "source_refs": ["doc#group"],
            "created_via": "manual",
            "attributes": {},
            "tags": [],
            "extra": {},
            "citations": [],
            "schema_version": 1,
            "created_at": "2026-05-13T00:00:00Z",
            "updated_at": "2026-05-13T00:00:00Z",
        }
    ],
}

ISSUES_RESPONSE = {
    "items": [
        {
            "id": "i1",
            "scene_id": "scene-1",
            "label": "地方执行差异",
            "severity": "high",
            "status": "open",
            "description": "不同省份执行口径存在差异",
            "anchored_entity_ids": ["e1", "e2"],
            "anchored_relation_ids": ["r2"],
            "source_doc_ids": ["d1"],
            "resolution_notes": "建立统一监测口径",
            "source_refs": ["doc#issue"],
            "created_via": "llm",
            "attributes": {"policy_tools": ["集中带量采购"]},
            "tags": ["fixture"],
            "extra": {},
            "citations": [{"source": "policy-doc"}],
            "solutions": [
                {
                    "id": "s1",
                    "issue_id": "i1",
                    "label": "统一监测口径",
                    "description": "按月追踪地方执行偏差",
                    "status": "proposed",
                    "source_doc_ids": ["d1"],
                    "source_refs": ["doc#solution"],
                    "created_via": "llm",
                    "attributes": {},
                    "tags": [],
                    "extra": {},
                    "citations": [{"source": "policy-doc"}],
                    "schema_version": 1,
                    "created_at": "2026-05-13T00:00:00Z",
                    "updated_at": "2026-05-13T00:00:00Z",
                }
            ],
            "schema_version": 1,
            "created_at": "2026-05-13T00:00:00Z",
            "updated_at": "2026-05-13T00:00:00Z",
        }
    ]
}

SCENES_RESPONSE = {
    "items": [
        {
            **GRAPH_EXPORT["scene"],
            "entity_count": 3,
            "relation_count": 2,
        }
    ]
}


class FakeBot050Client:
    base_url = "http://bot050.test"

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}
        self.calls.append((path, clean_params))
        if path == "/api/scenes":
            return copy.deepcopy(SCENES_RESPONSE)
        if path == "/api/scenes/scene-1/export" and clean_params == {"format": "json"}:
            return copy.deepcopy(GRAPH_EXPORT)
        if path == "/api/issues" and clean_params == {"scene_id": "scene-1"}:
            return copy.deepcopy(ISSUES_RESPONSE)
        raise AssertionError(f"unexpected GET {path} {clean_params}")

    def post(self, *_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("BOT050 read bridge must not use POST")


@pytest.fixture
def tool_config(tmp_path: Path) -> ToolConfig:
    return ToolConfig(
        bot_root=str(tmp_path),
        data_dir=str(tmp_path / "data"),
        venv_python=sys.executable,
    )


def test_bot050_list_scenes_uses_read_only_scenes_endpoint(
    tool_config: ToolConfig,
) -> None:
    client = FakeBot050Client()

    result = Bot050ListScenesTool(tool_config, client=client).execute({})

    assert result.status == "success", result.error
    assert client.calls == [("/api/scenes", {})]
    assert result.output["count"] == 1
    assert result.output["scenes"][0]["id"] == "scene-1"
    assert result.output["scenes"][0]["entity_count"] == 3


def test_bot050_get_scene_graph_uses_export_endpoint_and_limits_inventory(
    tool_config: ToolConfig,
) -> None:
    client = FakeBot050Client()

    result = Bot050GetSceneGraphTool(tool_config, client=client).execute(
        {"scene_id": "scene-1", "max_items": 1, "max_chars": 50000}
    )

    assert result.status == "success", result.error
    assert client.calls == [("/api/scenes/scene-1/export", {"format": "json"})]
    assert result.output["counts"] == {"entities": 3, "relations": 2, "groups": 1}
    assert [item["label"] for item in result.output["entities"]] == ["国家医保局"]
    assert [item["label"] for item in result.output["relations"]] == ["制定集采规则"]
    assert result.output["entities"][0]["source_ref_count"] == 1
    assert result.output["entities"][0]["citation_count"] == 1
    assert result.output["relations"][0]["src_label"] == "国家医保局"
    assert result.output["relations"][0]["dst_label"] == "Straumann"
    assert result.output["groups"][0]["member_labels"] == ["国家医保局", "省级医保局"]
    assert result.output["truncated"] == {
        "entities": True,
        "relations": True,
        "groups": False,
        "by_max_chars": False,
    }


def test_bot050_find_entities_matches_labels_aliases_and_descriptions(
    tool_config: ToolConfig,
) -> None:
    result = Bot050FindEntitiesTool(tool_config, client=FakeBot050Client()).execute(
        {"scene_id": "scene-1", "pattern": "士卓曼", "limit": 10}
    )

    assert result.status == "success", result.error
    assert result.output["total_matches"] == 1
    assert result.output["matches"][0]["id"] == "e3"
    assert result.output["matches"][0]["label"] == "Straumann"
    assert result.output["matches"][0]["aliases"] == ["士卓曼"]


def test_bot050_inspect_entity_resolves_incident_relation_neighbors(
    tool_config: ToolConfig,
) -> None:
    result = Bot050InspectEntityTool(tool_config, client=FakeBot050Client()).execute(
        {"scene_id": "scene-1", "entity_id": "e1"}
    )

    assert result.status == "success", result.error
    assert result.output["entity"]["label"] == "国家医保局"
    assert result.output["entity"]["source_refs"] == ["doc#entity"]
    assert result.output["entity"]["citations"] == [{"source": "policy-doc"}]
    assert {
        (item["id"], item["this_side"], item["other_label"])
        for item in result.output["incident_relations"]
    } == {
        ("r1", "src", "Straumann"),
        ("r2", "dst", "省级医保局"),
    }


def test_bot050_list_and_inspect_relations_resolve_endpoint_labels(
    tool_config: ToolConfig,
) -> None:
    client = FakeBot050Client()

    listed = Bot050ListRelationsTool(tool_config, client=client).execute(
        {"scene_id": "scene-1", "interaction_type": "policy_flow", "limit": 1}
    )
    inspected = Bot050InspectRelationTool(tool_config, client=client).execute(
        {"scene_id": "scene-1", "relation_id": "r1"}
    )

    assert listed.status == "success", listed.error
    assert listed.output["total"] == 2
    assert listed.output["returned"] == 1
    assert listed.output["truncated"] is True
    assert listed.output["relations"][0]["src_label"] == "国家医保局"
    assert listed.output["relations"][0]["dst_label"] == "Straumann"
    assert inspected.status == "success", inspected.error
    assert inspected.output["relation"]["id"] == "r1"
    assert inspected.output["relation"]["source_refs"] == ["doc#rel"]
    assert inspected.output["relation"]["citation_count"] == 1


def test_bot050_list_issues_includes_solutions_and_anchor_labels(
    tool_config: ToolConfig,
) -> None:
    client = FakeBot050Client()

    result = Bot050ListIssuesTool(tool_config, client=client).execute(
        {"scene_id": "scene-1", "severity_min": "high", "limit": 20}
    )

    assert result.status == "success", result.error
    assert client.calls == [
        ("/api/issues", {"scene_id": "scene-1"}),
        ("/api/scenes/scene-1/export", {"format": "json"}),
    ]
    assert result.output["total"] == 1
    issue = result.output["issues"][0]
    assert issue["label"] == "地方执行差异"
    assert issue["anchor_labels"]["entities"] == ["国家医保局", "省级医保局"]
    assert issue["anchor_labels"]["relations"] == ["执行监管要求"]
    assert issue["solutions"][0]["label"] == "统一监测口径"
    assert issue["solutions"][0]["source_ref_count"] == 1


def test_bot050_get_graph_snapshot_combines_graph_and_issues(
    tool_config: ToolConfig,
) -> None:
    result = Bot050GetGraphSnapshotTool(tool_config, client=FakeBot050Client()).execute(
        {"scene_id": "scene-1", "max_items": 10, "max_chars": 50000}
    )

    assert result.status == "success", result.error
    assert result.output["counts"] == {
        "entities": 3,
        "relations": 2,
        "groups": 1,
        "issues": 1,
        "solutions": 1,
    }
    assert result.output["actor_type_distribution"] == {
        "government_regulator": 2,
        "industry_company": 1,
    }
    assert result.output["interaction_type_distribution"] == {"policy_flow": 2}
    assert result.output["issues"][0]["solutions"][0]["label"] == "统一监测口径"


def test_bot050_read_tools_register_as_auto_and_are_visible_to_mcp(
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    runtime = HarnessRuntime(
        data_dir=str(tmp_path / "runtime-data"),
        api_config={},
        enable_resilience=False,
    )

    _register_bot050_read_tools(runtime, tool_config)

    assert {cls.name for cls in BOT050_READ_TOOL_CLASSES} == EXPECTED_TOOL_NAMES
    assert set(runtime.registry.list_tools()) == EXPECTED_TOOL_NAMES
    for name in EXPECTED_TOOL_NAMES:
        assert runtime.registry.get_permission(name) == ToolPermission("auto")
        schema = runtime.registry.get_schema(name)
        assert schema is not None
        assert "action" not in schema
        assert "method" not in schema

    server = MCPServer(runtime=runtime, bot_root=str(tmp_path), graceful_init=True)
    mcp_tool_names = {tool["name"] for tool in server._handle_tools_list({})["tools"]}
    assert EXPECTED_TOOL_NAMES.issubset(mcp_tool_names)
