"""Restore soft-deleted scenes and scene-scoped relations/groups in DuckDB.

Scene delete soft-deletes relations and groups that reference the scene, then
marks the scene with ``deleted_at`` and a ``name`` suffix ``::deleted::<id>``.

Hard-deleted data (issues, sessions, documents, attachments, …) is not restored.

Caveat: any relation/group that was already soft-deleted before the scene was
deleted is skipped by the original cascade and stays deleted; this script does
not change those rows. Rows that *were* cascade-soft-deleted together with a
deleted scene are cleared together with that scene's row.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import duckdb

from bot050.config import get_settings
from bot050.persistence.db import connect
from bot050.persistence.migrations import migrate


def _restore_one_conn(conn: duckdb.DuckDBPyConnection) -> tuple[int, int, int]:
    """Return counts: (relations_cleared, groups_cleared, scenes_cleared)."""
    rel_n = len(
        conn.execute(
            """
            UPDATE relations
            SET deleted_at = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE deleted_at IS NOT NULL
              AND draft_session_id IS NULL
              AND EXISTS (
                SELECT 1
                FROM scenes s
                WHERE s.deleted_at IS NOT NULL
                  AND list_contains(relations.scene_ids, s.id)
              )
            RETURNING id
            """
        ).fetchall()
    )

    grp_n = len(
        conn.execute(
            """
            UPDATE groups
            SET deleted_at = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE deleted_at IS NOT NULL
              AND draft_session_id IS NULL
              AND EXISTS (
                SELECT 1
                FROM scenes s
                WHERE s.deleted_at IS NOT NULL
                  AND list_contains(groups.scene_ids, s.id)
              )
            RETURNING id
            """
        ).fetchall()
    )

    scn_n = len(
        conn.execute(
            """
            UPDATE scenes
            SET
              name = regexp_replace(name, '::deleted::' || id || '$', ''),
              deleted_at = NULL,
              updated_at = CURRENT_TIMESTAMP
            WHERE deleted_at IS NOT NULL
            RETURNING id
            """
        ).fetchall()
    )

    return rel_n, grp_n, scn_n


def restore_database(path: Path) -> tuple[int, int, int]:
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"DuckDB file not found: {path}")
    migrate(str(path))
    conn = connect(str(path))
    try:
        return _restore_one_conn(conn)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Examples:\n"
            "  uv run python -m bot050.scripts.restore_soft_deleted_scenes\n"
            "  uv run python -m bot050.scripts.restore_soft_deleted_scenes "
            "--db ./data/graph.duckdb\n"
            "  uv run python -m bot050.scripts.restore_soft_deleted_scenes --all-user-dbs\n"
            "\n"
            "Stop the API server before running so the DuckDB file is not locked."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--db",
        type=Path,
        action="append",
        dest="dbs",
        help="Path to a graph DuckDB file (repeatable). Default: BOT050_db_path.",
    )
    parser.add_argument(
        "--all-user-dbs",
        action="store_true",
        help=f"Restore every *.duckdb under BOT050_user_data_dir ({get_settings().user_data_dir}).",
    )
    ns = parser.parse_args(argv)

    settings = get_settings()
    targets: list[Path] = []
    if ns.dbs:
        targets.extend(ns.dbs)
    if ns.all_user_dbs:
        root = Path(settings.user_data_dir)
        if root.is_dir():
            targets.extend(sorted(root.glob("*.duckdb")))
        else:
            print(f"No user data dir: {root}", file=sys.stderr)
    if not targets and not ns.all_user_dbs:
        targets.append(Path(settings.db_path))

    if not targets:
        print("No database files to process.", file=sys.stderr)
        return 1

    total_r = total_g = total_s = 0
    for p in targets:
        try:
            r, g, s = restore_database(p)
        except FileNotFoundError as exc:
            print(exc, file=sys.stderr)
            continue
        total_r += r
        total_g += g
        total_s += s
        print(f"{p}: relations={r}, groups={g}, scenes={s}")

    print(
        f"Done. Totals: relations restored={total_r}, groups restored={total_g}, "
        f"scenes restored={total_s}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
