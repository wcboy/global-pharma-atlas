"""Tests for /api/groups CRUD."""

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


def test_post_group_creates_201(client: TestClient) -> None:
    sid = _scene(client)
    a = _entity(client, "A")
    b = _entity(client, "B")
    r = client.post(
        "/api/groups",
        json={
            "label": "支付侧",
            "member_node_ids": [a, b],
            "scene_ids": [sid],
            "semantic_type": "process",
            "created_via": "manual",
        },
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["semantic_type"] == "process"
    assert set(body["member_node_ids"]) == {a, b}


def test_list_groups_filtered_by_scene(client: TestClient) -> None:
    s1 = _scene(client, "S1")
    s2 = _scene(client, "S2")
    a = _entity(client, "A")
    g1 = client.post(
        "/api/groups",
        json={
            "label": "G1",
            "member_node_ids": [a],
            "scene_ids": [s1],
            "semantic_type": "process",
            "created_via": "manual",
        },
    ).json()["id"]
    g2 = client.post(
        "/api/groups",
        json={
            "label": "G2",
            "member_node_ids": [a],
            "scene_ids": [s2],
            "semantic_type": "informal",
            "created_via": "manual",
        },
    ).json()["id"]
    body = client.get(f"/api/groups?scene_id={s1}").json()
    ids = {g["id"] for g in body["items"]}
    assert ids == {g1}
    assert g2 not in ids


def test_patch_group_updates_label(client: TestClient) -> None:
    sid = _scene(client)
    a = _entity(client, "A")
    gid = client.post(
        "/api/groups",
        json={
            "label": "old",
            "member_node_ids": [a],
            "scene_ids": [sid],
            "semantic_type": "process",
            "created_via": "manual",
        },
    ).json()["id"]
    r = client.patch(f"/api/groups/{gid}", json={"label": "new"})
    assert r.status_code == 200
    assert r.json()["label"] == "new"


def test_delete_group_soft_deletes(client: TestClient) -> None:
    sid = _scene(client)
    a = _entity(client, "A")
    gid = client.post(
        "/api/groups",
        json={
            "label": "x",
            "member_node_ids": [a],
            "scene_ids": [sid],
            "semantic_type": "process",
            "created_via": "manual",
        },
    ).json()["id"]
    assert client.delete(f"/api/groups/{gid}").status_code == 204
    body = client.get(f"/api/groups?scene_id={sid}").json()
    assert all(g["id"] != gid for g in body["items"])


def test_delete_unknown_group_404(client: TestClient) -> None:
    r = client.delete("/api/groups/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "GROUP_NOT_FOUND"


def test_patch_group_updates_semantic_type_and_attributes_and_tags(
    client: TestClient,
) -> None:
    sid = _scene(client)
    a = _entity(client, "A")
    gid = client.post(
        "/api/groups",
        json={
            "label": "g",
            "member_node_ids": [a],
            "scene_ids": [sid],
            "semantic_type": "process",
            "created_via": "manual",
        },
    ).json()["id"]
    r = client.patch(
        f"/api/groups/{gid}",
        json={
            "semantic_type": "geographic",
            "attributes": {"region": "east"},
            "tags": ["coastal"],
        },
    )
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["semantic_type"] == "geographic"
    assert body["attributes"] == {"region": "east"}
    assert body["tags"] == ["coastal"]
