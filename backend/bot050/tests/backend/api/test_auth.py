"""Multi-user auth + per-user DuckDB isolation."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def multiuser_paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    graph = tmp_path / "shared.duckdb"
    registry = tmp_path / "registry.duckdb"
    users_dir = tmp_path / "users"
    users_dir.mkdir()
    return graph, registry, users_dir


@pytest.fixture
def multiuser_app(
    multiuser_paths: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> FastAPI:
    graph, registry, users_dir = multiuser_paths
    monkeypatch.setenv("BOT050_DB_PATH", str(graph))
    monkeypatch.setenv("BOT050_REGISTRY_DB_PATH", str(registry))
    monkeypatch.setenv("BOT050_USER_DATA_DIR", str(users_dir))
    monkeypatch.setenv("BOT050_JWT_SECRET", "test-secret-for-jwt-signing-only")
    from bot050.api.main import create_app

    return create_app()


def test_auth_status_shows_multiuser(multiuser_app: FastAPI) -> None:
    with TestClient(multiuser_app) as c:
        r = c.get("/api/auth/status")
        assert r.status_code == 200
        assert r.json()["multiuser"] is True


def test_register_login_and_scoped_scene(multiuser_app: FastAPI) -> None:
    with TestClient(multiuser_app) as c:
        r = c.post("/api/auth/register", json={"username": "alice", "password": "password1"})
        assert r.status_code == 201, r.text
        token = r.json()["access_token"]

        r2 = c.post(
            "/api/auth/login",
            json={"username": "alice", "password": "password1"},
        )
        assert r2.status_code == 200
        assert r2.json()["access_token"]

        h = {"Authorization": f"Bearer {token}"}
        scenes = c.get("/api/scenes", headers=h)
        assert scenes.status_code == 200
        assert scenes.json()["items"] == []

        created = c.post(
            "/api/scenes",
            headers={**h, "content-type": "application/json"},
            json={"name": "S1"},
        )
        assert created.status_code == 201, created.text
        scene_id = created.json()["id"]

        listed = c.get("/api/scenes", headers=h)
        assert len(listed.json()["items"]) == 1
        assert listed.json()["items"][0]["id"] == scene_id


def test_two_users_isolated_scenes(multiuser_app: FastAPI) -> None:
    with TestClient(multiuser_app) as c:
        ta = c.post(
            "/api/auth/register", json={"username": "usr1", "password": "password1"}
        ).json()["access_token"]
        tb = c.post(
            "/api/auth/register", json={"username": "usr2", "password": "password1"}
        ).json()["access_token"]
        ha = {"Authorization": f"Bearer {ta}"}
        hb = {"Authorization": f"Bearer {tb}"}
        ca = c.post(
            "/api/scenes",
            headers={**ha, "content-type": "application/json"},
            json={"name": "OnlyU1"},
        )
        assert ca.status_code == 201
        la = c.get("/api/scenes", headers=ha).json()["items"]
        lb = c.get("/api/scenes", headers=hb).json()["items"]
        assert len(la) == 1
        assert len(lb) == 0
