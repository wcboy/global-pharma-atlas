"""Test DuckDB connection management: open, close, in-memory mode, parent dir creation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import duckdb

from bot050.persistence.db import connect, ensure_parent_dir

if TYPE_CHECKING:
    from pathlib import Path


def test_connect_creates_file_and_returns_duckdb_connection(tmp_path: Path) -> None:
    db_path = tmp_path / "graph.duckdb"
    conn = connect(db_path)
    try:
        assert isinstance(conn, duckdb.DuckDBPyConnection)
        assert db_path.exists()
        result = conn.execute("SELECT 1").fetchone()
        assert result == (1,)
    finally:
        conn.close()


def test_connect_creates_missing_parent_directories(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "dirs" / "graph.duckdb"
    conn = connect(db_path)
    try:
        assert db_path.parent.is_dir()
        assert db_path.exists()
    finally:
        conn.close()


def test_connect_accepts_string_path(tmp_path: Path) -> None:
    db_path = tmp_path / "graph.duckdb"
    conn = connect(str(db_path))
    try:
        assert db_path.exists()
    finally:
        conn.close()


def test_connect_in_memory_when_path_is_colon_memory(tmp_path: Path) -> None:
    conn = connect(":memory:")
    try:
        result = conn.execute("SELECT 42").fetchone()
        assert result == (42,)
    finally:
        conn.close()


def test_ensure_parent_dir_idempotent(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "file.duckdb"
    ensure_parent_dir(target)
    ensure_parent_dir(target)  # second call must not raise
    assert target.parent.is_dir()
