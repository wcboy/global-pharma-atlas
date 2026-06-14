"""Tests for /api/actor-types — list, create custom, delete custom."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def test_list_actor_types_includes_seven_builtins(client: TestClient) -> None:
    body = client.get("/api/actor-types").json()
    keys = {a["type_key"] for a in body["items"]}
    assert keys >= {
        "government",
        "payer",
        "provider",
        "supplier",
        "patient",
        "intermediary",
        "other",
    }


def test_post_custom_actor_type_creates_201(client: TestClient) -> None:
    r = client.post(
        "/api/actor-types",
        json={
            "type_key_suffix": "tpa",
            "display_name": "TPA",
            "default_color": "#aabbcc",
            "default_shape": "rect",
        },
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["type_key"] == "custom:tpa"
    assert body["is_builtin"] is False


def test_post_custom_actor_type_duplicate_returns_409(client: TestClient) -> None:
    payload = {
        "type_key_suffix": "tpa",
        "display_name": "TPA",
        "default_color": "#aabbcc",
        "default_shape": "rect",
    }
    client.post("/api/actor-types", json=payload)
    r = client.post("/api/actor-types", json=payload)
    assert r.status_code == 409
    assert r.json()["error_code"] == "ACTOR_TYPE_IN_USE"


def test_delete_custom_actor_type(client: TestClient) -> None:
    client.post(
        "/api/actor-types",
        json={
            "type_key_suffix": "drop_me",
            "display_name": "X",
            "default_color": "#000000",
            "default_shape": "rect",
        },
    )
    r = client.delete("/api/actor-types/custom:drop_me")
    assert r.status_code == 204


def test_delete_builtin_actor_type_rejected(client: TestClient) -> None:
    r = client.delete("/api/actor-types/patient")
    assert r.status_code == 409
    assert r.json()["error_code"] == "ACTOR_TYPE_IN_USE"


def test_delete_unknown_actor_type_404(client: TestClient) -> None:
    r = client.delete("/api/actor-types/custom:no_such")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ACTOR_TYPE_NOT_FOUND"


def test_custom_actor_type_now_usable_by_entities(client: TestClient) -> None:
    """M2.5 fix: with the API DTO loosened to str + pre-flight check
    against actor_types table, custom types fully back entities."""
    client.post(
        "/api/actor-types",
        json={
            "type_key_suffix": "tpa",
            "display_name": "TPA",
            "default_color": "#aabbcc",
            "default_shape": "rect",
        },
    )
    r = client.post(
        "/api/entities",
        json={
            "label": "某TPA",
            "actor_type": "custom:tpa",
            "created_via": "manual",
        },
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["actor_type"] == "custom:tpa"


def test_post_custom_actor_type_persists_attributes_and_extra(
    client: TestClient,
) -> None:
    r = client.post(
        "/api/actor-types",
        json={
            "type_key_suffix": "tpa",
            "display_name": "第三方支付管理",
            "default_color": "#aabbcc",
            "default_shape": "rect",
            "attributes": {"locale": "zh-CN"},
            "extra": {"icon": "wallet"},
        },
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["attributes"] == {"locale": "zh-CN"}
    assert body["extra"] == {"icon": "wallet"}
