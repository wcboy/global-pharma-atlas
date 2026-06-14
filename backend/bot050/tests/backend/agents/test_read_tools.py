"""Read-only tool handlers — query_graph, find_entities, inspect_entity,
inspect_relation, list_issues."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.agents.tools.read import (
    _find_entities,
    _FindEntitiesInput,
    _get_graph_snapshot,
    _GetGraphSnapshotInput,
    _inspect_entity,
    _inspect_group,
    _inspect_relation,
    _InspectEntityInput,
    _InspectGroupInput,
    _InspectRelationInput,
    _list_groups,
    _list_issues,
    _list_relations,
    _ListGroupsInput,
    _ListIssuesInput,
    _ListRelationsInput,
    _query_graph,
    _QueryGraphInput,
)
from bot050.agents.tools.registry import ToolContext
from bot050.persistence.ids import new_id
from bot050.persistence.models import AgentSession, Group, Issue, Solution
from bot050.persistence.repositories.agent_sessions import AgentSessionsRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import (
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
    IssueStatus,
    Severity,
)

if TYPE_CHECKING:
    import duckdb


def _ctx(conn: duckdb.DuckDBPyConnection, scene_id: str, session_id: str) -> ToolContext:
    return ToolContext(conn=conn, scene_id=scene_id, session_id=session_id)


@pytest.mark.asyncio
async def test_query_graph_returns_distributions(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _query_graph(ctx, _QueryGraphInput())
    assert result["scene_id"] == populated_scene["scene_id"]
    assert result["entity_count"] == 3
    assert result["relation_count"] == 2
    assert result["actor_type_distribution"] == {
        "patient": 1,
        "payer": 1,
        "provider": 1,
    }
    assert result["interaction_type_distribution"] == {"money_flow": 2}
    assert sorted(result["entity_labels"]) == ["三甲医院", "商保公司", "投保用户"]


@pytest.mark.asyncio
async def test_find_entities_pattern_match(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _find_entities(ctx, _FindEntitiesInput(pattern="保"))
    labels = {m["label"] for m in result["matches"]}
    assert labels == {"商保公司", "投保用户"}


@pytest.mark.asyncio
async def test_find_entities_alias_match(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    # "参保人" is an alias of 投保用户.
    result, _events = await _find_entities(ctx, _FindEntitiesInput(pattern="参保"))
    assert len(result["matches"]) == 1
    assert result["matches"][0]["label"] == "投保用户"


@pytest.mark.asyncio
async def test_find_entities_empty_pattern_returns_all(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _find_entities(ctx, _FindEntitiesInput(pattern="", limit=100))
    assert len(result["matches"]) == 3


@pytest.mark.asyncio
async def test_find_entities_respects_limit(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _find_entities(ctx, _FindEntitiesInput(pattern="", limit=2))
    assert len(result["matches"]) == 2
    assert result["truncated"] is True


@pytest.mark.asyncio
async def test_inspect_entity_returns_incident_relations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _inspect_entity(
        ctx, _InspectEntityInput(entity_id=populated_scene["payer_id"])
    )
    assert result["label"] == "商保公司"
    assert result["actor_type"] == "payer"
    incident = result["incident_relations"]
    assert len(incident) == 2
    other_labels = {r["other_label"] for r in incident}
    assert other_labels == {"投保用户", "三甲医院"}


@pytest.mark.asyncio
async def test_inspect_entity_unknown_returns_error(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _inspect_entity(ctx, _InspectEntityInput(entity_id="ghost"))
    assert "error" in result


@pytest.mark.asyncio
async def test_inspect_relation_resolves_endpoint_labels(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _inspect_relation(
        ctx, _InspectRelationInput(relation_id=populated_scene["rel1_id"])
    )
    assert result["src_label"] == "投保用户"
    assert result["dst_label"] == "商保公司"
    assert result["interaction_type"] == "money_flow"


@pytest.mark.asyncio
async def test_inspect_relation_unknown_returns_error(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _inspect_relation(ctx, _InspectRelationInput(relation_id="ghost"))
    assert "error" in result


@pytest.mark.asyncio
async def test_list_issues_with_severity_filter(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ts = datetime.now(tz=UTC)
    repo = IssuesRepo(conn)
    for label, sev in [
        ("致命问题", Severity.CRITICAL),
        ("严重问题", Severity.HIGH),
        ("一般问题", Severity.MEDIUM),
        ("轻微问题", Severity.LOW),
    ]:
        repo.insert(
            Issue(
                id=new_id(),
                scene_id=populated_scene["scene_id"],
                label=label,
                severity=sev,
                status=IssueStatus.OPEN,
                created_via=CreatedVia.MANUAL,
                created_at=ts,
                updated_at=ts,
            )
        )

    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    # All severities
    all_result, _events = await _list_issues(ctx, _ListIssuesInput())
    assert all_result["total"] == 4
    # Only high+critical
    high_result, _events = await _list_issues(ctx, _ListIssuesInput(severity_min="high"))
    assert high_result["total"] == 2
    labels = {i["label"] for i in high_result["issues"]}
    assert labels == {"致命问题", "严重问题"}


# ---------------------------------------------------------------------------
# Slice H.1 — list_relations / list_groups / inspect_group / get_graph_snapshot
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_relations_returns_all_with_resolved_labels(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _list_relations(ctx, _ListRelationsInput())
    assert result["total"] == 2
    pairs = {(r["src_label"], r["dst_label"]) for r in result["relations"]}
    assert pairs == {("投保用户", "商保公司"), ("商保公司", "三甲医院")}


@pytest.mark.asyncio
async def test_list_relations_filter_by_interaction_type(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    money = await _list_relations(ctx, _ListRelationsInput(interaction_type="money_flow"))
    info = await _list_relations(ctx, _ListRelationsInput(interaction_type="information_flow"))
    assert money[0]["total"] == 2
    assert info[0]["total"] == 0


@pytest.mark.asyncio
async def test_list_groups_with_member_labels(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ts = datetime.now(tz=UTC)
    GroupsRepo(conn).insert(
        Group(
            id=new_id(),
            label="支付链",
            member_node_ids=[populated_scene["patient_id"], populated_scene["payer_id"]],
            scene_ids=[populated_scene["scene_id"]],
            description="保费支付环",
            semantic_type=GroupSemanticType.PROCESS,
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _list_groups(ctx, _ListGroupsInput())
    assert result["total"] == 1
    g = result["groups"][0]
    assert g["label"] == "支付链"
    assert g["semantic_type"] == "process"
    assert sorted(g["member_labels"]) == sorted(["投保用户", "商保公司"])


@pytest.mark.asyncio
async def test_inspect_group_includes_internal_relations_only(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ts = datetime.now(tz=UTC)
    grp_id = new_id()
    GroupsRepo(conn).insert(
        Group(
            id=grp_id,
            label="保费链",
            member_node_ids=[
                populated_scene["patient_id"],
                populated_scene["payer_id"],
            ],
            scene_ids=[populated_scene["scene_id"]],
            description=None,
            semantic_type=GroupSemanticType.PROCESS,
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _inspect_group(ctx, _InspectGroupInput(group_id=grp_id))
    # Only the patient→payer relation has both endpoints inside; the
    # payer→provider one crosses the boundary and must be excluded.
    assert len(result["internal_relations"]) == 1
    assert result["internal_relations"][0]["src_label"] == "投保用户"
    assert result["internal_relations"][0]["dst_label"] == "商保公司"


@pytest.mark.asyncio
async def test_inspect_group_unknown_returns_error(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _inspect_group(ctx, _InspectGroupInput(group_id="ghost"))
    assert "error" in result


@pytest.mark.asyncio
async def test_get_graph_snapshot_inventories_all_kinds(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ts = datetime.now(tz=UTC)
    GroupsRepo(conn).insert(
        Group(
            id=new_id(),
            label="链",
            member_node_ids=[populated_scene["patient_id"]],
            scene_ids=[populated_scene["scene_id"]],
            description=None,
            semantic_type=GroupSemanticType.INFORMAL,
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    issue_id = new_id()
    IssuesRepo(conn).insert(
        Issue(
            id=issue_id,
            scene_id=populated_scene["scene_id"],
            label="测试问题",
            severity=Severity.MEDIUM,
            status=IssueStatus.OPEN,
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    SolutionsRepo(conn).insert(
        Solution(
            id=new_id(),
            issue_id=issue_id,
            label="committed 解决方案",
            description="落地方案",
            status="proposed",
            source_doc_ids=[],
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    # Draft solution owned by this session — must show up in snapshot too.
    SolutionsRepo(conn).insert(
        Solution(
            id=new_id(),
            issue_id=issue_id,
            label="draft 解决方案",
            description="agent 提的",
            status="proposed",
            source_doc_ids=[],
            created_via=CreatedVia.LLM_AGENT,
            created_at=ts,
            updated_at=ts,
            draft_session_id=populated_scene["session_id"],
        )
    )
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _events = await _get_graph_snapshot(ctx, _GetGraphSnapshotInput())
    assert result["counts"] == {
        "entities": 3,
        "relations": 2,
        "groups": 1,
        "issues": 1,
        "solutions": 2,
    }
    assert {e["label"] for e in result["entities"]} == {"投保用户", "商保公司", "三甲医院"}
    # Relations have resolved labels
    rel0 = result["relations"][0]
    assert rel0["src_label"] != "(unknown)"
    assert "interaction_type" in rel0
    # Solutions include both committed and same-session drafts, with
    # is_draft flag distinguishing them and issue_id linking to parent.
    sol_labels = {s["label"]: s for s in result["solutions"]}
    assert sol_labels["committed 解决方案"]["is_draft"] is False
    assert sol_labels["committed 解决方案"]["issue_id"] == issue_id
    assert sol_labels["draft 解决方案"]["is_draft"] is True
    assert sol_labels["draft 解决方案"]["status"] == "proposed"


# ---------------------------------------------------------------------------
# Scene-isolation regression — entities are project-global so the read tools
# MUST filter by the active scene's relations/groups/issues. Before the fix,
# every read tool exposed the full project entity pool to a fresh scene.
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_scene_and_orphan(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> dict[str, str]:
    """Add a SECOND scene with a session, plus an entity that exists in
    the global pool but is NOT referenced from the second scene at all.

    The entity IS connected via a relation to the FIRST scene only — so
    the second scene's read tools must not see it.
    """
    from bot050.persistence.models import Relation, Scene
    from bot050.persistence.repositories.relations import RelationsRepo
    from bot050.persistence.repositories.scenes import ScenesRepo

    ts = datetime.now(tz=UTC)

    # Orphan entity, attached only to the first scene's relations.
    from bot050.persistence.models import Entity
    from bot050.persistence.repositories.entities import EntitiesRepo

    orphan_id = new_id()
    EntitiesRepo(conn).insert(
        Entity(
            id=orphan_id,
            label="跨场景孤儿实体",
            actor_type="patient",
            description_short="只属于场景一",
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    RelationsRepo(conn).insert(
        Relation(
            id=new_id(),
            src_id=orphan_id,
            dst_id=populated_scene["payer_id"],
            scene_ids=[populated_scene["scene_id"]],
            label="孤儿连接",
            interaction_type=EdgeType.MONEY_FLOW,
            direction=Direction.DIRECTED,
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )

    # A second, empty scene + session.
    second_scene_id = new_id()
    ScenesRepo(conn).insert(
        Scene(
            id=second_scene_id,
            name="空场景",
            description="还没有任何实体/关系",
            created_at=ts,
            updated_at=ts,
        )
    )
    second_session_id = new_id()
    AgentSessionsRepo(conn).insert(
        AgentSession(
            id=second_session_id,
            scene_id=second_scene_id,
            title="新场景会话",
            created_at=ts,
            updated_at=ts,
        )
    )
    return {
        "second_scene_id": second_scene_id,
        "second_session_id": second_session_id,
        "orphan_id": orphan_id,
    }


@pytest.mark.asyncio
async def test_query_graph_excludes_entities_from_other_scenes(
    conn: duckdb.DuckDBPyConnection,
    populated_scene: dict[str, str],  # noqa: ARG001 — sets up the project pool
    isolated_scene_and_orphan: dict[str, str],
) -> None:
    ctx = _ctx(
        conn,
        isolated_scene_and_orphan["second_scene_id"],
        isolated_scene_and_orphan["second_session_id"],
    )
    result, _events = await _query_graph(ctx, _QueryGraphInput())
    assert result["entity_count"] == 0
    assert result["entity_labels"] == []


@pytest.mark.asyncio
async def test_find_entities_excludes_entities_from_other_scenes(
    conn: duckdb.DuckDBPyConnection,
    populated_scene: dict[str, str],  # noqa: ARG001
    isolated_scene_and_orphan: dict[str, str],
) -> None:
    ctx = _ctx(
        conn,
        isolated_scene_and_orphan["second_scene_id"],
        isolated_scene_and_orphan["second_session_id"],
    )
    result, _events = await _find_entities(ctx, _FindEntitiesInput(pattern="", limit=100))
    assert result["matches"] == []


@pytest.mark.asyncio
async def test_inspect_entity_returns_error_for_other_scene(
    conn: duckdb.DuckDBPyConnection,
    populated_scene: dict[str, str],  # noqa: ARG001
    isolated_scene_and_orphan: dict[str, str],
) -> None:
    ctx = _ctx(
        conn,
        isolated_scene_and_orphan["second_scene_id"],
        isolated_scene_and_orphan["second_session_id"],
    )
    result, _events = await _inspect_entity(
        ctx, _InspectEntityInput(entity_id=isolated_scene_and_orphan["orphan_id"])
    )
    assert "error" in result


@pytest.mark.asyncio
async def test_get_graph_snapshot_excludes_entities_from_other_scenes(
    conn: duckdb.DuckDBPyConnection,
    populated_scene: dict[str, str],  # noqa: ARG001
    isolated_scene_and_orphan: dict[str, str],
) -> None:
    ctx = _ctx(
        conn,
        isolated_scene_and_orphan["second_scene_id"],
        isolated_scene_and_orphan["second_session_id"],
    )
    result, _events = await _get_graph_snapshot(ctx, _GetGraphSnapshotInput())
    assert result["counts"]["entities"] == 0
    assert result["entities"] == []
