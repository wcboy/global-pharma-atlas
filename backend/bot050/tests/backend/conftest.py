"""Shared pytest fixtures for backend tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

    from fastapi.testclient import TestClient


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A TestClient bound to the FastAPI app.

    Imported lazily so that test config (env vars) can be patched
    by individual tests before the app is constructed.
    """
    from fastapi.testclient import TestClient

    from bot050.api.main import app

    with TestClient(app) as c:
        yield c
