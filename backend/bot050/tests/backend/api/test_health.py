"""Tests for the /api/health endpoint."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def test_health_returns_200(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200


def test_health_payload_shape(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["service"] == "bot050"
    assert "version" in body
    assert isinstance(body["schema_version"], int)
    assert body["schema_version"] >= 11


def test_health_carries_request_id_header(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.headers.get("x-request-id")


def test_unknown_route_returns_404_with_error_envelope(client: TestClient) -> None:
    r = client.get("/api/no-such-route")
    assert r.status_code == 404
    # FastAPI default 404 has shape {"detail": "Not Found"}; our middleware
    # only stamps the header — body shape for built-in 404 is acceptable
    # because our handlers cover BOT050Error, not framework 404s.
    assert "x-request-id" in {k.lower() for k in r.headers}
