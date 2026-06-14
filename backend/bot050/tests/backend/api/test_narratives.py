"""Tests for /api/narratives — POST goes through NarrativeService dedup."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _entity(client: TestClient) -> str:
    return client.post(
        "/api/entities",
        json={"label": "甲", "actor_type": "other", "created_via": "manual"},
    ).json()["id"]


def test_post_narrative_creates_201(client: TestClient) -> None:
    eid = _entity(client)
    r = client.post(
        "/api/narratives",
        json={
            "parent_type": "entity",
            "parent_id": eid,
            "scene_id": None,
            "text": "一段叙述",
        },
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["text"] == "一段叙述"
    assert body["content_hash"] is not None


def test_post_narrative_dedups(client: TestClient) -> None:
    eid = _entity(client)
    payload = {
        "parent_type": "entity",
        "parent_id": eid,
        "scene_id": None,
        "text": "重复叙述",
    }
    n1 = client.post("/api/narratives", json=payload).json()
    n2 = client.post("/api/narratives", json=payload).json()
    assert n1["id"] == n2["id"]


def test_post_narrative_unknown_parent_404(client: TestClient) -> None:
    r = client.post(
        "/api/narratives",
        json={
            "parent_type": "entity",
            "parent_id": "ghost",
            "scene_id": None,
            "text": "x",
        },
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "PARENT_NOT_FOUND"


def test_list_narratives_by_parent(client: TestClient) -> None:
    eid = _entity(client)
    client.post(
        "/api/narratives",
        json={
            "parent_type": "entity",
            "parent_id": eid,
            "scene_id": None,
            "text": "A",
        },
    )
    client.post(
        "/api/narratives",
        json={
            "parent_type": "entity",
            "parent_id": eid,
            "scene_id": None,
            "text": "B",
        },
    )
    r = client.get(f"/api/narratives?parent_type=entity&parent_id={eid}")
    assert r.status_code == 200
    assert r.json()["total"] == 2


def test_delete_narrative_soft_deletes(client: TestClient) -> None:
    eid = _entity(client)
    nid = client.post(
        "/api/narratives",
        json={
            "parent_type": "entity",
            "parent_id": eid,
            "scene_id": None,
            "text": "del-me",
        },
    ).json()["id"]
    assert client.delete(f"/api/narratives/{nid}").status_code == 204
    r = client.get(f"/api/narratives?parent_type=entity&parent_id={eid}")
    assert all(n["id"] != nid for n in r.json()["items"])


def test_delete_unknown_narrative_404(client: TestClient) -> None:
    r = client.delete("/api/narratives/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "NARRATIVE_NOT_FOUND"
