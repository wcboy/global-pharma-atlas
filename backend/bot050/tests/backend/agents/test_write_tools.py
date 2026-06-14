"""Write-tool handlers — draft sandbox semantics for the agent.

Coverage focus:
  - add_entity: pure-add path + SSE payload shape.
  - update_entity: committed → replacement draft; second update on same
    target → in-place update of the existing replacement (the
    one-draft-per-(table, original) invariant).
  - delete_entity: tombstone + cascade tombstones for committed relations,
    plus delete-of-pure-add cancels the draft outright.
  - add_relation: label-based endpoint resolution, error on miss.
  - add_group / add_issue / add_solution: smoke checks each domain wires.
  - add_fact: evidence-layer facts stay draft-scoped and cited.
  - update_relation, delete_relation: mirror the entity logic without cascade.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.agents.tools.read import (
    _find_entities,
    _FindEntitiesInput,
)
from bot050.agents.tools.registry import ToolContext
from bot050.agents.tools.write import (
    _add_artifact,
    _add_entity,
    _add_fact,
    _add_group,
    _add_issue,
    _add_relation,
    _add_solution,
    _AddArtifactInput,
    _AddEntityInput,
    _AddFactInput,
    _AddGroupInput,
    _AddIssueInput,
    _AddRelationInput,
    _AddSolutionInput,
    _delete_entity,
    _delete_relation,
    _DeleteEntityInput,
    _DeleteRelationInput,
    _link_sub_entity,
    _LinkSubEntityInput,
    _resolve_issue,
    _ResolveIssueInput,
    _unlink_sub_entity,
    _UnlinkSubEntityInput,
    _update_artifact,
    _update_entity,
    _update_issue,
    _update_relation,
    _UpdateArtifactInput,
    _UpdateEntityInput,
    _UpdateIssueInput,
    _UpdateRelationInput,
)
from bot050.persistence.models import Citation
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.solutions import SolutionsRepo

if TYPE_CHECKING:
    import duckdb


def _ctx(conn: duckdb.DuckDBPyConnection, scene_id: str, session_id: str) -> ToolContext:
    return ToolContext(conn=conn, scene_id=scene_id, session_id=session_id)


# ---------- add_entity --------------------------------------------------------


@pytest.mark.asyncio
async def test_add_entity_creates_draft_and_emits_event(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, events = await _add_entity(
        ctx, _AddEntityInput(label="TPA", actor_type="intermediary", aliases=["第三方支付"])
    )
    assert "entity_id" in result
    new_id_ = result["entity_id"]
    assert len(events) == 1
    ev = events[0]
    assert ev["type"] == "draft_entity_added"
    assert ev["label"] == "TPA"
    assert ev["actor_type"] == "intermediary"
    assert ev["draft_session_id"] == populated_scene["session_id"]

    # Public list_alive (committed-only) does NOT see the draft.
    repo = EntitiesRepo(conn)
    assert all(e.id != new_id_ for e in repo.list_alive())
    # But list_drafts(session) does.
    assert any(e.id == new_id_ for e in repo.list_drafts(populated_scene["session_id"]))


@pytest.mark.asyncio
async def test_add_entity_visible_to_subsequent_read_tool_in_same_session(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    await _add_entity(ctx, _AddEntityInput(label="新机构", actor_type="other"))
    found, _events = await _find_entities(ctx, _FindEntitiesInput(pattern="新机构"))
    assert any(m["label"] == "新机构" for m in found["matches"])
    assert any(m.get("is_draft") for m in found["matches"] if m["label"] == "新机构")


# ---------- update_entity -----------------------------------------------------


@pytest.mark.asyncio
async def test_update_entity_committed_creates_replacement_draft(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    target_id = populated_scene["payer_id"]
    result, events = await _update_entity(
        ctx, _UpdateEntityInput(entity_id=target_id, label="商业保险公司")
    )
    assert result["applied"] == "new_replacement_draft"
    assert events[0]["type"] == "draft_entity_updated"
    assert events[0]["label"] == "商业保险公司"
    assert events[0]["draft_replaces_id"] == target_id
    # Original committed row untouched.
    assert EntitiesRepo(conn).get(target_id).label == "商保公司"


@pytest.mark.asyncio
async def test_update_entity_twice_updates_existing_replacement_in_place(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    target_id = populated_scene["payer_id"]
    r1, _ = await _update_entity(ctx, _UpdateEntityInput(entity_id=target_id, label="V1"))
    assert r1["applied"] == "new_replacement_draft"
    r2, _ = await _update_entity(ctx, _UpdateEntityInput(entity_id=target_id, label="V2"))
    assert r2["applied"] == "in_place_replacement"
    drafts = EntitiesRepo(conn).list_drafts(populated_scene["session_id"])
    replacements = [d for d in drafts if d.draft_replaces_id == target_id]
    assert len(replacements) == 1
    assert replacements[0].label == "V2"


# ---------- delete_entity (cascade) -------------------------------------------


@pytest.mark.asyncio
async def test_delete_entity_committed_tombstones_and_cascades_to_relations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    payer_id = populated_scene["payer_id"]
    # Payer touches both rel1 (patient→payer) and rel2 (payer→provider).
    result, events = await _delete_entity(ctx, _DeleteEntityInput(entity_id=payer_id))
    assert result["applied"] == "tombstoned"
    assert result["cascaded"] == 2
    types = [e["type"] for e in events]
    assert types[0] == "draft_entity_deleted"
    assert types.count("draft_relation_deleted") == 2

    # Tombstone exists for entity.
    e_drafts = EntitiesRepo(conn).list_drafts(populated_scene["session_id"])
    e_tombs = [d for d in e_drafts if d.draft_replaces_id == payer_id and d.draft_pending_delete]
    assert len(e_tombs) == 1

    # Tombstones exist for both relations.
    r_drafts = RelationsRepo(conn).list_drafts(populated_scene["session_id"])
    r_tombs = [d for d in r_drafts if d.draft_pending_delete]
    assert {d.draft_replaces_id for d in r_tombs} == {
        populated_scene["rel1_id"],
        populated_scene["rel2_id"],
    }


@pytest.mark.asyncio
async def test_delete_entity_pure_add_drops_outright(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add_result, _ = await _add_entity(ctx, _AddEntityInput(label="临时", actor_type="other"))
    new_id_ = add_result["entity_id"]
    # Now delete it.
    del_result, events = await _delete_entity(ctx, _DeleteEntityInput(entity_id=new_id_))
    assert del_result["applied"] == "deleted_pure_add"
    assert events == [{"type": "draft_entity_deleted", "id": new_id_}]
    # Row is gone.
    drafts = EntitiesRepo(conn).list_drafts(populated_scene["session_id"])
    assert all(d.id != new_id_ for d in drafts)


# ---------- add_relation ------------------------------------------------------


@pytest.mark.asyncio
async def test_add_relation_resolves_endpoints_by_label(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, events = await _add_relation(
        ctx,
        _AddRelationInput(
            src="投保用户",
            dst="三甲医院",
            label="就诊",
            interaction_type="service_flow",
        ),
    )
    assert result["src_id"] == populated_scene["patient_id"]
    assert result["dst_id"] == populated_scene["provider_id"]
    assert events[0]["type"] == "draft_relation_added"
    assert events[0]["label"] == "就诊"
    assert events[0]["src_label"] == "投保用户"
    assert events[0]["dst_label"] == "三甲医院"


@pytest.mark.asyncio
async def test_add_relation_errors_on_unknown_endpoint(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, events = await _add_relation(
        ctx,
        _AddRelationInput(
            src="幽灵实体",
            dst="三甲医院",
            label="x",
            interaction_type="other",
        ),
    )
    assert "error" in result
    assert events == []


# ---------- update_relation, delete_relation ---------------------------------


@pytest.mark.asyncio
async def test_update_relation_committed_creates_replacement(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    rel1 = populated_scene["rel1_id"]
    result, events = await _update_relation(
        ctx, _UpdateRelationInput(relation_id=rel1, label="月缴保费")
    )
    assert result["applied"] == "new_replacement_draft"
    assert events[0]["label"] == "月缴保费"


@pytest.mark.asyncio
async def test_delete_relation_committed_tombstones(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    rel1 = populated_scene["rel1_id"]
    result, events = await _delete_relation(ctx, _DeleteRelationInput(relation_id=rel1))
    assert result["applied"] == "tombstoned"
    assert events == [{"type": "draft_relation_deleted", "id": rel1}]
    r_drafts = RelationsRepo(conn).list_drafts(populated_scene["session_id"])
    assert any(d.draft_replaces_id == rel1 and d.draft_pending_delete for d in r_drafts)


# ---------- group / issue / solution smoke tests ------------------------------


@pytest.mark.asyncio
async def test_add_group_validates_member_existence(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    bad, _ = await _add_group(
        ctx,
        _AddGroupInput(
            label="幽灵组",
            semantic_type="institutional",
            member_node_ids=["does-not-exist"],
        ),
    )
    assert "error" in bad
    good, events = await _add_group(
        ctx,
        _AddGroupInput(
            label="支付方",
            semantic_type="institutional",
            member_node_ids=[populated_scene["payer_id"]],
        ),
    )
    assert "group_id" in good
    assert events[0]["type"] == "draft_group_added"
    assert GroupsRepo(conn).list_drafts(populated_scene["session_id"])[0].label == "支付方"


@pytest.mark.asyncio
async def test_add_issue_then_resolve_creates_replacement(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="保费收据缺失", severity="high"))
    issue_id = add["issue_id"]
    # Resolve it (in-place since it's our own pure-add). Slice H.3 makes
    # source_doc_ids required — represents the document that resolved it.
    res, events = await _resolve_issue(
        ctx,
        _ResolveIssueInput(
            issue_id=issue_id,
            resolution_notes="补开发票流程",
            source_doc_ids=["doc_xyz"],
        ),
    )
    assert res["applied"] == "in_place_pure_add"
    assert events[0]["status"] == "resolved"
    assert events[0]["resolution_notes"] == "补开发票流程"


@pytest.mark.asyncio
async def test_add_solution_requires_existing_issue(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    bad, _ = await _add_solution(ctx, _AddSolutionInput(issue_id="ghost", label="x"))
    assert "error" in bad
    # Add an issue first, then solution against it.
    issue_add, _ = await _add_issue(ctx, _AddIssueInput(label="数据孤岛", severity="critical"))
    issue_id = issue_add["issue_id"]
    sol_add, events = await _add_solution(
        ctx, _AddSolutionInput(issue_id=issue_id, label="搭建中台", description="集中接入")
    )
    assert "solution_id" in sol_add
    assert events[0]["type"] == "draft_solution_added"
    sols = SolutionsRepo(conn).list_drafts(populated_scene["session_id"])
    assert len(sols) == 1
    assert sols[0].label == "搭建中台"


@pytest.mark.asyncio
async def test_add_solution_accepts_existing_solution_id_as_issue_ref(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    issue_add, _ = await _add_issue(ctx, _AddIssueInput(label="目录承接不清", severity="high"))
    issue_id = issue_add["issue_id"]
    first, _ = await _add_solution(
        ctx, _AddSolutionInput(issue_id=issue_id, label="明确承接边界")
    )

    second, events = await _add_solution(
        ctx,
        _AddSolutionInput(
            issue_id=first["solution_id"],
            label="补充部门协同细则",
        ),
    )

    assert "solution_id" in second
    assert events[0]["issue_id"] == issue_id
    sols = SolutionsRepo(conn).list_drafts(populated_scene["session_id"])
    assert len(sols) == 2
    assert {s.issue_id for s in sols} == {issue_id}


@pytest.mark.asyncio
async def test_add_solution_carries_source_doc_ids(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Agent-1: when the agent reads an attachment that proposes a fix
    for an existing issue, it must call add_solution with source_doc_ids
    so the solution is anchored to the source document. Both the SSE
    event payload and the persisted draft row carry the doc ids."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    issue_add, _ = await _add_issue(ctx, _AddIssueInput(label="商保赔付争议", severity="high"))
    sol_add, events = await _add_solution(
        ctx,
        _AddSolutionInput(
            issue_id=issue_add["issue_id"],
            label="搭建联合理赔通道",
            description="政企联合工作组",
            source_doc_ids=["doc_paper_42", "doc_interview_07"],
        ),
    )
    assert "solution_id" in sol_add
    assert events[0]["type"] == "draft_solution_added"
    assert events[0]["source_doc_ids"] == ["doc_paper_42", "doc_interview_07"]
    sols = SolutionsRepo(conn).list_drafts(populated_scene["session_id"])
    assert len(sols) == 1
    assert sols[0].source_doc_ids == ["doc_paper_42", "doc_interview_07"]


# ---------- session isolation -------------------------------------------------


# ---------- update_issue / resolve_issue scoping (Slice H.3) ------------------


@pytest.mark.asyncio
async def test_resolve_issue_rejects_empty_source_doc_ids(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Slice H.3: resolve_issue is now scoped to document-driven
    resolutions. Empty source_doc_ids must error with guidance."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="数据孤岛", severity="high"))
    res, _events = await _resolve_issue(
        ctx,
        _ResolveIssueInput(
            issue_id=add["issue_id"],
            resolution_notes="x",
            source_doc_ids=[],
        ),
    )
    assert "error" in res
    assert "update_issue" in res["error"].lower()


@pytest.mark.asyncio
async def test_resolve_issue_persists_source_doc_ids(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="目录不全", severity="medium"))
    res, events = await _resolve_issue(
        ctx,
        _ResolveIssueInput(
            issue_id=add["issue_id"],
            resolution_notes="按 2026 年新版目录补充",
            source_doc_ids=["doc_a", "doc_b"],
        ),
    )
    assert "error" not in res
    issue = IssuesRepo(conn).list_drafts(populated_scene["session_id"])[0]
    assert set(issue.source_doc_ids) == {"doc_a", "doc_b"}
    assert events[0]["status"] == "resolved"


@pytest.mark.asyncio
async def test_update_issue_changes_status_without_source_doc_requirement(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """update_issue is the path for status / severity / label changes
    that aren't backed by a document."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="数据共享", severity="medium"))
    res, events = await _update_issue(
        ctx,
        _UpdateIssueInput(
            issue_id=add["issue_id"],
            status="in_progress",
            severity="high",
        ),
    )
    assert "error" not in res
    assert events[0]["status"] == "in_progress"
    assert events[0]["severity"] == "high"


@pytest.mark.asyncio
async def test_update_issue_unknown_id_errors(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    res, _events = await _update_issue(
        ctx, _UpdateIssueInput(issue_id="ghost", status="in_progress")
    )
    assert "error" in res


@pytest.mark.asyncio
async def test_add_issue_persists_anchors_and_resolution_notes(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Issue extraction is not just label+severity — anchored entities,
    anchored relations, and resolution_notes must round-trip from the
    add_issue input through to the draft row so the canvas can highlight
    the anchors and the panel can show the reform direction."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    eid = populated_scene["payer_id"]
    rid = populated_scene["rel2_id"]
    add, events = await _add_issue(
        ctx,
        _AddIssueInput(
            label="保司无法直接结算给药企",
            severity="high",
            description="保司财务系统不支持药企直付,迫使所有结算走药店周转",
            anchored_entity_ids=[eid],
            anchored_relation_ids=[rid],
            source_doc_ids=["att_policy"],
            resolution_notes="试点上海:由统一支付结算平台代为清算",
            attributes={
                "policy_tools": ["统一支付结算平台"],
                "policy_tool_match_source": "agent_extraction",
            },
        ),
    )
    assert "issue_id" in add
    assert events[0]["anchored_entity_ids"] == [eid]
    assert events[0]["anchored_relation_ids"] == [rid]
    assert events[0]["source_doc_ids"] == ["att_policy"]
    assert events[0]["attributes"]["policy_tools"] == ["统一支付结算平台"]
    assert events[0]["resolution_notes"].startswith("试点上海")
    issue = IssuesRepo(conn).list_drafts(populated_scene["session_id"])[0]
    assert issue.anchored_entity_ids == [eid]
    assert issue.anchored_relation_ids == [rid]
    assert issue.source_doc_ids == ["att_policy"]
    assert issue.attributes["policy_tools"] == ["统一支付结算平台"]
    assert issue.resolution_notes is not None and "上海" in issue.resolution_notes


@pytest.mark.asyncio
async def test_update_issue_can_fill_missing_anchors_and_resolution_notes(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Re-reading the doc on a second pass must let update_issue patch in
    anchored_entity_ids / anchored_relation_ids / resolution_notes without
    forcing the agent through resolve_issue's document-resolution flow."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="结算不畅", severity="high"))
    res, events = await _update_issue(
        ctx,
        _UpdateIssueInput(
            issue_id=add["issue_id"],
            anchored_entity_ids=[populated_scene["payer_id"]],
            anchored_relation_ids=[populated_scene["rel2_id"]],
            resolution_notes="参考上海试点:支付平台代为清算",
            attributes={"policy_tools": ["创新药目录"]},
        ),
    )
    assert "error" not in res
    assert events[0]["anchored_entity_ids"] == [populated_scene["payer_id"]]
    assert events[0]["anchored_relation_ids"] == [populated_scene["rel2_id"]]
    assert events[0]["attributes"]["policy_tools"] == ["创新药目录"]
    assert "上海" in events[0]["resolution_notes"]
    issue = IssuesRepo(conn).list_drafts(populated_scene["session_id"])[0]
    assert issue.anchored_entity_ids == [populated_scene["payer_id"]]
    assert issue.anchored_relation_ids == [populated_scene["rel2_id"]]
    assert issue.attributes["policy_tools"] == ["创新药目录"]
    assert issue.resolution_notes is not None and "上海" in issue.resolution_notes


# ---------- issue anchor validation (Bug C) -----------------------------------


@pytest.mark.asyncio
async def test_add_issue_rejects_unknown_anchored_entity(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Hallucinated / cross-scene entity ids must NOT round-trip into the
    issue row — otherwise the frontend's PropertyEditor falls back to
    rendering `eid.slice(0,8)` (e.g. '01KQ81JT') because the entity isn't
    in the local map. Reject at the write boundary."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    res, events = await _add_issue(
        ctx,
        _AddIssueInput(
            label="测试锚定校验",
            severity="high",
            anchored_entity_ids=["entity-does-not-exist"],
        ),
    )
    assert "error" in res
    assert events == []
    # Side-effect proof: nothing got persisted.
    assert IssuesRepo(conn).list_drafts(populated_scene["session_id"]) == []


@pytest.mark.asyncio
async def test_add_issue_rejects_unknown_anchored_relation(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    res, events = await _add_issue(
        ctx,
        _AddIssueInput(
            label="测试锚定校验",
            severity="medium",
            anchored_relation_ids=["relation-does-not-exist"],
        ),
    )
    assert "error" in res
    assert events == []
    assert IssuesRepo(conn).list_drafts(populated_scene["session_id"]) == []


@pytest.mark.asyncio
async def test_add_issue_accepts_same_session_draft_entity_anchor(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Common pattern: agent adds a brand-new entity in this turn and
    immediately anchors an issue to it. The validator must accept entity
    ids visible in this session's draft view, not only committed ones."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add_ent, _ = await _add_entity(ctx, _AddEntityInput(label="新机构", actor_type="other"))
    new_eid = add_ent["entity_id"]
    res, events = await _add_issue(
        ctx,
        _AddIssueInput(
            label="新机构有问题",
            severity="medium",
            anchored_entity_ids=[new_eid],
        ),
    )
    assert "error" not in res
    assert events[0]["anchored_entity_ids"] == [new_eid]


@pytest.mark.asyncio
async def test_update_issue_rejects_unknown_anchored_entity(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="占位", severity="low"))
    res, events = await _update_issue(
        ctx,
        _UpdateIssueInput(
            issue_id=add["issue_id"],
            anchored_entity_ids=["ghost-entity"],
        ),
    )
    assert "error" in res
    assert events == []
    # Original issue's anchors must remain untouched (empty).
    drafts = IssuesRepo(conn).list_drafts(populated_scene["session_id"])
    assert all(d.anchored_entity_ids == [] for d in drafts)


@pytest.mark.asyncio
async def test_update_issue_rejects_unknown_anchored_relation(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_issue(ctx, _AddIssueInput(label="占位", severity="low"))
    res, events = await _update_issue(
        ctx,
        _UpdateIssueInput(
            issue_id=add["issue_id"],
            anchored_relation_ids=["ghost-relation"],
        ),
    )
    assert "error" in res
    assert events == []
    drafts = IssuesRepo(conn).list_drafts(populated_scene["session_id"])
    assert all(d.anchored_relation_ids == [] for d in drafts)


# ---------- sub-entity tools (Slice H.2) --------------------------------------


@pytest.mark.asyncio
async def test_link_sub_entity_appends_child_to_parent(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(
        ctx, _AddEntityInput(label="大型跨国药企", actor_type="supplier")
    )
    child_add, _ = await _add_entity(ctx, _AddEntityInput(label="辉瑞", actor_type="supplier"))
    parent_id = parent_add["entity_id"]
    child_id = child_add["entity_id"]

    res, events = await _link_sub_entity(
        ctx, _LinkSubEntityInput(parent_id=parent_id, child_id=child_id)
    )
    assert "error" not in res
    # The pure-add update path returns this applied marker
    assert res["applied"] == "in_place_pure_add"
    payload = events[0]
    assert payload["type"] == "draft_entity_updated"
    assert payload["sub_entity_ids"] == [child_id]


@pytest.mark.asyncio
async def test_link_sub_entity_idempotent(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(ctx, _AddEntityInput(label="家庭医疗", actor_type="provider"))
    child_add, _ = await _add_entity(ctx, _AddEntityInput(label="社康中心", actor_type="provider"))
    pid, cid = parent_add["entity_id"], child_add["entity_id"]
    await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id=cid))
    res, events = await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id=cid))
    assert res["applied"] == "noop_already_linked"
    assert events == []


@pytest.mark.asyncio
async def test_link_sub_entity_rejects_self_link(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(ctx, _AddEntityInput(label="A", actor_type="other"))
    pid = parent_add["entity_id"]
    res, _events = await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id=pid))
    assert "error" in res


@pytest.mark.asyncio
async def test_link_sub_entity_unknown_child_errors(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(ctx, _AddEntityInput(label="X", actor_type="other"))
    pid = parent_add["entity_id"]
    res, _events = await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id="ghost"))
    assert "error" in res


@pytest.mark.asyncio
async def test_unlink_sub_entity_removes_only_target(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(ctx, _AddEntityInput(label="药企", actor_type="supplier"))
    a_add, _ = await _add_entity(ctx, _AddEntityInput(label="辉瑞", actor_type="supplier"))
    b_add, _ = await _add_entity(ctx, _AddEntityInput(label="默沙东", actor_type="supplier"))
    pid = parent_add["entity_id"]
    await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id=a_add["entity_id"]))
    await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id=b_add["entity_id"]))

    res, events = await _unlink_sub_entity(
        ctx, _UnlinkSubEntityInput(parent_id=pid, child_id=a_add["entity_id"])
    )
    assert "error" not in res
    assert events[0]["sub_entity_ids"] == [b_add["entity_id"]]


@pytest.mark.asyncio
async def test_unlink_sub_entity_noop_when_not_linked(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    p, _ = await _add_entity(ctx, _AddEntityInput(label="P", actor_type="other"))
    c, _ = await _add_entity(ctx, _AddEntityInput(label="C", actor_type="other"))
    res, events = await _unlink_sub_entity(
        ctx, _UnlinkSubEntityInput(parent_id=p["entity_id"], child_id=c["entity_id"])
    )
    assert res["applied"] == "noop_not_linked"
    assert events == []


@pytest.mark.asyncio
async def test_add_entity_carries_secondary_actor_types(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Slice N — 患者组织 = primary association + secondary [patient]."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    res, events = await _add_entity(
        ctx,
        _AddEntityInput(
            label="患者组织",
            actor_type="association",
            secondary_actor_types=["patient"],
        ),
    )
    assert "error" not in res
    assert events[0]["secondary_actor_types"] == ["patient"]
    drafts = EntitiesRepo(conn).list_drafts(populated_scene["session_id"])
    new = next(d for d in drafts if d.id == res["entity_id"])
    assert new.actor_type == "association"
    assert new.secondary_actor_types == ["patient"]


@pytest.mark.asyncio
async def test_add_entity_filters_primary_from_secondaries(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    res, events = await _add_entity(
        ctx,
        _AddEntityInput(
            label="X",
            actor_type="association",
            secondary_actor_types=["association", "patient", "association"],
        ),
    )
    assert events[0]["secondary_actor_types"] == ["patient"]


@pytest.mark.asyncio
async def test_update_entity_clears_secondary_actor_types(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    add, _ = await _add_entity(
        ctx,
        _AddEntityInput(
            label="X",
            actor_type="association",
            secondary_actor_types=["patient"],
        ),
    )
    res, events = await _update_entity(
        ctx,
        _UpdateEntityInput(entity_id=add["entity_id"], secondary_actor_types=[]),
    )
    assert res["applied"] == "in_place_pure_add"
    assert events[0]["secondary_actor_types"] == []


@pytest.mark.asyncio
async def test_link_sub_entity_rejects_kind_mismatch(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Slice L.2 — parent and child must share actor_type. The canvas's
    color/shape inheritance only makes sense when children visually merge
    into the parent's category. Forcing the agent to address the mismatch
    explicitly avoids silent miscolored stacks."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(ctx, _AddEntityInput(label="医院集团", actor_type="provider"))
    child_add, _ = await _add_entity(ctx, _AddEntityInput(label="药企", actor_type="supplier"))
    res, events = await _link_sub_entity(
        ctx,
        _LinkSubEntityInput(
            parent_id=parent_add["entity_id"],
            child_id=child_add["entity_id"],
        ),
    )
    assert "error" in res
    assert "actor_type" in res["error"] or "kind" in res["error"]
    assert events == []


@pytest.mark.asyncio
async def test_add_entity_rejects_sub_entity_kind_mismatch(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """add_entity with sub_entity_ids[] must validate every child's kind
    against the new parent's actor_type."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    child_add, _ = await _add_entity(ctx, _AddEntityInput(label="C", actor_type="supplier"))
    res, events = await _add_entity(
        ctx,
        _AddEntityInput(
            label="P",
            actor_type="provider",
            sub_entity_ids=[child_add["entity_id"]],
        ),
    )
    assert "error" in res
    assert events == []


@pytest.mark.asyncio
async def test_update_entity_rejects_actor_change_with_existing_children(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Changing a parent's actor_type while it still has children would
    desync the parent/child kinds. Force the agent to unlink first."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    parent_add, _ = await _add_entity(ctx, _AddEntityInput(label="P", actor_type="provider"))
    child_add, _ = await _add_entity(ctx, _AddEntityInput(label="C", actor_type="provider"))
    pid, cid = parent_add["entity_id"], child_add["entity_id"]
    await _link_sub_entity(ctx, _LinkSubEntityInput(parent_id=pid, child_id=cid))

    res, events = await _update_entity(
        ctx, _UpdateEntityInput(entity_id=pid, actor_type="supplier")
    )
    assert "error" in res
    assert events == []


@pytest.mark.asyncio
async def test_add_artifact_creates_instrument_draft_with_other_actor_type(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """NodeKind refactor — artifact tool creates a draft entity with
    node_kind=instrument, actor_type forced to 'other'."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, events = await _add_artifact(
        ctx,
        _AddArtifactInput(label="惠民保", node_kind="instrument"),
    )
    assert "entity_id" in result
    assert result["node_kind"] == "instrument"
    assert events[0]["node_kind"] == "instrument"
    assert events[0]["actor_type"] == "other"


@pytest.mark.asyncio
async def test_add_artifact_creates_platform_draft(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    result, _ = await _add_artifact(
        ctx,
        _AddArtifactInput(label="处方流转平台", node_kind="platform"),
    )
    assert result["node_kind"] == "platform"


@pytest.mark.asyncio
async def test_add_artifact_rejects_actor_child(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Cross-kind containment must fail: an instrument cannot contain
    actor sub_entity_ids."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    actor_add, _ = await _add_entity(ctx, _AddEntityInput(label="医院", actor_type="provider"))
    res, events = await _add_artifact(
        ctx,
        _AddArtifactInput(
            label="某政策",
            node_kind="instrument",
            sub_entity_ids=[actor_add["entity_id"]],
        ),
    )
    assert "error" in res
    assert "node_kind" in res["error"] or "kind" in res["error"]
    assert events == []


@pytest.mark.asyncio
async def test_link_sub_entity_rejects_cross_kind(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """An actor parent cannot adopt an instrument child via link_sub_entity."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    actor_add, _ = await _add_entity(ctx, _AddEntityInput(label="医保局", actor_type="government"))
    artifact_add, _ = await _add_artifact(
        ctx, _AddArtifactInput(label="创新药目录", node_kind="instrument")
    )
    res, events = await _link_sub_entity(
        ctx,
        _LinkSubEntityInput(
            parent_id=actor_add["entity_id"],
            child_id=artifact_add["entity_id"],
        ),
    )
    assert "error" in res
    assert "node_kind" in res["error"]
    assert events == []


@pytest.mark.asyncio
async def test_update_artifact_rejects_actor_target(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """update_artifact must refuse to operate on an actor entity — the
    user/agent should use update_entity instead."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    actor_add, _ = await _add_entity(ctx, _AddEntityInput(label="A", actor_type="provider"))
    res, _ = await _update_artifact(
        ctx,
        _UpdateArtifactInput(entity_id=actor_add["entity_id"], label="A2"),
    )
    assert "error" in res
    assert "actor" in res["error"]


@pytest.mark.asyncio
async def test_update_artifact_relabels_instrument(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    artifact_add, _ = await _add_artifact(
        ctx, _AddArtifactInput(label="创新药目录草稿", node_kind="instrument")
    )
    res, events = await _update_artifact(
        ctx,
        _UpdateArtifactInput(entity_id=artifact_add["entity_id"], label="创新药目录"),
    )
    assert "error" not in res
    assert events[0]["label"] == "创新药目录"
    assert events[0]["node_kind"] == "instrument"


@pytest.mark.asyncio
async def test_link_sub_entity_committed_parent_creates_replacement_draft(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Linking under a committed (not-this-session) parent must go through
    copy-on-write — original stays clean, draft replacement appears with
    the new sub_entity_ids list."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    # populated_scene's entities are committed (created with MANUAL).
    # 商保公司 is a committed payer — pick it as the abstract parent.
    parent_id = populated_scene["payer_id"]
    child_add, _ = await _add_entity(ctx, _AddEntityInput(label="平安健康险", actor_type="payer"))
    child_id = child_add["entity_id"]
    res, events = await _link_sub_entity(
        ctx, _LinkSubEntityInput(parent_id=parent_id, child_id=child_id)
    )
    assert res["applied"] == "new_replacement_draft"
    # Committed original is untouched
    repo = EntitiesRepo(conn)
    original = repo.get(parent_id)
    assert original.sub_entity_ids == []
    # New draft holds the new children list
    drafts = repo.list_drafts(populated_scene["session_id"])
    replacement = next(
        d for d in drafts if d.draft_replaces_id == parent_id and not d.draft_pending_delete
    )
    assert replacement.sub_entity_ids == [child_id]
    assert events[0]["type"] == "draft_entity_updated"


@pytest.mark.asyncio
async def test_write_tool_drafts_isolated_to_session(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    sess_a = populated_scene["session_id"]
    sess_b = "other-sess"
    ctx_a = _ctx(conn, populated_scene["scene_id"], sess_a)
    ctx_b = _ctx(conn, populated_scene["scene_id"], sess_b)
    await _add_entity(ctx_a, _AddEntityInput(label="A 的实体", actor_type="other"))
    await _add_entity(ctx_b, _AddEntityInput(label="B 的实体", actor_type="other"))
    a_drafts = EntitiesRepo(conn).list_drafts(sess_a)
    b_drafts = EntitiesRepo(conn).list_drafts(sess_b)
    assert {d.label for d in a_drafts} == {"A 的实体"}
    assert {d.label for d in b_drafts} == {"B 的实体"}


# ---------- citations (Cite-1) ------------------------------------------------


@pytest.mark.asyncio
async def test_add_entity_carries_citations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """When an entity is extracted from an attachment, the agent passes
    citations=[Citation(...)] so the row is anchored back to the source
    text. Both the persisted draft and the SSE payload carry them."""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    cites = [
        Citation(doc_id="doc_a", snippet="片段甲", offset_start=0, offset_end=3),
        Citation(doc_id="doc_a", snippet="片段乙", note="第二处出现"),
    ]
    add, events = await _add_entity(
        ctx,
        _AddEntityInput(
            label="文献抽取实体",
            actor_type="other",
            citations=cites,
        ),
    )
    assert "entity_id" in add
    assert events[0]["citations"] == [c.model_dump() for c in cites]
    drafts = EntitiesRepo(conn).list_drafts(populated_scene["session_id"])
    new = next(d for d in drafts if d.id == add["entity_id"])
    assert [c.model_dump() for c in new.citations] == [c.model_dump() for c in cites]


@pytest.mark.asyncio
async def test_add_relation_carries_citations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    cites = [Citation(doc_id="doc_p", snippet="原文支撑这条关系")]
    add, events = await _add_relation(
        ctx,
        _AddRelationInput(
            src=populated_scene["patient_id"],
            dst=populated_scene["payer_id"],
            label="按文件签订",
            interaction_type="contractual",
            citations=cites,
        ),
    )
    assert "relation_id" in add
    assert events[0]["citations"] == [c.model_dump() for c in cites]
    drafts = RelationsRepo(conn).list_drafts(populated_scene["session_id"])
    new = next(d for d in drafts if d.id == add["relation_id"])
    assert [c.model_dump() for c in new.citations] == [c.model_dump() for c in cites]


@pytest.mark.asyncio
async def test_add_issue_carries_citations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    cites = [Citation(doc_id="doc_q", snippet="问题来自此段文字")]
    add, events = await _add_issue(
        ctx,
        _AddIssueInput(
            label="文件揭示的问题",
            severity="medium",
            citations=cites,
        ),
    )
    assert "issue_id" in add
    assert events[0]["citations"] == [c.model_dump() for c in cites]
    drafts = IssuesRepo(conn).list_drafts(populated_scene["session_id"])
    new = next(d for d in drafts if d.id == add["issue_id"])
    assert [c.model_dump() for c in new.citations] == [c.model_dump() for c in cites]


@pytest.mark.asyncio
async def test_add_solution_carries_citations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    issue_add, _ = await _add_issue(ctx, _AddIssueInput(label="待解问题", severity="high"))
    cites = [Citation(doc_id="doc_r", snippet="文献给出的方案要点")]
    sol_add, events = await _add_solution(
        ctx,
        _AddSolutionInput(
            issue_id=issue_add["issue_id"],
            label="文献方案",
            source_doc_ids=["doc_r"],
            citations=cites,
        ),
    )
    assert "solution_id" in sol_add
    assert events[0]["citations"] == [c.model_dump() for c in cites]
    drafts = SolutionsRepo(conn).list_drafts(populated_scene["session_id"])
    new = next(d for d in drafts if d.id == sol_add["solution_id"])
    assert [c.model_dump() for c in new.citations] == [c.model_dump() for c in cites]


@pytest.mark.asyncio
async def test_add_fact_creates_draft_and_requires_citations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    cites = [Citation(doc_id="doc_fact", snippet="赔付率达到95.4%。")]

    missing, missing_events = await _add_fact(
        ctx,
        _AddFactInput(
            fact_type="metric_observation",
            subject_label="浙丽保",
            object_text="赔付率达到95.4%",
            source_doc_ids=["doc_fact"],
            linked_entity_ids=[populated_scene["payer_id"]],
        ),
    )
    assert "requires citations" in missing["error"]
    assert missing_events == []

    added, events = await _add_fact(
        ctx,
        _AddFactInput(
            fact_type="metric_observation",
            subject_label="浙丽保",
            predicate="赔付率",
            object_text="赔付率达到95.4%",
            metric_key="claim_ratio",
            value=95.4,
            value_text="95.4%",
            unit="%",
            source_doc_ids=["doc_fact"],
            linked_entity_ids=[populated_scene["payer_id"]],
            citations=cites,
        ),
    )

    assert "fact_id" in added
    assert events[0]["type"] == "draft_fact_added"
    assert events[0]["citations"] == [c.model_dump() for c in cites]
    drafts = EvidenceFactsRepo(conn).list_drafts(populated_scene["session_id"])
    fact = next(item for item in drafts if item.id == added["fact_id"])
    assert fact.metric_key == "claim_ratio"
    assert fact.linked_entity_ids == [populated_scene["payer_id"]]


@pytest.mark.asyncio
async def test_add_fact_skips_duplicate_draft(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    cites = [Citation(doc_id="doc_fact", snippet="赔付率达到95.4%。")]
    base = _AddFactInput(
        fact_type="metric_observation",
        subject_label="浙丽保",
        predicate="赔付率",
        object_text="赔付率达到95.4%。",
        metric_key="claim_ratio",
        value=95.4,
        value_text="95.4%",
        unit="%",
        source_doc_ids=["doc_fact"],
        linked_entity_ids=[populated_scene["payer_id"]],
        citations=cites,
    )

    first, _ = await _add_fact(ctx, base)
    second, events = await _add_fact(
        ctx,
        base.model_copy(update={"object_text": "赔付率达到 95.4%"}),
    )

    assert "fact_id" in first
    assert second == {
        "skipped": True,
        "reason": "duplicate_fact",
        "existing_fact_id": first["fact_id"],
    }
    assert events[0]["type"] == "draft_fact_duplicate_skipped"
    assert len(EvidenceFactsRepo(conn).list_drafts(populated_scene["session_id"])) == 1


@pytest.mark.asyncio
async def test_update_entity_overwrites_citations(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Passing `citations=[...]` on update_entity replaces the prior list
    on the draft. (Both the own-pure-add and replacement-draft branches
    behave the same way; we exercise the pure-add branch here.)"""
    ctx = _ctx(conn, populated_scene["scene_id"], populated_scene["session_id"])
    initial = [Citation(doc_id="doc_a", snippet="旧片段")]
    add, _ = await _add_entity(
        ctx,
        _AddEntityInput(
            label="待改实体",
            actor_type="other",
            citations=initial,
        ),
    )
    new_cites = [
        Citation(doc_id="doc_b", snippet="新片段一"),
        Citation(doc_id="doc_c", snippet="新片段二"),
    ]
    res, events = await _update_entity(
        ctx,
        _UpdateEntityInput(entity_id=add["entity_id"], citations=new_cites),
    )
    assert res["applied"] == "in_place_pure_add"
    assert events[0]["citations"] == [c.model_dump() for c in new_cites]
    drafts = EntitiesRepo(conn).list_drafts(populated_scene["session_id"])
    updated = next(d for d in drafts if d.id == add["entity_id"])
    assert [c.model_dump() for c in updated.citations] == [c.model_dump() for c in new_cites]
