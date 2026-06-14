"""DuckDB connection management.

`connect()` is the single entry point for opening a DuckDB connection. It
ensures the parent directory exists, supports both string and Path inputs,
and treats `:memory:` as a request for an in-memory database (used by tests).

Caller owns the connection lifecycle and is responsible for `.close()`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

IN_MEMORY = ":memory:"


def ensure_parent_dir(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)


def connect(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    if isinstance(db_path, str) and db_path == IN_MEMORY:
        return duckdb.connect(IN_MEMORY)
    path = Path(db_path)
    ensure_parent_dir(path)
    return duckdb.connect(str(path))
