"""Fixtures for persistence tests."""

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
    return tmp_path / "test.duckdb"


@pytest.fixture
def migrated_conn(db_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a fresh DB, run all migrations, yield the connection."""
    migrate(db_path)
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def empty_conn(db_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a fresh DB without running migrations."""
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()
