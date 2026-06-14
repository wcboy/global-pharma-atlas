"""Tests for /api/revisions read endpoints (Phase C Slice F.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _scene(client: TestClient, name: str = "S") -> str:
    return client.post("/api/scenes", json={"name": name}).json()["id"]


def _entity(client: TestClient, label: str) -> str:
    return client.post(
        "/api/entities",
        json={"label": label, "actor_type": "other", "created_via": "manual"},
    ).json()["id"]


def test_list_by_scene_returns_recent_revisions_newest_first(
    client: TestClient,
) -> None:
    """Scene-mode: any write whose revision is tagged with this scene
    surfaces in the timeline, newest first."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    # Create a relation in this scene → relation revision tagged sid
    rel_id = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "rel",
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    # Edit the relation
    client.patch(f"/api/relations/{rel_id}", json={"label": "rel-2"})

    r = client.get(f"/api/revisions?scene_id={sid}")
    assert r.status_code == 200, r.json()
    body = r.json()
    items = body["items"]
    assert len(items) >= 2
    # Newest first
    ts_list = [it["recorded_at"] for it in items]
    assert ts_list == sorted(ts_list, reverse=True)
    # The 'update' op should be the most recent
    assert items[0]["op"] == "update"
    assert items[0]["actor"] == "user"


def test_list_by_row_returns_full_history(client: TestClient) -> None:
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    rel_id = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "rel",
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    client.patch(f"/api/relations/{rel_id}", json={"label": "rel-2"})
    client.delete(f"/api/relations/{rel_id}")

    r = client.get(f"/api/revisions?table_name=relations&row_id={rel_id}")
    assert r.status_code == 200
    items = r.json()["items"]
    ops = [it["op"] for it in items]
    # Newest first: soft_delete → update → insert
    assert ops == ["soft_delete", "update", "insert"]


def test_scene_and_row_params_are_mutually_exclusive(client: TestClient) -> None:
    sid = _scene(client)
    r = client.get(f"/api/revisions?scene_id={sid}&table_name=entities&row_id=anything")
    assert r.status_code == 400
    assert r.json()["error_code"] == "VALIDATION_ERROR"


def test_missing_query_params_rejected(client: TestClient) -> None:
    r = client.get("/api/revisions")
    assert r.status_code == 400
    assert r.json()["error_code"] == "VALIDATION_ERROR"


def test_recorded_at_is_serialized_as_utc_iso_with_z(
    client: TestClient,
) -> None:
    """DuckDB returns naive datetimes for `recorded_at`, but the API must
    tag them as UTC so the browser's `new Date(iso)` parses them as UTC
    rather than the user's local timezone (the right-sidebar timeline's
    relative-time display went stale by the local-vs-UTC offset before
    this fix)."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "rel",
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    )
    items = client.get(f"/api/revisions?scene_id={sid}").json()["items"]
    assert items, "expected at least one revision tagged to this scene"
    ts = items[0]["recorded_at"]
    assert ts.endswith("Z") or ts.endswith("+00:00"), (
        f"recorded_at must be UTC-tagged ISO string, got {ts!r}"
    )


def test_limit_caps_results(client: TestClient) -> None:
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    for i in range(5):
        rel_id = client.post(
            "/api/relations",
            json={
                "src_id": a,
                "dst_id": b,
                "scene_ids": [sid],
                "label": f"r{i}",
                "interaction_type": "money_flow",
                "direction": "directed",
                "created_via": "manual",
            },
        ).json()["id"]
        client.patch(f"/api/relations/{rel_id}", json={"label": f"r{i}-v2"})
    r = client.get(f"/api/revisions?scene_id={sid}&limit=3")
    assert r.status_code == 200
    assert len(r.json()["items"]) == 3


# ---------------------------------------------------------------------------
# /api/commits — unified commit-style timeline (Phase 1).
# ---------------------------------------------------------------------------


def test_commits_endpoint_manual_edits_allocate_commit_rows(
    client: TestClient,
) -> None:
    """Phase 2A: each manual single-row write (POST/PATCH on
    entities/relations/groups) allocates a Commit(source='manual_edit')
    row before mutating, so they surface as their own row in the
    unified timeline — never as 'synthetic_orphan'.

    (Pre-Phase-2A, manual edits left commit_id=NULL on the revision
    and the /api/commits endpoint synthesised an orphan entry per
    revision. That synthetic path is still in the endpoint code as a
    safety net for legacy un-tagged revisions but should not fire for
    fresh writes.)
    """
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    rel_id = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "rel",
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    client.patch(f"/api/relations/{rel_id}", json={"label": "rel-2"})

    r = client.get(f"/api/commits?scene_id={sid}")
    assert r.status_code == 200, r.json()
    items = r.json()["items"]
    # Two events: insert + update — each gets its own manual_edit commit.
    manual = [it for it in items if it["source"] == "manual_edit"]
    assert len(manual) >= 2
    # Each manual_edit commit binds exactly its single revision.
    assert all(it["revision_count"] == 1 for it in manual)
    # No orphan rows for these fresh writes.
    assert all(it["source"] != "synthetic_orphan" for it in items)
    # Newest first.
    ts_list = [it["recorded_at"] for it in items]
    assert ts_list == sorted(ts_list, reverse=True)


def test_commits_endpoint_groups_agent_batch_under_one_commit(
    client: TestClient, db_path: object
) -> None:
    """An agent commit_drafts batch produces ONE commit row in /api/commits
    even when it touches multiple draft rows across tables."""
    # Inline import to avoid pulling agent test helpers into the module
    # top-level (circulars between agent + revision test suites).
    from tests.backend.api.test_agent_routes import (
        _populate_drafts_via_tools,
        _seed_scene_with_two_entities,
    )

    scene_id, session_id, a_id, _b_id = _seed_scene_with_two_entities(client)
    _populate_drafts_via_tools(db_path, scene_id, session_id, a_id)
    r = client.post(f"/api/agent/sessions/{session_id}/commit")
    assert r.status_code == 200

    items = client.get(f"/api/commits?scene_id={scene_id}").json()["items"]
    real = [it for it in items if it["source"] == "agent_commit"]
    assert len(real) == 1, f"expected exactly one agent commit, got {real}"
    batch = real[0]
    assert batch["actor"] == f"agent:{session_id}"
    # Every revision in this batch carries the same commit_id back-ref.
    assert all(rev["commit_id"] == batch["id"] for rev in batch["revisions"])
    # 2 pure-adds + 1 commit_replace + 1 relation insert == 4 revisions
    # for entities/relations (issues/solutions still untracked in audit).
    assert batch["revision_count"] == 4


def test_entity_delete_cascade_groups_relation_revisions_under_one_commit(
    client: TestClient,
) -> None:
    """Phase 2A: deleting an entity cascades to its relations. All
    revisions (entity soft_delete + N relation soft_deletes) must share
    the same commit_id so a future rollback can undo the cascade
    atomically."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    c = _entity(client, "C")
    # Two relations with `a` as src — both should cascade-delete.
    for dst in (b, c):
        client.post(
            "/api/relations",
            json={
                "src_id": a,
                "dst_id": dst,
                "scene_ids": [sid],
                "label": "rel",
                "interaction_type": "money_flow",
                "direction": "directed",
                "created_via": "manual",
            },
        )
    # DELETE the entity → cascade soft-deletes both relations.
    r = client.delete(f"/api/entities/{a}")
    assert r.status_code == 204

    # The cascade's revisions should share one commit row.
    rows = client.get(f"/api/revisions?table_name=entities&row_id={a}").json()["items"]
    delete_revs = [r for r in rows if r["op"] == "soft_delete"]
    assert len(delete_revs) == 1, delete_revs
    cid = delete_revs[0]["commit_id"]
    assert cid is not None, "manual delete should allocate a commit"
    # Both relation cascades carry the same commit_id.
    rel_revs = client.get(f"/api/revisions?scene_id={sid}").json()["items"]
    cascade = [r for r in rel_revs if r["table_name"] == "relations" and r["op"] == "soft_delete"]
    assert len(cascade) == 2
    assert all(r["commit_id"] == cid for r in cascade)


def test_scene_delete_cascade_groups_revisions_under_one_commit(
    client: TestClient,
) -> None:
    """Phase 2A: scene delete cascades through relations + groups.
    All cascade revisions for that scene share one commit_id."""
    sid = _scene(client, name="cascade-test")
    a = _entity(client, "A")
    b = _entity(client, "B")
    client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "rel",
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    )
    client.post(
        "/api/groups",
        json={
            "label": "g",
            "scene_ids": [sid],
            "member_node_ids": [a, b],
            "created_via": "manual",
            "semantic_type": "ad_hoc",
        },
    )
    # Capture commit count before scene delete.
    pre = {it["id"] for it in client.get(f"/api/commits?scene_id={sid}").json()["items"]}

    r = client.delete(f"/api/scenes/{sid}")
    assert r.status_code == 204

    # The scene-delete cascade landed under exactly one new commit.
    # /api/commits filters by scene; the cascade commit is tagged with the
    # deleted scene_id, so we must hit /api/revisions to find it.
    rev_rows = client.get(f"/api/revisions?scene_id={sid}").json()["items"]
    cascade_cids = {
        r["commit_id"] for r in rev_rows if r["actor"] == "user" and r["op"] == "soft_delete"
    }
    cascade_cids.discard(None)
    new_cids = cascade_cids - pre
    assert len(new_cids) == 1, f"expected one new commit for the cascade, got {new_cids}"
