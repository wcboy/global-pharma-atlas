"""Apply idempotent registry migrations (users table, etc.)."""

from __future__ import annotations

from pathlib import Path

from bot050.persistence.db import connect

REGISTRY_MIGRATIONS_DIR = Path(__file__).parent / "registry_migrations"


def migrate_registry(db_path: str | Path) -> None:
    """Run each `registry_migrations/*.sql` once (tracked via schema_versions)."""
    path = Path(db_path)
    conn = connect(path)
    try:
        has_sv = conn.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_name = 'schema_versions'"
        ).fetchone()
        applied: set[int] = set()
        if has_sv:
            rows = conn.execute("SELECT version FROM schema_versions").fetchall()
            applied = {int(r[0]) for r in rows}

        for sql_file in sorted(REGISTRY_MIGRATIONS_DIR.glob("*.sql")):
            stem = sql_file.stem
            if not stem[:4].isdigit():
                raise ValueError(f"Bad registry migration name: {sql_file.name}")
            version = int(stem[:4])
            if version in applied:
                continue
            sql = sql_file.read_text(encoding="utf-8")
            conn.execute("BEGIN")
            try:
                conn.execute(sql)
                conn.execute("COMMIT")
                applied.add(version)
            except Exception:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()
