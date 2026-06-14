"""Tests for /api/entities CRUD."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _create(client: TestClient, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "label": "甲",
        "actor_type": "patient",
        "created_via": "manual",
    }
    payload.update(overrides)
    r = client.post("/api/entities", json=payload)
    assert r.status_code == 201, r.json()
    body: dict[str, object] = r.json()
    return body


def test_post_entity_creates_201(client: TestClient) -> None:
    e = _create(client)
    assert "id" in e
    assert e["label"] == "甲"


def test_post_entity_rejects_unknown_actor_type(client: TestClient) -> None:
    r = client.post(
        "/api/entities",
        json={"label": "x", "actor_type": "alien", "created_via": "manual"},
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "ACTOR_TYPE_NOT_FOUND"


def test_list_entities_returns_alive(client: TestClient) -> None:
    _create(client, label="A")
    _create(client, label="B")
    r = client.get("/api/entities")
    assert r.status_code == 200
    body = r.json()
    labels = {x["label"] for x in body["items"]}
    assert {"A", "B"} <= labels


def test_list_entities_filters_by_scene(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    a = _create(client, label="A")["id"]
    b = _create(client, label="B")["id"]
    # only A is in the scene via a relation
    client.post(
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
    )
    r = client.get(f"/api/entities?scene_id={sid}")
    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["items"]}
    assert ids == {a, b}


def test_list_entities_rejects_unknown_or_deleted_scene(client: TestClient) -> None:
    r = client.get("/api/entities?scene_id=ghost-scene-id")
    assert r.status_code == 404
    assert r.json()["error_code"] == "SCENE_NOT_FOUND"

    sid = client.post("/api/scenes", json={"name": "to-delete"}).json()["id"]
    assert client.delete(f"/api/scenes/{sid}").status_code == 204
    r2 = client.get(f"/api/entities?scene_id={sid}")
    assert r2.status_code == 404
    assert r2.json()["error_code"] == "SCENE_NOT_FOUND"


def test_list_entities_includes_issue_anchored_entities(client: TestClient) -> None:
    """Anchored entities must appear in the scene-filtered list even when the
    entity has no in-scene relation; otherwise the UI falls back to displaying
    `id.slice(0, 8)` (e.g. `01KQ7NAF`) instead of the entity label."""
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    orphan = _create(client, label="孤立实体")["id"]
    iid = client.post(
        "/api/issues",
        json={
            "scene_id": sid,
            "label": "由孤立实体引发的问题",
            "severity": "high",
            "anchored_entity_ids": [orphan],
        },
    ).json()["id"]
    assert iid

    r = client.get(f"/api/entities?scene_id={sid}")
    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["items"]}
    assert orphan in ids


def test_list_entities_excludes_postprocess_category_parents(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    child = _create(client, label="四川省医保局", actor_type="government")["id"]
    other = _create(client, label="口腔医疗机构", actor_type="provider")["id"]
    parent = _create(
        client,
        label="政府监管",
        actor_type="government",
        sub_entity_ids=[child],
        attributes={"postprocess_scene_ids": [sid], "postprocess_role": "category_parent"},
    )["id"]
    client.post(
        "/api/relations",
        json={
            "src_id": child,
            "dst_id": other,
            "scene_ids": [sid],
            "label": "执行监管",
            "interaction_type": "policy_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    )

    r = client.get(f"/api/entities?scene_id={sid}")

    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["items"]}
    assert {child, other} <= ids
    assert parent not in ids


def test_list_entities_does_not_expand_postprocess_category_children_without_relations(
    client: TestClient,
) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    child_with_relation = _create(client, label="四川省医保局", actor_type="government")["id"]
    child_without_relation = _create(client, label="成都市医保局", actor_type="government")["id"]
    other_scene_child = _create(client, label="上海市医保局", actor_type="government")["id"]
    other = _create(client, label="口腔医疗机构", actor_type="provider")["id"]
    parent = _create(
        client,
        label="政府监管",
        actor_type="government",
        sub_entity_ids=[child_with_relation, child_without_relation, other_scene_child],
        attributes={
            "postprocess_scene_ids": [sid],
            "postprocess_role": "category_parent",
            "postprocess_child_ids_by_scene": {
                sid: [child_with_relation, child_without_relation],
                "other_scene": [other_scene_child],
            },
        },
    )["id"]
    client.post(
        "/api/relations",
        json={
            "src_id": child_with_relation,
            "dst_id": other,
            "scene_ids": [sid],
            "label": "执行监管",
            "interaction_type": "policy_flow",
            "direction": "directed",
            "created_via": "manual",
        },
    )

    r = client.get(f"/api/entities?scene_id={sid}")

    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["items"]}
    assert {child_with_relation, other} <= ids
    assert parent not in ids
    assert child_without_relation not in ids
    assert other_scene_child not in ids


def test_get_entity_includes_narrative_count_zero(client: TestClient) -> None:
    eid = _create(client)["id"]
    r = client.get(f"/api/entities/{eid}")
    assert r.status_code == 200
    body = r.json()
    assert body["narrative_count"] == 0


def test_get_unknown_entity_404(client: TestClient) -> None:
    r = client.get("/api/entities/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTITY_NOT_FOUND"


def test_patch_entity_updates_label(client: TestClient) -> None:
    eid = _create(client, label="old")["id"]
    r = client.patch(f"/api/entities/{eid}", json={"label": "new"})
    assert r.status_code == 200
    assert r.json()["label"] == "new"


# ---------- Slice N: secondary_actor_types ------------------------------------


def test_post_entity_accepts_secondary_actor_types(client: TestClient) -> None:
    """患者组织 = primary association + secondary [patient]."""
    e = _create(
        client,
        label="患者组织",
        actor_type="association",
        secondary_actor_types=["patient"],
    )
    assert e["actor_type"] == "association"
    assert e["secondary_actor_types"] == ["patient"]


def test_post_entity_dedupes_secondary_against_primary(client: TestClient) -> None:
    """Primary leaking into secondaries is silently dropped — keeps the
    list clean without forcing the caller to filter."""
    e = _create(
        client,
        label="X",
        actor_type="association",
        secondary_actor_types=["association", "patient", "association"],
    )
    assert e["secondary_actor_types"] == ["patient"]


def test_post_entity_rejects_unknown_secondary(client: TestClient) -> None:
    r = client.post(
        "/api/entities",
        json={
            "label": "X",
            "actor_type": "association",
            "secondary_actor_types": ["alien"],
            "created_via": "manual",
        },
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "ACTOR_TYPE_NOT_FOUND"


def test_patch_entity_updates_secondary_actor_types(client: TestClient) -> None:
    eid = _create(client, label="X", actor_type="association")["id"]
    r = client.patch(
        f"/api/entities/{eid}",
        json={"secondary_actor_types": ["patient"]},
    )
    assert r.status_code == 200
    assert r.json()["secondary_actor_types"] == ["patient"]
    # Empty list clears them.
    r = client.patch(f"/api/entities/{eid}", json={"secondary_actor_types": []})
    assert r.status_code == 200
    assert r.json()["secondary_actor_types"] == []


def test_patch_entity_validates_secondary_against_in_flight_primary(
    client: TestClient,
) -> None:
    """Flipping primary + secondaries together: if the new primary equals
    one of the new secondaries, that secondary is dropped (dedupe wins
    over the patch)."""
    eid = _create(client, label="X", actor_type="association")["id"]
    r = client.patch(
        f"/api/entities/{eid}",
        json={
            "actor_type": "patient",
            "secondary_actor_types": ["patient", "association"],
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["actor_type"] == "patient"
    assert body["secondary_actor_types"] == ["association"]


# ---------- NodeKind refactor: combo validation ------------------------------


def test_post_entity_defaults_node_kind_to_actor(client: TestClient) -> None:
    e = _create(client, label="A")
    assert e["node_kind"] == "actor"


def test_post_entity_rejects_actor_kind_with_legacy_actor_type(client: TestClient) -> None:
    r = client.post(
        "/api/entities",
        json={
            "label": "x",
            "node_kind": "actor",
            "actor_type": "instrument",  # legacy, not allowed under actor kind
            "created_via": "manual",
        },
    )
    assert r.status_code == 400, r.json()


def test_post_entity_accepts_instrument_kind_with_other_actor_type(
    client: TestClient,
) -> None:
    e = _create(
        client,
        label="惠民保",
        node_kind="instrument",
        actor_type="other",
    )
    assert e["node_kind"] == "instrument"
    assert e["actor_type"] == "other"


def test_post_entity_rejects_non_actor_kind_with_non_other_actor_type(
    client: TestClient,
) -> None:
    r = client.post(
        "/api/entities",
        json={
            "label": "x",
            "node_kind": "platform",
            "actor_type": "provider",
            "created_via": "manual",
        },
    )
    assert r.status_code == 400, r.json()


def test_patch_entity_validates_combo_on_kind_flip(client: TestClient) -> None:
    eid = _create(client, label="A", actor_type="provider")["id"]
    # Flipping just node_kind without changing actor_type makes the combo invalid
    r = client.patch(f"/api/entities/{eid}", json={"node_kind": "instrument"})
    assert r.status_code == 400, r.json()


def test_patch_entity_accepts_combo_flip_to_instrument(client: TestClient) -> None:
    eid = _create(client, label="A", actor_type="provider")["id"]
    r = client.patch(
        f"/api/entities/{eid}",
        json={"node_kind": "instrument", "actor_type": "other"},
    )
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["node_kind"] == "instrument"
    assert body["actor_type"] == "other"


# ---------- end NodeKind ------------------------------------------------------


def test_delete_entity_cascades_to_relations(client: TestClient) -> None:
    a = _create(client, label="A")["id"]
    b = _create(client, label="B")["id"]
    rid = client.post(
        "/api/relations",
        json={
            "src_id": a,
            "dst_id": b,
            "label": "rel",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]
    assert client.delete(f"/api/entities/{a}").status_code == 204
    # relation should now be gone too (soft-deleted; not visible)
    r = client.get("/api/relations")
    assert all(x["id"] != rid for x in r.json()["items"])


def test_batch_create_entities_returns_ids(client: TestClient) -> None:
    r = client.post(
        "/api/entities/batch",
        json={
            "items": [
                {"label": "甲", "actor_type": "patient", "created_via": "manual"},
                {"label": "乙", "actor_type": "payer", "created_via": "manual"},
            ]
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert len(body["ids"]) == 2


def test_batch_create_entities_atomic_on_failure(client: TestClient) -> None:
    r = client.post(
        "/api/entities/batch",
        json={
            "items": [
                {"label": "ok", "actor_type": "other", "created_via": "manual"},
                {"label": "broken", "actor_type": "alien", "created_via": "manual"},
            ]
        },
    )
    assert r.status_code == 404  # pre-flight ACTOR_TYPE_NOT_FOUND
    body = r.json()
    assert body["error_code"] == "ACTOR_TYPE_NOT_FOUND"
    # nothing persisted
    listed = client.get("/api/entities").json()["items"]
    labels = {e["label"] for e in listed}
    assert "ok" not in labels
    assert "broken" not in labels


def test_batch_create_entities_empty_list_returns_empty_ids(client: TestClient) -> None:
    r = client.post("/api/entities/batch", json={"items": []})
    assert r.status_code == 201
    assert r.json()["ids"] == []


def test_post_entity_unknown_actor_type_returns_404(client: TestClient) -> None:
    r = client.post(
        "/api/entities",
        json={
            "label": "x",
            "actor_type": "custom:no_such",
            "created_via": "manual",
        },
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "ACTOR_TYPE_NOT_FOUND"
