"""CommitsRepo — atomic revision batch metadata (migration 0031).

A `commits` row is the audit-log analogue of a git commit: one
``commit_drafts`` invocation produces one Commit, and every Revision
written during that call carries its ``commit_id``. The unified
revision timeline groups revisions by commit so the UI can render
"agent: 12 项变动 · 30s 前" instead of 12 separate rows.

Append-only — no update/delete on commit rows. Wrong commits get
corrected by future commits, not by mutation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Commit
from bot050.persistence.repositories.base import now

if TYPE_CHECKING:
    import duckdb


def make_manual_commit(
    conn: duckdb.DuckDBPyConnection,
    *,
    scene_id: str | None,
    actor: str = "user",
    message: str | None = None,
) -> str:
    """Allocate a `Commit(source='manual_edit')` row and return its id.

    Phase 2A — every PATCH/POST/DELETE route handler that mutates a
    single entity/relation/group calls this once before the repo write.
    The returned id is threaded through `record_revision(commit_id=...)`
    so the manual edit appears as its own row in the unified commit
    timeline (instead of being a `synthetic_orphan`) and can be
    rollback-targeted by ``POST /api/commits/{id}/restore``.
    """
    cid = new_id()
    CommitsRepo(conn).insert(
        Commit(
            id=cid,
            scene_id=scene_id,
            actor=actor,
            message=message,
            source="manual_edit",
            recorded_at=now(),
        )
    )
    return cid


class CommitsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, commit: Commit) -> None:
        self.conn.execute(
            """
            INSERT INTO commits(id, scene_id, actor, message, source, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                commit.id,
                commit.scene_id,
                commit.actor,
                commit.message,
                commit.source,
                commit.recorded_at,
            ],
        )

    def get(self, commit_id: str) -> Commit | None:
        cur = self.conn.execute(
            "SELECT id, scene_id, actor, message, source, recorded_at FROM commits WHERE id = ?",
            [commit_id],
        )
        row = cur.fetchone()
        if not row:
            return None
        return Commit(
            id=row[0],
            scene_id=row[1],
            actor=row[2],
            message=row[3],
            source=row[4],
            recorded_at=row[5],
        )

    def list_by_scene(self, scene_id: str, limit: int = 100) -> list[Commit]:
        cur = self.conn.execute(
            """
            SELECT id, scene_id, actor, message, source, recorded_at
              FROM commits
             WHERE scene_id = ?
             ORDER BY recorded_at DESC, id DESC
             LIMIT ?
            """,
            [scene_id, limit],
        )
        return [
            Commit(
                id=r[0],
                scene_id=r[1],
                actor=r[2],
                message=r[3],
                source=r[4],
                recorded_at=r[5],
            )
            for r in cur.fetchall()
        ]
