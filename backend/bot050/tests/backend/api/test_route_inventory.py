"""Sanity test: every M2 route is mounted, validation envelope is uniform."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


EXPECTED_PATHS = [
    "/api/health",
    "/api/config",
    "/api/scenes",
    "/api/scenes/{scene_id}",
    "/api/scenes/{scene_id}/export",
    "/api/scenes/{scene_id}/generate",
    "/api/scenes/{scene_id}/ingest",
    "/api/entities",
    "/api/entities/batch",
    "/api/entities/{entity_id}",
    "/api/relations",
    "/api/relations/batch",
    "/api/relations/{relation_id}",
    "/api/groups",
    "/api/groups/{group_id}",
    "/api/narratives",
    "/api/narratives/{narrative_id}",
    "/api/documents",
    "/api/documents/upload",
    "/api/documents/{document_id}",
    "/api/actor-types",
    "/api/actor-types/{type_key}",
    "/api/ingestion/{job_id}",
    "/api/ingestion/{job_id}/stream",
    "/api/ingestion/{job_id}/merge",
    "/api/issues/export",
]


def test_all_expected_paths_present(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    paths = set(spec["paths"].keys())
    missing = [p for p in EXPECTED_PATHS if p not in paths]
    assert missing == [], f"Missing paths: {missing}"


def test_validation_error_envelope_for_post_scene(client: TestClient) -> None:
    r = client.post("/api/scenes", json={})
    assert r.status_code == 422
    body = r.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert body["request_id"] == r.headers["x-request-id"]
    assert isinstance(body["details"], dict)
