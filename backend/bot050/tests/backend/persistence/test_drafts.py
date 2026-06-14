"""Draft sandbox lifecycle: insert_draft → list_drafts → commit/discard.

Exercises the three operation classes (pure add, copy-on-write replacement,
tombstone delete) using EntitiesRepo as the canonical example, then runs a
smoke check on each of the other four draftable repos to confirm the shared
helpers behave uniformly.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import (
    Entity,
    Group,
    Issue,
    Relation,
    Scene,
    Solution,
)
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import (
    ActorType,
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
    IssueStatus,
    Severity,
)

if TYPE_CHECKING:
    import duckdb


SESSION_A = "sess-A"
SESSION_B = "sess-B"


def _entity(label: str, **kwargs) -> Entity:
    ts = now()
    return Entity(
        id=new_id(),
        label=label,
        actor_type=ActorType.PAYER,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        **kwargs,
    )


def _seed_scene(conn: duckdb.DuckDBPyConnection) -> str:
    repo = ScenesRepo(conn)
    ts = now()
    s = Scene(id=new_id(), name="t", created_at=ts, updated_at=ts)
    repo.insert(s)
    return s.id


# ---------- Pure additions ----------------------------------------------------


def test_pure_add_invisible_until_commit(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    draft = _entity("draft 实体", draft_session_id=SESSION_A)
    repo.insert(draft)
    # Public view excludes drafts
    assert repo.list_alive() == []
    # Session can see its own drafts
    drafts = repo.list_drafts(SESSION_A)
    assert len(drafts) == 1 and drafts[0].id == draft.id


def test_pure_add_commit_promotes_to_committed(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    draft = _entity("upgrade me", draft_session_id=SESSION_A)
    repo.insert(draft)
    summary = repo.commit_drafts(SESSION_A)
    assert summary == {"added": 1, "replaced": 0, "deleted": 0}
    alive = repo.list_alive()
    assert [e.id for e in alive] == [draft.id]
    assert alive[0].draft_session_id is None
    assert repo.list_drafts(SESSION_A) == []


def test_pure_add_discard_removes_row(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    repo.insert(_entity("ephemeral", draft_session_id=SESSION_A))
    assert repo.discard_drafts(SESSION_A) == 1
    assert repo.list_alive() == []
    assert repo.list_drafts(SESSION_A) == []


# ---------- Copy-on-write replacement -----------------------------------------


def test_replacement_commit_copies_fields_onto_original(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    original = _entity("旧标签", aliases=["v1"])
    repo.insert(original)
    # Draft replaces it with new label + alias
    replacement = _entity(
        "新标签",
        aliases=["v2"],
        draft_session_id=SESSION_A,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    # Public view still shows the original
    assert [e.label for e in repo.list_alive()] == ["旧标签"]
    summary = repo.commit_drafts(SESSION_A)
    assert summary == {"added": 0, "replaced": 1, "deleted": 0}
    alive = repo.list_alive()
    # Same id (id continuity preserved); fields are now the draft's
    assert len(alive) == 1
    assert alive[0].id == original.id
    assert alive[0].label == "新标签"
    assert alive[0].aliases == ["v2"]
    # Draft row itself is gone
    assert repo.list_drafts(SESSION_A) == []


def test_replacement_discard_leaves_original_untouched(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    original = _entity("不要动我")
    repo.insert(original)
    repo.insert(
        _entity(
            "想改但被丢弃",
            draft_session_id=SESSION_A,
            draft_replaces_id=original.id,
        )
    )
    repo.discard_drafts(SESSION_A)
    alive = repo.list_alive()
    assert len(alive) == 1
    assert alive[0].id == original.id
    assert alive[0].label == "不要动我"


# ---------- Tombstone delete --------------------------------------------------


def test_tombstone_commit_soft_deletes_original(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    target = _entity("doomed")
    repo.insert(target)
    tombstone = _entity(
        "tomb-marker",
        draft_session_id=SESSION_A,
        draft_replaces_id=target.id,
        draft_pending_delete=True,
    )
    repo.insert(tombstone)
    summary = repo.commit_drafts(SESSION_A)
    assert summary == {"added": 0, "replaced": 0, "deleted": 1}
    # Original is soft-deleted (not visible in list_alive)
    assert repo.list_alive() == []
    assert repo.get(target.id).deleted_at is not None
    # Tombstone row is gone
    assert repo.list_drafts(SESSION_A) == []


def test_tombstone_discard_leaves_original_alive(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    target = _entity("survivor")
    repo.insert(target)
    repo.insert(
        _entity(
            "tomb",
            draft_session_id=SESSION_A,
            draft_replaces_id=target.id,
            draft_pending_delete=True,
        )
    )
    repo.discard_drafts(SESSION_A)
    alive = repo.list_alive()
    assert [e.id for e in alive] == [target.id]
    assert alive[0].deleted_at is None


# ---------- Session isolation -------------------------------------------------


def test_drafts_do_not_leak_across_sessions(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    repo.insert(_entity("A's draft", draft_session_id=SESSION_A))
    repo.insert(_entity("B's draft", draft_session_id=SESSION_B))
    a_drafts = [d.label for d in repo.list_drafts(SESSION_A)]
    b_drafts = [d.label for d in repo.list_drafts(SESSION_B)]
    assert a_drafts == ["A's draft"]
    assert b_drafts == ["B's draft"]
    # Committing A's drafts must not touch B's
    repo.commit_drafts(SESSION_A)
    assert [d.label for d in repo.list_drafts(SESSION_B)] == ["B's draft"]
    assert [e.label for e in repo.list_alive()] == ["A's draft"]


def test_mixed_batch_commit_applies_all_three_classes(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    keep_unchanged = _entity("不动")
    to_replace = _entity("旧名")
    to_delete = _entity("待删")
    repo.insert(keep_unchanged)
    repo.insert(to_replace)
    repo.insert(to_delete)
    # Three drafts in one session
    repo.insert(_entity("纯新增", draft_session_id=SESSION_A))
    repo.insert(
        _entity(
            "新名",
            draft_session_id=SESSION_A,
            draft_replaces_id=to_replace.id,
        )
    )
    repo.insert(
        _entity(
            "tomb",
            draft_session_id=SESSION_A,
            draft_replaces_id=to_delete.id,
            draft_pending_delete=True,
        )
    )
    summary = repo.commit_drafts(SESSION_A)
    assert summary == {"added": 1, "replaced": 1, "deleted": 1}
    alive = sorted(e.label for e in repo.list_alive())
    assert alive == ["不动", "新名", "纯新增"]
    assert repo.list_drafts(SESSION_A) == []


# ---------- Smoke checks for the other four repos -----------------------------


def test_relations_draft_lifecycle(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    e_repo = EntitiesRepo(migrated_conn)
    src = _entity("src")
    dst = _entity("dst")
    e_repo.insert(src)
    e_repo.insert(dst)
    repo = RelationsRepo(migrated_conn)
    ts = now()
    rel = Relation(
        id=new_id(),
        src_id=src.id,
        dst_id=dst.id,
        scene_ids=["scene-1"],
        label="知会",
        interaction_type=EdgeType.INFORMATION_FLOW,
        direction=Direction.DIRECTED,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        draft_session_id=SESSION_A,
    )
    repo.insert(rel)
    assert repo.list_by_scene("scene-1") == []
    assert len(repo.list_drafts(SESSION_A)) == 1
    repo.commit_drafts(SESSION_A)
    committed = repo.list_by_scene("scene-1")
    assert len(committed) == 1
    assert committed[0].id == rel.id


def test_groups_draft_lifecycle(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GroupsRepo(migrated_conn)
    ts = now()
    g = Group(
        id=new_id(),
        label="区域 A",
        member_node_ids=["x", "y"],
        scene_ids=["scene-1"],
        semantic_type=GroupSemanticType.PROCESS,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        draft_session_id=SESSION_A,
    )
    repo.insert(g)
    assert repo.list_by_scene("scene-1") == []
    assert repo.discard_drafts(SESSION_A) == 1
    assert repo.list_drafts(SESSION_A) == []


def test_issues_draft_lifecycle(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    repo = IssuesRepo(migrated_conn)
    ts = now()
    issue = Issue(
        id=new_id(),
        scene_id=scene_id,
        label="数据孤岛",
        severity=Severity.HIGH,
        status=IssueStatus.OPEN,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        draft_session_id=SESSION_A,
    )
    repo.insert(issue)
    assert repo.list_by_scene(scene_id) == []
    repo.commit_drafts(SESSION_A)
    assert [i.id for i in repo.list_by_scene(scene_id)] == [issue.id]


def test_solutions_draft_lifecycle(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    issues = IssuesRepo(migrated_conn)
    ts = now()
    parent = Issue(
        id=new_id(),
        scene_id=scene_id,
        label="parent issue",
        severity=Severity.MEDIUM,
        status=IssueStatus.OPEN,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )
    issues.insert(parent)
    repo = SolutionsRepo(migrated_conn)
    sol = Solution(
        id=new_id(),
        issue_id=parent.id,
        label="试点方案",
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        draft_session_id=SESSION_A,
    )
    repo.insert(sol)
    assert repo.list_by_issue(parent.id) == []
    summary = repo.commit_drafts(SESSION_A)
    assert summary["added"] == 1
    assert [s.id for s in repo.list_by_issue(parent.id)] == [sol.id]
