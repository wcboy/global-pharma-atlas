"""HTTP tests for PATCH /api/entities/{id}/verify — A3b."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _create(client: TestClient, label: str = "甲") -> str:
    r = client.post(
        "/api/entities",
        json={"label": label, "actor_type": "patient", "created_via": "manual"},
    )
    assert r.status_code == 201, r.json()
    return r.json()["id"]


def test_entity_read_includes_verified_tri_tuple(client: TestClient) -> None:
    """Freshly created entities surface (False, None, None)."""
    eid = _create(client)
    r = client.get(f"/api/entities/{eid}")
    assert r.status_code == 200
    body = r.json()
    assert body["verified"] is False
    assert body["verified_by"] is None
    assert body["verified_at"] is None


def test_patch_verify_true_sets_tri_tuple(client: TestClient) -> None:
    eid = _create(client)
    r = client.patch(f"/api/entities/{eid}/verify", json={"verified": True})
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["verified"] is True
    assert body["verified_by"] == "user"
    assert body["verified_at"] is not None


def test_patch_verify_false_clears_tri_tuple(client: TestClient) -> None:
    eid = _create(client)
    client.patch(f"/api/entities/{eid}/verify", json={"verified": True})
    r = client.patch(f"/api/entities/{eid}/verify", json={"verified": False})
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["verified"] is False
    assert body["verified_by"] is None
    assert body["verified_at"] is None


def test_patch_verify_missing_entity_returns_404(client: TestClient) -> None:
    r = client.patch("/api/entities/ghost-id/verify", json={"verified": True})
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTITY_NOT_FOUND"


def test_patch_verify_deleted_entity_returns_404(client: TestClient) -> None:
    eid = _create(client)
    assert client.delete(f"/api/entities/{eid}").status_code == 204
    r = client.patch(f"/api/entities/{eid}/verify", json={"verified": True})
    assert r.status_code == 404


def test_patch_verify_rejects_extra_fields(client: TestClient) -> None:
    """Schema is `extra=forbid` — client cannot smuggle verified_by."""
    eid = _create(client)
    r = client.patch(
        f"/api/entities/{eid}/verify",
        json={"verified": True, "verified_by": "alice"},
    )
    assert r.status_code == 422  # FastAPI validation rejects extra fields
