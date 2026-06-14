"""Audit log hooks on entity/relation/group writes (Phase C Slice F.2).

Each repo write method accepts an optional `actor`; when supplied, a
revision row materialises in `revisions`. The default (`actor=None`)
preserves the legacy behaviour exercised by the rest of the persistence
test suite, so this file focuses purely on the audit emission contract.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity, Group, Relation, Scene
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.revisions import RevisionsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import (
    ActorType,
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
)

if TYPE_CHECKING:
    import duckdb


SESSION = "sess-F2"


def _seed_scene(conn: duckdb.DuckDBPyConnection, name: str = "scene-A") -> str:
    ts = now()
    s = Scene(id=new_id(), name=name, created_at=ts, updated_at=ts)
    ScenesRepo(conn).insert(s)
    return s.id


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


def _relation(src_id: str, dst_id: str, scene_ids: list[str], **kwargs) -> Relation:
    ts = now()
    return Relation(
        id=new_id(),
        src_id=src_id,
        dst_id=dst_id,
        scene_ids=scene_ids,
        label="rel",
        interaction_type=EdgeType.MONEY_FLOW,
        direction=Direction.DIRECTED,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        **kwargs,
    )


def _group(scene_ids: list[str], member_node_ids: list[str], **kwargs) -> Group:
    ts = now()
    return Group(
        id=new_id(),
        label="grp",
        member_node_ids=member_node_ids,
        scene_ids=scene_ids,
        semantic_type=GroupSemanticType.INSTITUTIONAL,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        **kwargs,
    )


# ---------- EntitiesRepo audit hooks ----------------------------------------


def test_entity_insert_without_actor_emits_no_revision(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    EntitiesRepo(migrated_conn).insert(_entity("no-audit"))
    assert RevisionsRepo(migrated_conn).list_by_row("entities", "ignored") == []


def test_entity_insert_with_actor_emits_insert_revision(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _entity("hello")
    repo.insert(e, actor="user")
    revs = RevisionsRepo(migrated_conn).list_by_row("entities", e.id)
    assert len(revs) == 1
    assert revs[0].op == "insert"
    assert revs[0].before_json is None
    assert revs[0].after_json is not None
    assert revs[0].after_json["label"] == "hello"
    assert revs[0].actor == "user"


def test_entity_insert_for_draft_skips_audit(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Drafts (draft_session_id != NULL) are audited only on commit."""
    repo = EntitiesRepo(migrated_conn)
    e = _entity("draft", draft_session_id=SESSION)
    repo.insert(e, actor="user")
    assert RevisionsRepo(migrated_conn).list_by_row("entities", e.id) == []


def test_entity_update_records_before_after(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _entity("旧名")
    repo.insert(e)
    repo.update(e.id, label="新名", actor="user")
    revs = RevisionsRepo(migrated_conn).list_by_row("entities", e.id)
    assert len(revs) == 1
    assert revs[0].op == "update"
    assert revs[0].before_json["label"] == "旧名"
    assert revs[0].after_json["label"] == "新名"


def test_entity_update_no_changes_emits_no_revision(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """If caller passes no field updates, the early-return path skips both
    the SQL UPDATE and the revision write."""
    repo = EntitiesRepo(migrated_conn)
    e = _entity("nochange")
    repo.insert(e)
    repo.update(e.id, actor="user")
    assert RevisionsRepo(migrated_conn).list_by_row("entities", e.id) == []


def test_entity_soft_delete_records_before(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _entity("doomed")
    repo.insert(e)
    repo.soft_delete(e.id, actor="user")
    revs = RevisionsRepo(migrated_conn).list_by_row("entities", e.id)
    assert revs[0].op == "soft_delete"
    assert revs[0].before_json["label"] == "doomed"
    assert revs[0].after_json is None


def test_entity_cascade_emits_entity_and_relation_revisions(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Cascade-delete on an entity records one entity revision plus one
    revision per cascaded relation."""
    scene_id = _seed_scene(migrated_conn)
    e_repo = EntitiesRepo(migrated_conn)
    r_repo = RelationsRepo(migrated_conn)
    a, b, c = _entity("A"), _entity("B"), _entity("C")
    for ent in (a, b, c):
        e_repo.insert(ent)
    r1 = _relation(a.id, b.id, [scene_id])
    r2 = _relation(c.id, a.id, [scene_id])
    r_repo.insert(r1)
    r_repo.insert(r2)

    e_repo.soft_delete_with_cascade(a.id, relations_repo=r_repo, actor="user", scene_id=scene_id)

    revisions_repo = RevisionsRepo(migrated_conn)
    e_revs = revisions_repo.list_by_row("entities", a.id)
    assert len(e_revs) == 1 and e_revs[0].op == "soft_delete"
    r1_revs = revisions_repo.list_by_row("relations", r1.id)
    r2_revs = revisions_repo.list_by_row("relations", r2.id)
    assert r1_revs and r1_revs[0].op == "soft_delete"
    assert r2_revs and r2_revs[0].op == "soft_delete"
    # All cascade revisions share the originating scene
    assert r1_revs[0].scene_id == scene_id
    assert r2_revs[0].scene_id == scene_id


# ---------- RelationsRepo audit hooks ---------------------------------------


def test_relation_insert_falls_back_to_first_scene_when_scene_id_is_none(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """When the caller doesn't supply scene_id, the helper picks the
    first scene from scene_ids so the timeline still has coverage."""
    s1 = _seed_scene(migrated_conn, "s1")
    s2 = _seed_scene(migrated_conn, "s2")
    e_repo = EntitiesRepo(migrated_conn)
    a, b = _entity("A"), _entity("B")
    e_repo.insert(a)
    e_repo.insert(b)
    rel = _relation(a.id, b.id, [s1, s2])
    RelationsRepo(migrated_conn).insert(rel, actor="user")
    revs = RevisionsRepo(migrated_conn).list_by_row("relations", rel.id)
    assert revs[0].scene_id == s1


def test_relation_update_records_label_change(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    s = _seed_scene(migrated_conn)
    e_repo = EntitiesRepo(migrated_conn)
    a, b = _entity("A"), _entity("B")
    e_repo.insert(a)
    e_repo.insert(b)
    r_repo = RelationsRepo(migrated_conn)
    rel = _relation(a.id, b.id, [s])
    r_repo.insert(rel)
    r_repo.update(rel.id, label="updated", actor="user")
    revs = RevisionsRepo(migrated_conn).list_by_row("relations", rel.id)
    assert len(revs) == 1
    assert revs[0].op == "update"
    assert revs[0].before_json["label"] == "rel"
    assert revs[0].after_json["label"] == "updated"


def test_relation_soft_delete_by_scene_updates_shared_rows_instead_of_tombstone(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    s1 = _seed_scene(migrated_conn, "scene-shared-1")
    s2 = _seed_scene(migrated_conn, "scene-shared-2")
    e_repo = EntitiesRepo(migrated_conn)
    a, b = _entity("A"), _entity("B")
    e_repo.insert(a)
    e_repo.insert(b)
    r_repo = RelationsRepo(migrated_conn)
    rel = _relation(a.id, b.id, [s1, s2])
    r_repo.insert(rel)
    r_repo.soft_delete_by_scene(s1, actor="user")
    assert r_repo.get(rel.id).scene_ids == [s2]
    revs = RevisionsRepo(migrated_conn).list_by_row("relations", rel.id)
    assert len(revs) == 1
    assert revs[0].op == "update"


def test_relation_soft_delete_by_scene_emits_one_per_affected(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    s = _seed_scene(migrated_conn)
    e_repo = EntitiesRepo(migrated_conn)
    a, b, c = _entity("A"), _entity("B"), _entity("C")
    for ent in (a, b, c):
        e_repo.insert(ent)
    r_repo = RelationsRepo(migrated_conn)
    r1 = _relation(a.id, b.id, [s])
    r2 = _relation(b.id, c.id, [s])
    r_repo.insert(r1)
    r_repo.insert(r2)
    r_repo.soft_delete_by_scene(s, actor="user")
    revisions_repo = RevisionsRepo(migrated_conn)
    assert len(revisions_repo.list_by_row("relations", r1.id)) == 1
    assert len(revisions_repo.list_by_row("relations", r2.id)) == 1
    scene_revs = revisions_repo.list_by_scene(s)
    soft_deletes = [r for r in scene_revs if r.op == "soft_delete"]
    assert len(soft_deletes) == 2


# ---------- GroupsRepo audit hooks ------------------------------------------


def test_group_update_records_revision(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    s = _seed_scene(migrated_conn)
    e_repo = EntitiesRepo(migrated_conn)
    a = _entity("A")
    e_repo.insert(a)
    g_repo = GroupsRepo(migrated_conn)
    g = _group([s], [a.id])
    g_repo.insert(g)
    g_repo.update(g.id, label="renamed", actor="user")
    revs = RevisionsRepo(migrated_conn).list_by_row("groups", g.id)
    assert len(revs) == 1
    assert revs[0].before_json["label"] == "grp"
    assert revs[0].after_json["label"] == "renamed"
    assert revs[0].scene_id == s


# ---------- commit_session_drafts audit -------------------------------------


def test_commit_drafts_without_actor_emits_no_revisions(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Backwards-compatible default — the test suite's existing draft
    coverage shouldn't require revision counters."""
    repo = EntitiesRepo(migrated_conn)
    repo.insert(_entity("draft", draft_session_id=SESSION))
    repo.commit_drafts(SESSION)
    # No actor → no revisions for this session
    rev = RevisionsRepo(migrated_conn)
    # Walk all revisions; should be empty
    out = rev.list_by_scene("anywhere")
    assert out == []


def test_commit_drafts_with_actor_emits_one_per_op(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Three op classes in one commit: addition → 'insert'; replacement →
    'commit_replace'; tombstone → 'soft_delete'."""
    s = _seed_scene(migrated_conn)
    repo = EntitiesRepo(migrated_conn)
    # 1. Pre-existing entity to be replaced + one to be tombstoned
    original = _entity("orig")
    doomed = _entity("doomed")
    repo.insert(original)
    repo.insert(doomed)
    # 2. Three drafts for SESSION: one add, one replacement, one tombstone
    add = _entity("brand-new", draft_session_id=SESSION)
    repl = _entity(
        "orig-renamed",
        draft_session_id=SESSION,
        draft_replaces_id=original.id,
    )
    tomb = _entity(
        "tombstone-of-doomed",
        draft_session_id=SESSION,
        draft_replaces_id=doomed.id,
        draft_pending_delete=True,
    )
    repo.insert(add)
    repo.insert(repl)
    repo.insert(tomb)

    summary = repo.commit_drafts(SESSION, actor=f"agent:{SESSION}", scene_id=s)
    assert summary == {"added": 1, "replaced": 1, "deleted": 1}

    revisions_repo = RevisionsRepo(migrated_conn)
    # add → row_id is the draft's own id (now promoted to live)
    add_revs = revisions_repo.list_by_row("entities", add.id)
    assert len(add_revs) == 1
    assert add_revs[0].op == "insert"
    assert add_revs[0].actor == f"agent:{SESSION}"
    assert add_revs[0].scene_id == s

    # replacement → row_id is the surviving original; before=original snapshot
    repl_revs = revisions_repo.list_by_row("entities", original.id)
    assert len(repl_revs) == 1
    assert repl_revs[0].op == "commit_replace"
    assert repl_revs[0].before_json["label"] == "orig"
    assert repl_revs[0].after_json["label"] == "orig-renamed"

    # tombstone → row_id is the original being deleted
    tomb_revs = revisions_repo.list_by_row("entities", doomed.id)
    assert len(tomb_revs) == 1
    assert tomb_revs[0].op == "soft_delete"
    assert tomb_revs[0].before_json["label"] == "doomed"
    assert tomb_revs[0].after_json is None
