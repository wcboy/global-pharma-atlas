"""/api/scenes/{id}/memory routes — Phase C Slice C.5."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


_scene_counter = [0]


def _scene(client: TestClient) -> str:
    _scene_counter[0] += 1
    sid: str = client.post("/api/scenes", json={"name": f"memory-test-{_scene_counter[0]}"}).json()[
        "id"
    ]
    return sid


def test_list_returns_empty_envelope_for_new_scene(client: TestClient) -> None:
    sid = _scene(client)
    r = client.get(f"/api/scenes/{sid}/memory")
    assert r.status_code == 200
    body = r.json()
    assert body == {"items": [], "total": 0}


def test_create_persists_scene_scoped_row(client: TestClient) -> None:
    sid = _scene(client)
    r = client.post(
        f"/api/scenes/{sid}/memory",
        json={"text": "把具体公司归到大颗粒度", "kind": "rule"},
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["scene_id"] == sid
    assert body["scope"] == "scene"
    assert body["kind"] == "rule"
    assert body["text"] == "把具体公司归到大颗粒度"

    listed = client.get(f"/api/scenes/{sid}/memory").json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == body["id"]


def test_create_defaults_kind_to_rule(client: TestClient) -> None:
    sid = _scene(client)
    body = client.post(f"/api/scenes/{sid}/memory", json={"text": "x"}).json()
    assert body["kind"] == "rule"


def test_delete_returns_204_and_hides_from_list(client: TestClient) -> None:
    sid = _scene(client)
    mid = client.post(f"/api/scenes/{sid}/memory", json={"text": "rule"}).json()["id"]

    r = client.delete(f"/api/scenes/{sid}/memory/{mid}")
    assert r.status_code == 204

    listed = client.get(f"/api/scenes/{sid}/memory").json()
    assert listed["total"] == 0


def test_delete_unknown_memory_returns_404(client: TestClient) -> None:
    sid = _scene(client)
    r = client.delete(f"/api/scenes/{sid}/memory/missing")
    assert r.status_code == 404


def test_delete_other_scenes_memory_returns_404(client: TestClient) -> None:
    sid_a = _scene(client)
    sid_b = _scene(client)
    mid = client.post(f"/api/scenes/{sid_b}/memory", json={"text": "b's rule"}).json()["id"]

    r = client.delete(f"/api/scenes/{sid_a}/memory/{mid}")
    assert r.status_code == 404


def test_create_rejects_blank_text(client: TestClient) -> None:
    sid = _scene(client)
    r = client.post(f"/api/scenes/{sid}/memory", json={"text": ""})
    assert r.status_code == 422


def test_create_rejects_unknown_kind(client: TestClient) -> None:
    sid = _scene(client)
    r = client.post(f"/api/scenes/{sid}/memory", json={"text": "x", "kind": "weird"})
    assert r.status_code == 422


def test_routes_404_when_scene_missing(client: TestClient) -> None:
    r = client.get("/api/scenes/no-such-scene/memory")
    assert r.status_code == 404


def test_new_scene_forks_global_rules(client: TestClient) -> None:
    """Slice C.6 — creating a scene snapshot-forks every active
    scope='global' row into the new scene."""
    # Seed a global rule directly via the test client's DB. We don't
    # expose a global-mgmt API in MVP, so reach into the app's conn.
    from datetime import UTC, datetime

    from bot050.persistence.ids import new_id
    from bot050.persistence.models import SceneMemory
    from bot050.persistence.repositories.scene_memory import SceneMemoryRepo

    app = client.app
    conn = app.state.db
    ts = datetime.now(tz=UTC)
    SceneMemoryRepo(conn).insert(
        SceneMemory(
            id=new_id(),
            scope="global",
            scene_id=None,
            kind="rule",
            text="把具体公司归到大颗粒度角色",
            created_at=ts,
            updated_at=ts,
        )
    )

    sid = _scene(client)
    listed = client.get(f"/api/scenes/{sid}/memory").json()
    assert listed["total"] == 1
    forked = listed["items"][0]
    assert forked["scope"] == "scene"
    assert forked["scene_id"] == sid
    assert forked["text"] == "把具体公司归到大颗粒度角色"


def test_global_rule_changes_do_not_retroactively_apply(
    client: TestClient,
) -> None:
    """Snapshot-fork semantics — a global rule added AFTER the scene
    exists must NOT appear in that scene (only forked at fork time)."""
    from datetime import UTC, datetime

    from bot050.persistence.ids import new_id
    from bot050.persistence.models import SceneMemory
    from bot050.persistence.repositories.scene_memory import SceneMemoryRepo

    sid = _scene(client)
    ts = datetime.now(tz=UTC)
    SceneMemoryRepo(client.app.state.db).insert(
        SceneMemory(
            id=new_id(),
            scope="global",
            scene_id=None,
            kind="rule",
            text="late global rule",
            created_at=ts,
            updated_at=ts,
        )
    )

    listed = client.get(f"/api/scenes/{sid}/memory").json()
    assert listed["total"] == 0
