"""Phase 2B — POST /api/commits/{id}/restore (reset-to-commit rollback)."""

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


def _relation(client: TestClient, sid: str, src: str, dst: str, label: str) -> str:
    return client.post(
        "/api/relations",
        json={
            "src_id": src,
            "dst_id": dst,
            "scene_ids": [sid],
            "label": label,
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]


def _scene_commits(client: TestClient, sid: str) -> list[dict]:
    return client.get(f"/api/commits?scene_id={sid}").json()["items"]


# ---------------------------------------------------------------------------


def test_restore_unknown_commit_returns_404(client: TestClient) -> None:
    r = client.post("/api/commits/ghost/restore")
    assert r.status_code == 404
    assert r.json()["error_code"] == "COMMIT_NOT_FOUND"


def test_restore_undoes_relation_insert(client: TestClient) -> None:
    """Inserting a relation, then restoring to a checkpoint commit
    BEFORE the insert, should soft-delete the relation."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    # Checkpoint: create one relation; this commit is what we'll roll back to.
    rel_keep = _relation(client, sid, a, b, "keep")
    items_before = _scene_commits(client, sid)
    target_commit = items_before[0]  # newest = the keep relation
    # Now make a new mutation we want to undo.
    rel_undo = _relation(client, sid, a, b, "undo-me")

    # Sanity: both are alive.
    rels_alive = client.get(f"/api/relations?scene_id={sid}").json()["items"]
    assert {r["id"] for r in rels_alive} == {rel_keep, rel_undo}

    # Roll back to the checkpoint.
    r = client.post(f"/api/commits/{target_commit['id']}/restore")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["target_commit_id"] == target_commit["id"]
    assert body["reverted_count"] >= 1

    # The undo-me relation is gone, the keep relation stays.
    rels_after = client.get(f"/api/relations?scene_id={sid}").json()["items"]
    assert {r["id"] for r in rels_after} == {rel_keep}


def test_restore_undoes_relation_update(client: TestClient) -> None:
    """Renaming a relation and then restoring to before the rename
    should put the original label back."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    rel_id = _relation(client, sid, a, b, "v1")
    target_commit = _scene_commits(client, sid)[0]
    # Edit the relation.
    client.patch(f"/api/relations/{rel_id}", json={"label": "v2"})

    # Roll back.
    r = client.post(f"/api/commits/{target_commit['id']}/restore")
    assert r.status_code == 200, r.text

    rel = client.get(f"/api/relations?scene_id={sid}").json()["items"][0]
    assert rel["label"] == "v1"


def test_restore_undoes_relation_delete(client: TestClient) -> None:
    """Soft-deleting a relation, then restoring to before, should
    bring the relation back alive."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    rel_id = _relation(client, sid, a, b, "alive")
    target_commit = _scene_commits(client, sid)[0]
    client.delete(f"/api/relations/{rel_id}")
    # Confirm gone.
    rels = client.get(f"/api/relations?scene_id={sid}").json()["items"]
    assert rel_id not in {r["id"] for r in rels}

    r = client.post(f"/api/commits/{target_commit['id']}/restore")
    assert r.status_code == 200, r.text

    rels = client.get(f"/api/relations?scene_id={sid}").json()["items"]
    assert rel_id in {r["id"] for r in rels}, "soft-deleted relation should be restored"


def test_restore_writes_its_own_commit(client: TestClient) -> None:
    """A rollback emits a system_restore Commit so the timeline
    accumulates instead of rewriting history."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    _relation(client, sid, a, b, "keep")
    target_commit = _scene_commits(client, sid)[0]
    _relation(client, sid, a, b, "undo")

    r = client.post(f"/api/commits/{target_commit['id']}/restore")
    assert r.status_code == 200
    new_commit_id = r.json()["commit_id"]

    items = _scene_commits(client, sid)
    matching = [c for c in items if c["id"] == new_commit_id]
    assert len(matching) == 1
    rolled = matching[0]
    assert rolled["source"] == "system_restore"
    assert rolled["actor"] == f"system:restore:{target_commit['id']}"


def test_restore_skips_revisions_from_other_scenes(client: TestClient) -> None:
    """Two scenes are edited in parallel; rolling back scene A must NOT
    touch rows in scene B."""
    sid_a = _scene(client, name="A")
    sid_b = _scene(client, name="B")
    a1 = _entity(client, "a1")
    a2 = _entity(client, "a2")
    b1 = _entity(client, "b1")
    b2 = _entity(client, "b2")

    rel_a_keep = _relation(client, sid_a, a1, a2, "A-keep")
    target = _scene_commits(client, sid_a)[0]

    _relation(client, sid_a, a1, a2, "A-undo")
    rel_b_keep = _relation(client, sid_b, b1, b2, "B-survives")

    r = client.post(f"/api/commits/{target['id']}/restore")
    assert r.status_code == 200

    # Scene A: rel_a_undo gone, rel_a_keep survives.
    a_alive = {r["id"] for r in client.get(f"/api/relations?scene_id={sid_a}").json()["items"]}
    assert a_alive == {rel_a_keep}
    # Scene B: untouched.
    b_alive = {r["id"] for r in client.get(f"/api/relations?scene_id={sid_b}").json()["items"]}
    assert b_alive == {rel_b_keep}


def test_restore_is_re_runnable_without_loop(client: TestClient) -> None:
    """Rolling back a second time after no intervening edits is a no-op
    on the data side (count of reverted == 0)."""
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    _relation(client, sid, a, b, "keep")
    target = _scene_commits(client, sid)[0]
    _relation(client, sid, a, b, "undo")

    r1 = client.post(f"/api/commits/{target['id']}/restore")
    assert r1.status_code == 200
    assert r1.json()["reverted_count"] >= 1

    # Second call: nothing to revert (the system_restore actor's revisions
    # are filtered out, and the manual_edit revisions are now older).
    r2 = client.post(f"/api/commits/{target['id']}/restore")
    assert r2.status_code == 200
    assert r2.json()["reverted_count"] == 0
