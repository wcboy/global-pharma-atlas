"""Service-layer tests run directly against a migrated DuckDB connection,
without the FastAPI plumbing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.db import connect
from bot050.persistence.migrations import migrate

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import duckdb


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "service-test.duckdb"


@pytest.fixture
def conn(db_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    migrate(db_path)
    c = connect(db_path)
    try:
        yield c
    finally:
        c.close()
