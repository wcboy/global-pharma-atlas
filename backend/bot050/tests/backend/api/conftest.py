"""Fixtures for API-layer tests.

The `client` fixture builds a fresh `FastAPI` app per test, points its
DuckDB at a tmp_path file (so tests don't pollute each other), runs
migrations via the lifespan, and overrides `get_conn` to share that
single connection.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from fastapi import FastAPI
    from fastapi.testclient import TestClient


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "api-test.duckdb"


@pytest.fixture
def app(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("BOT050_DB_PATH", str(db_path))
    monkeypatch.setenv("BOT050_DATA_UPLOADS_DIR", str(db_path.parent / "uploads"))
    from bot050.api.main import create_app

    return create_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        yield c


@pytest.fixture
def client_factory() -> Callable[[FastAPI], TestClient]:
    """Build a TestClient around an arbitrary FastAPI app.

    Used by error-mapping tests that construct a one-route toy app to
    raise a specific exception and verify the JSON envelope.
    """
    from fastapi.testclient import TestClient

    def _make(app: FastAPI) -> TestClient:
        return TestClient(app)

    return _make
