"""Test the forward-only migration runner.

Self-contained tests only (no on-disk migrations needed). The integration-
style tests that require 0001 to exist are added in Task 7 alongside the
first migration file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import duckdb
import pytest

import bot050.persistence.migrations as migrations_module
from bot050.persistence.migrations import (
    applied_versions,
    migrate,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_applied_versions_returns_empty_set_when_table_missing(
    empty_conn: duckdb.DuckDBPyConnection,
) -> None:
    assert applied_versions(empty_conn) == set()


def test_migrate_raises_on_sql_syntax_error(tmp_path: Path, monkeypatch) -> None:
    """If a migration SQL is malformed the runner must raise, not swallow."""
    bad_dir = tmp_path / "broken_migrations"
    bad_dir.mkdir()
    (bad_dir / "0001_broken.sql").write_text("THIS IS NOT VALID SQL;")

    monkeypatch.setattr("bot050.persistence.migrations.MIGRATIONS_DIR", bad_dir)

    with pytest.raises(duckdb.Error):
        migrate(tmp_path / "broken.duckdb")


from bot050.persistence.db import connect  # noqa: E402  (added with Task 7's tests)
from bot050.persistence.migrations import (  # noqa: E402
    MIGRATIONS_DIR,
    discover_migrations,
)


def test_discover_returns_sorted_versioned_files() -> None:
    discovered = discover_migrations()
    assert len(discovered) >= 1
    versions = [v for v, _ in discovered]
    assert versions == sorted(versions), "must be in ascending order"
    for _, path in discovered:
        assert path.parent == MIGRATIONS_DIR
        assert path.suffix == ".sql"


def test_migrate_creates_schema_versions_table(db_path: Path) -> None:
    migrate(db_path)
    conn = connect(db_path)
    try:
        result = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_name = 'schema_versions'"
        ).fetchone()
        assert result == ("schema_versions",)
    finally:
        conn.close()


def test_migrate_records_applied_versions_in_table(db_path: Path) -> None:
    migrate(db_path)
    conn = connect(db_path)
    try:
        rows = conn.execute("SELECT version FROM schema_versions ORDER BY version").fetchall()
        recorded = [r[0] for r in rows]
        discovered = [v for v, _ in discover_migrations()]
        assert recorded == discovered
    finally:
        conn.close()


def test_entities_verified_migration_backfills_populated_entities(
    db_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_migrations = discover_migrations()

    monkeypatch.setattr(
        migrations_module,
        "discover_migrations",
        lambda: [(v, p) for v, p in all_migrations if v < 34],
    )
    migrate(db_path)

    conn = connect(db_path)
    try:
        conn.execute(
            "INSERT INTO entities (id, label, actor_type, created_via) "
            "VALUES ('entity-before-0034', 'pre-existing entity', 'payer', 'manual')"
        )
    finally:
        conn.close()

    monkeypatch.setattr(migrations_module, "discover_migrations", lambda: all_migrations)
    migrate(db_path)

    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT verified, verified_by, verified_at "
            "FROM entities WHERE id = 'entity-before-0034'"
        ).fetchone()
        assert row == (False, None, None)
        recorded = conn.execute(
            "SELECT version FROM schema_versions WHERE version = 34"
        ).fetchone()
        assert recorded == (34,)
    finally:
        conn.close()


def test_migrate_is_idempotent(db_path: Path) -> None:
    migrate(db_path)
    first = applied_versions(connect(db_path))
    migrate(db_path)
    second = applied_versions(connect(db_path))
    assert first == second


EXPECTED_TABLES = {
    "schema_versions",
    "scenes",
    "actor_types",
    "entities",
    "relations",
    "groups",
    "documents",
    "narratives",
    "generic_links",
    "ingestion_jobs",
}


def test_migrate_creates_all_mvp_tables(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    rows = migrated_conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
    ).fetchall()
    actual = {r[0] for r in rows}
    missing = EXPECTED_TABLES - actual
    assert not missing, f"missing tables: {missing}"


def test_relations_scene_ids_is_a_list_column(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    """Scene IDs must be VARCHAR[] so list_contains works natively."""
    rows = migrated_conn.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name = 'relations' AND column_name = 'scene_ids'"
    ).fetchall()
    assert rows, "scene_ids column not found on relations"
    assert "VARCHAR[]" in rows[0][1].upper()


def test_entities_aliases_is_a_list_column(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    rows = migrated_conn.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'entities' AND column_name = 'aliases'"
    ).fetchall()
    assert rows
    assert "VARCHAR[]" in rows[0][0].upper()


EXPECTED_BUILTIN_ACTOR_TYPES = {
    "government": "政府/监管",
    "payer": "支付方",
    "provider": "服务提供方",
    "supplier": "供应方",
    "patient": "患者/用户",
    "intermediary": "中介/TPA/协会",
    # Slice J additions (migration 0022)
    "platform": "数字平台",
    "association": "行业协会",
    "charity": "慈善公益",
    "instrument": "政策工具",
    # Slice O addition (migration 0027)
    "media": "新闻媒体",
    "other": "其他",
}


def test_seed_inserts_twelve_builtin_actor_types(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    rows = migrated_conn.execute(
        "SELECT type_key, display_name, is_builtin FROM actor_types ORDER BY type_key"
    ).fetchall()
    by_key = {r[0]: (r[1], r[2]) for r in rows}
    assert set(by_key.keys()) == set(EXPECTED_BUILTIN_ACTOR_TYPES.keys())
    for key, expected_name in EXPECTED_BUILTIN_ACTOR_TYPES.items():
        actual_name, is_builtin = by_key[key]
        assert actual_name == expected_name, f"{key}: {actual_name!r} != {expected_name!r}"
        # Migration 0030 demotes legacy `instrument` and `platform`
        # actor_types to non-builtin (NodeKind refactor).
        if key in {"instrument", "platform"}:
            assert is_builtin is False, f"{key} should be demoted to non-builtin"
        else:
            assert is_builtin is True


def test_node_kind_column_present_with_actor_default(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Migration 0028 adds node_kind VARCHAR; 0029 backfills."""
    rows = migrated_conn.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'entities' AND column_name = 'node_kind'"
    ).fetchall()
    assert rows, "node_kind column missing on entities"
    assert "VARCHAR" in rows[0][0].upper()


def test_seed_assigns_default_color_to_each_actor_type(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    rows = migrated_conn.execute("SELECT type_key, default_color FROM actor_types").fetchall()
    for type_key, color in rows:
        assert color is not None and color.startswith("#"), (
            f"{type_key} has invalid color {color!r}"
        )
