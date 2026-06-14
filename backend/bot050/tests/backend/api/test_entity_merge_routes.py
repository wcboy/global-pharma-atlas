"""HTTP tests for the A2 retroactive merge endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _create(client: TestClient, label: str, actor_type: str = "patient") -> str:
    r = client.post(
        "/api/entities",
        json={"label": label, "actor_type": actor_type, "created_via": "manual"},
    )
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def test_get_merge_candidates_empty_returns_empty_list(client: TestClient) -> None:
    r = client.get("/api/entities/merge-candidates")
    assert r.status_code == 200
    assert r.json() == {"items": []}


def test_get_merge_candidates_groups_by_actor_type(client: TestClient) -> None:
    """Identical labels but different actor_types must NOT pair."""
    _create(client, "急诊科", actor_type="provider")
    _create(client, "急诊科", actor_type="patient")
    r = client.get("/api/entities/merge-candidates")
    assert r.status_code == 200
    assert r.json()["items"] == []


def test_get_merge_candidates_finds_pair_with_lowered_threshold(client: TestClient) -> None:
    """Default 92 won't fire on Chinese abbreviation pairs; threshold=80 will."""
    _create(client, "国家卫生健康委员会")
    _create(client, "国家卫健委员会")
    r = client.get("/api/entities/merge-candidates?threshold=80")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    pair = items[0]
    assert {pair["primary_label"], pair["secondary_label"]} == {
        "国家卫生健康委员会",
        "国家卫健委员会",
    }
    assert pair["score"] >= 80
    assert pair["actor_type"] == "patient"


def test_get_merge_candidates_route_does_not_collide_with_entity_id(client: TestClient) -> None:
    """Sanity: `/merge-candidates` must not be matched as `{entity_id}`."""
    _create(client, "甲")
    r = client.get("/api/entities/merge-candidates")
    # If the path collided, FastAPI would return 404 ENTITY_NOT_FOUND
    # (or a deeper 500 from the read_entity handler). 200 confirms the
    # dedicated route is winning.
    assert r.status_code == 200


def test_post_merge_happy_path_writes_and_returns_deltas(client: TestClient) -> None:
    primary = _create(client, "国家卫生健康委员会")
    secondary = _create(client, "国家卫健委员会")

    r = client.post(
        f"/api/entities/{primary}/merge/{secondary}",
        json={"dry_run": False},
    )
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["primary_id"] == primary
    assert body["secondary_id"] == secondary
    assert "国家卫健委员会" in body["added_aliases"]
    assert body["dry_run"] is False

    # Secondary tombstoned.
    r2 = client.get(f"/api/entities/{secondary}")
    assert r2.status_code == 404


def test_post_merge_dry_run_does_not_write(client: TestClient) -> None:
    primary = _create(client, "辉瑞")
    secondary = _create(client, "辉瑞中国")

    r = client.post(
        f"/api/entities/{primary}/merge/{secondary}",
        json={"dry_run": True},
    )
    assert r.status_code == 200, r.json()
    assert r.json()["dry_run"] is True

    # Secondary still alive.
    r2 = client.get(f"/api/entities/{secondary}")
    assert r2.status_code == 200


def test_post_merge_dry_run_default_false_when_body_omits_flag(client: TestClient) -> None:
    primary = _create(client, "甲")
    secondary = _create(client, "乙")

    r = client.post(f"/api/entities/{primary}/merge/{secondary}", json={})
    assert r.status_code == 200, r.json()
    assert r.json()["dry_run"] is False

    # Real write — secondary should be tombstoned.
    r2 = client.get(f"/api/entities/{secondary}")
    assert r2.status_code == 404


def test_post_merge_self_returns_400(client: TestClient) -> None:
    eid = _create(client, "甲")
    r = client.post(f"/api/entities/{eid}/merge/{eid}", json={"dry_run": False})
    assert r.status_code == 400, r.json()
    assert r.json()["error_code"] == "MERGE_SELF"


def test_post_merge_cross_actor_type_returns_400(client: TestClient) -> None:
    a = _create(client, "急诊科", actor_type="provider")
    b = _create(client, "急诊科", actor_type="patient")
    r = client.post(f"/api/entities/{a}/merge/{b}", json={"dry_run": False})
    assert r.status_code == 400, r.json()
    assert r.json()["error_code"] == "MERGE_ACTOR_TYPE_MISMATCH"


def test_post_merge_missing_primary_returns_404(client: TestClient) -> None:
    secondary = _create(client, "乙")
    r = client.post(
        f"/api/entities/ghost-primary/merge/{secondary}",
        json={"dry_run": False},
    )
    assert r.status_code == 404, r.json()
    assert r.json()["error_code"] == "ENTITY_NOT_FOUND"


def test_post_merge_missing_secondary_returns_404(client: TestClient) -> None:
    primary = _create(client, "甲")
    r = client.post(
        f"/api/entities/{primary}/merge/ghost-secondary",
        json={"dry_run": False},
    )
    assert r.status_code == 404, r.json()
    assert r.json()["error_code"] == "ENTITY_NOT_FOUND"


def test_post_merge_relations_redirected_counted(client: TestClient) -> None:
    """Insert a relation pointing at secondary, merge, confirm count + redirect."""
    primary = _create(client, "国家卫生健康委员会")
    secondary = _create(client, "国家卫健委员会")
    third = _create(client, "某医院", actor_type="provider")

    # Relation: secondary → third
    rel_resp = client.post(
        "/api/relations",
        json={
            "src_id": secondary,
            "dst_id": third,
            "scene_ids": [],
            "label": "rel",
            "interaction_type": "service_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    )
    assert rel_resp.status_code == 201, rel_resp.json()

    r = client.post(
        f"/api/entities/{primary}/merge/{secondary}",
        json={"dry_run": False},
    )
    assert r.status_code == 200, r.json()
    assert r.json()["relations_redirected"] == 1
