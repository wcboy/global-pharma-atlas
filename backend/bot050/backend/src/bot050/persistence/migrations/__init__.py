"""Forward-only DuckDB migration runner.

Migrations live in `migrations/NNNN_name.sql`. The runner reads them in
lexical order, applies any not yet recorded in `schema_versions`, and
records each applied version in a single transaction per migration.

The runner is idempotent: running `migrate()` again is a no-op.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from bot050.persistence.db import connect

if TYPE_CHECKING:
    import duckdb

MIGRATIONS_DIR = Path(__file__).parent
_VERSION_RE = re.compile(r"^(\d{4})_.+\.sql$")


def discover_migrations() -> list[tuple[int, Path]]:
    found: list[tuple[int, Path]] = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        m = _VERSION_RE.match(path.name)
        if not m:
            raise ValueError(f"Migration filename does not match NNNN_name.sql: {path.name}")
        found.append((int(m.group(1)), path))
    return found


def applied_versions(conn: duckdb.DuckDBPyConnection) -> set[int]:
    has_table = conn.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name = 'schema_versions'"
    ).fetchone()
    if not has_table:
        return set()
    rows = conn.execute("SELECT version FROM schema_versions").fetchall()
    return {int(r[0]) for r in rows}


def migrate(db_path: str | Path) -> None:
    conn = connect(db_path)
    try:
        already = applied_versions(conn)
        for version, path in discover_migrations():
            if version in already:
                continue
            sql = path.read_text(encoding="utf-8")
            conn.execute("BEGIN")
            try:
                conn.execute(sql)
                if version != 1:
                    conn.execute(
                        "INSERT INTO schema_versions(version, description) VALUES (?, ?)",
                        [version, path.stem],
                    )
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise
    finally:
        conn.close()
