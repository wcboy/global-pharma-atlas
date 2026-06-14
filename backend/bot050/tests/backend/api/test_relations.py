"""Tests for /api/relations CRUD."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _entity(client: TestClient, label: str) -> str:
    eid: str = client.post(
        "/api/entities",
        json={"label": label, "actor_type": "other", "created_via": "manual"},
    ).json()["id"]
    return eid


def _scene(client: TestClient, name: str = "S") -> str:
    sid: str = client.post("/api/scenes", json={"name": name}).json()["id"]
    return sid


def test_post_relation_creates_201(client: TestClient) -> None:
    a = _entity(client, "A")
    b = _entity(client, "B")
    sid = _scene(client)
    r = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "缴费",
            "interaction_type": "money_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["src_id"] == a and body["dst_id"] == b
    assert body["interaction_type"] == "money_flow"


def test_post_relation_rejects_source_refs_input(client: TestClient) -> None:
    a = _entity(client, "A")
    b = _entity(client, "B")
    r = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "label": "缴费",
            "interaction_type": "money_flow",
            "direction": "directed",
            "source_refs": ["legacy-doc"],
            "created_via": "manual",
        },
    )
    assert r.status_code == 422


def test_post_relation_unknown_endpoint_404(client: TestClient) -> None:
    a = _entity(client, "A")
    r = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": "ghost",
            "label": "x",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTITY_NOT_FOUND"


def test_list_relations_filtered_by_scene(client: TestClient) -> None:
    a = _entity(client, "A")
    b = _entity(client, "B")
    s1 = _scene(client, "S1")
    s2 = _scene(client, "S2")
    r1 = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [s1],
            "label": "in1",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    r2 = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [s2],
            "label": "in2",
            "interaction_type": "service_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    listed = client.get(f"/api/relations?scene_id={s1}").json()["items"]
    ids = {x["id"] for x in listed}
    assert ids == {r1}
    assert r2 not in ids


def test_patch_relation_updates_label(client: TestClient) -> None:
    a = _entity(client, "A")
    b = _entity(client, "B")
    sid = _scene(client)
    rid = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "old",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    r = client.patch(f"/api/relations/{rid}", json={"label": "new"})
    assert r.status_code == 200
    assert r.json()["label"] == "new"


def test_delete_relation_soft_deletes(client: TestClient) -> None:
    a = _entity(client, "A")
    b = _entity(client, "B")
    sid = _scene(client)
    rid = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "scene_ids": [sid],
            "label": "x",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    assert client.delete(f"/api/relations/{rid}").status_code == 204
    listed = client.get(f"/api/relations?scene_id={sid}").json()["items"]
    assert all(x["id"] != rid for x in listed)


def test_delete_unknown_relation_404(client: TestClient) -> None:
    r = client.delete("/api/relations/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "RELATION_NOT_FOUND"
