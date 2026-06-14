"""Tests for the rewired FastAPI app entrypoint."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI
from pydantic import BaseModel

from bot050.api.errors import BOT050Error, NotFoundError
from bot050.api.main import create_app

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


class _ValidationIn(BaseModel):
    """Module-scope Pydantic model used by the validation-error test.

    Defined at module scope (not inside the test function) because
    Pydantic 2.13's ``TypeAdapter`` cannot resolve a forward-ref to a
    locally-scoped class when ``from __future__ import annotations`` is
    active — FastAPI builds the adapter at decorator time and the local
    class isn't visible from the module's globals. Hoisting the model
    here is the minimal fix.
    """

    name: str


def test_create_app_returns_fastapi_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()
    assert isinstance(app, FastAPI)


def test_lifespan_attaches_shared_connection_and_runs_migrations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()
    with TestClient(app):
        assert hasattr(app.state, "db")
        # schema_versions must exist after migrations ran
        rows = app.state.db.execute("SELECT count(*) FROM schema_versions").fetchone()
        assert rows is not None
        assert rows[0] >= 11


def test_bot050_error_is_translated_to_error_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()

    @app.get("/api/_test/notfound")
    def _boom() -> None:
        raise NotFoundError("ENTITY_NOT_FOUND", "no such entity")

    with TestClient(app) as c:
        r = c.get("/api/_test/notfound")
        assert r.status_code == 404
        body = r.json()
        assert body["error_code"] == "ENTITY_NOT_FOUND"
        assert body["message"] == "no such entity"
        assert body["request_id"] == r.headers["x-request-id"]
        assert body["details"] == {}


def test_validation_error_is_translated_to_error_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi import Body
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()

    @app.post("/api/_test/validate")
    def _v(body: _ValidationIn = Body(...)) -> dict[str, str]:  # noqa: B008
        return {"ok": body.name}

    with TestClient(app) as c:
        r = c.post("/api/_test/validate", json={})
        assert r.status_code == 422
        body = r.json()
        assert body["error_code"] == "VALIDATION_ERROR"
        assert "details" in body
        assert body["request_id"] == r.headers["x-request-id"]


def test_unhandled_exception_is_translated_to_500(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()

    @app.get("/api/_test/oops")
    def _oops() -> None:
        raise RuntimeError("boom")

    # disable the TestClient default of re-raising to simulate prod
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/_test/oops")
        assert r.status_code == 500
        body = r.json()
        assert body["error_code"] == "INTERNAL_SERVER_ERROR"
        assert body["request_id"] == r.headers["x-request-id"]
        # Inner traceback must NOT leak to client
        assert "boom" not in body["message"].lower()


def test_bot050_error_subclass_unrelated_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sanity: a BOT050Error with a non-default status_code is honored."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()

    @app.get("/api/_test/teapot")
    def _t() -> None:
        e = BOT050Error("IM_A_TEAPOT", "short and stout")
        e.status_code = 418
        raise e

    with TestClient(app) as c:
        r = c.get("/api/_test/teapot")
        assert r.status_code == 418


def test_cors_allows_frontend_origin_for_api_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()

    with TestClient(app) as c:
        r = c.get("/api/scenes", headers={"Origin": "http://localhost:5174"})

    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5174"
    assert r.headers["access-control-expose-headers"] == "Content-Disposition"


def test_cors_preflight_allows_scene_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()

    with TestClient(app) as c:
        r = c.options(
            "/api/scenes",
            headers={
                "Origin": "http://localhost:5174",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5174"
    assert "POST" in r.headers["access-control-allow-methods"]


def test_cors_origins_env_overrides_default_whitelist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sec-1: BOT050_CORS_ORIGINS=foo,bar replaces the dev whitelist
    so production deployments can lock CORS down without code changes."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    monkeypatch.setenv("BOT050_CORS_ORIGINS", "https://app.example.com")
    app = create_app()

    with TestClient(app) as c:
        # Allowed origin still gets a CORS header
        ok = c.get("/api/scenes", headers={"Origin": "https://app.example.com"})
        # Default-whitelist origin does NOT — env override is exclusive
        bad = c.get("/api/scenes", headers={"Origin": "http://localhost:5174"})

    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "https://app.example.com"
    assert bad.status_code == 200
    assert "access-control-allow-origin" not in bad.headers


def test_openapi_disabled_when_env_flag_is_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sec-1: BOT050_ENABLE_OPENAPI=false hides /docs, /redoc, and
    /openapi.json so a public deployment doesn't ship the schema."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    monkeypatch.setenv("BOT050_ENABLE_OPENAPI", "false")
    app = create_app()

    with TestClient(app) as c:
        for path in ("/docs", "/redoc", "/openapi.json"):
            r = c.get(path)
            assert r.status_code == 404, f"{path} should be hidden, got {r.status_code}"


def test_openapi_enabled_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sec-1: dev experience unchanged — /docs and /openapi.json still
    work without an explicit opt-in."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()
    with TestClient(app) as c:
        assert c.get("/openapi.json").status_code == 200
        assert c.get("/docs").status_code == 200


def test_api_token_default_disabled_allows_unauthenticated_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sec-3: when BOT050_API_TOKEN is unset, every route serves
    requests without an Authorization header — the local single-user
    setup must not break."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    app = create_app()
    with TestClient(app) as c:
        assert c.get("/api/scenes").status_code == 200


def test_api_token_set_rejects_unauthenticated_api_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sec-3: BOT050_API_TOKEN=secret → all /api/* requests must carry
    `Authorization: Bearer secret`. Missing/wrong → 401."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    monkeypatch.setenv("BOT050_API_TOKEN", "s3cret")
    app = create_app()
    with TestClient(app) as c:
        no_auth = c.get("/api/scenes")
        wrong = c.get("/api/scenes", headers={"Authorization": "Bearer wrong"})
        right = c.get("/api/scenes", headers={"Authorization": "Bearer s3cret"})

    assert no_auth.status_code == 401
    assert no_auth.json()["error_code"] == "UNAUTHORIZED"
    assert wrong.status_code == 401
    assert right.status_code == 200


def test_api_token_set_does_not_protect_health_or_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sec-3: liveness checks (/health) and CORS preflight (OPTIONS)
    must still work without an Authorization header so external probes
    don't break."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BOT050_DB_PATH", str(tmp_path / "graph.duckdb"))
    monkeypatch.setenv("BOT050_API_TOKEN", "s3cret")
    app = create_app()
    with TestClient(app) as c:
        # /api/health is on /api/* so the gate would normally bite — the
        # middleware exempts it explicitly so liveness probes succeed.
        assert c.get("/api/health").status_code == 200
        opt = c.options(
            "/api/scenes",
            headers={
                "Origin": "http://localhost:5174",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert opt.status_code == 200
