"""RevisionsRepo — audit-log persistence (Phase C Slice F).

Producers (the entity/relation/group repos and the agent commit path)
construct a `Revision` and call `insert`. The audit log is append-only:
no update or soft-delete on revision rows themselves — corrections
take the form of a new revision pointing at the same row_id.

Read access has two patterns:
  * `list_by_row(table_name, row_id)` — full history of one item,
    newest first. The PropertyEditor's history tab consumes this.
  * `list_by_scene(scene_id, limit)` — recent edits across the scene,
    newest first. The right-sidebar timeline consumes this.

The `at` index uses ascending ordering (DuckDB indexes don't take a
direction modifier on the SQL we write). Both reads sort DESC at query
time; the index still serves the lookup via a reverse scan.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Revision
from bot050.persistence.repositories.base import (
    encode_json,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("before_json", "after_json")
_JSON_DEFAULTS: dict[str, Any] = {"before_json": None, "after_json": None}


class RevisionsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, rev: Revision) -> None:
        self.conn.execute(
            """
            INSERT INTO revisions(
              id, table_name, row_id, op,
              before_json, after_json,
              actor, scene_id, commit_id, recorded_at
            ) VALUES (?, ?, ?, ?, ?::JSON, ?::JSON, ?, ?, ?, ?)
            """,
            [
                rev.id,
                rev.table_name,
                rev.row_id,
                rev.op,
                encode_json(rev.before_json) if rev.before_json is not None else None,
                encode_json(rev.after_json) if rev.after_json is not None else None,
                rev.actor,
                rev.scene_id,
                rev.commit_id,
                rev.recorded_at,
            ],
        )

    def list_by_commit(self, commit_id: str) -> list[Revision]:
        """All revisions tied to a commit batch, oldest first so the UI
        can render in the order operations actually happened."""
        cur = self.conn.execute(
            """
            SELECT * FROM revisions
             WHERE commit_id = ?
             ORDER BY recorded_at ASC, id ASC
            """,
            [commit_id],
        )
        rows = cur.fetchall()
        return [
            Revision.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_orphans_by_scene(self, scene_id: str, limit: int = 100) -> list[Revision]:
        """Revisions in this scene that don't belong to any commit batch
        (commit_id IS NULL). Used by the unified timeline so manual edits
        appear alongside commit batches."""
        cur = self.conn.execute(
            """
            SELECT * FROM revisions
             WHERE scene_id = ? AND commit_id IS NULL
             ORDER BY recorded_at DESC, id DESC
             LIMIT ?
            """,
            [scene_id, limit],
        )
        rows = cur.fetchall()
        return [
            Revision.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_by_row(self, table_name: str, row_id: str) -> list[Revision]:
        cur = self.conn.execute(
            """
            SELECT * FROM revisions
             WHERE table_name = ? AND row_id = ?
             ORDER BY recorded_at DESC, id DESC
            """,
            [table_name, row_id],
        )
        rows = cur.fetchall()
        return [
            Revision.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_by_scene(self, scene_id: str, limit: int = 100) -> list[Revision]:
        cur = self.conn.execute(
            """
            SELECT * FROM revisions
             WHERE scene_id = ?
             ORDER BY recorded_at DESC, id DESC
             LIMIT ?
            """,
            [scene_id, limit],
        )
        rows = cur.fetchall()
        return [
            Revision.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_after_commit_for_scene(
        self,
        scene_id: str,
        *,
        target_commit_id: str,
        target_recorded_at: Any,
    ) -> list[Revision]:
        """Revisions that need to be reverse-applied to roll the scene
        back to the state at ``target_commit_id``.

        Returned ordering is newest first — the order the rollback
        service walks the list to undo each operation.

        Filter:
          * scene matches the target commit's scene,
          * recorded after the target commit's ``recorded_at``,
          * NOT bound to the target commit (its own revisions are the
            state we want to KEEP),
          * actor is not ``system:restore:*`` (so re-running rollback
            doesn't chase a previous rollback's audit revisions and
            spiral indefinitely).
        """
        cur = self.conn.execute(
            """
            SELECT * FROM revisions
             WHERE scene_id = ?
               AND recorded_at > ?
               AND (commit_id IS NULL OR commit_id != ?)
               AND (actor IS NULL OR actor NOT LIKE 'system:restore:%')
             ORDER BY recorded_at DESC, id DESC
            """,
            [scene_id, target_recorded_at, target_commit_id],
        )
        rows = cur.fetchall()
        return [
            Revision.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]
