"""SceneMemoryRepo — per-scene rules / glossary / facts for the agent.

Phase C Slice C.5. Two scopes coexist in one table:

  * ``scope='scene'`` — live rules; injected into the system prompt for
    the matching ``scene_id`` on every turn.
  * ``scope='global'`` — template rules; never injected directly. New
    scenes copy these into ``scope='scene'`` rows at creation time
    (snapshot-fork, see :func:`fork_global_into_scene`).

Soft-delete is in-place via ``deleted_at``; we never hard-delete because
audit trails matter once rules drive agent behavior.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.models import SceneMemory
from bot050.persistence.repositories.base import (
    NotFoundError,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb


class SceneMemoryRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, mem: SceneMemory) -> None:
        self.conn.execute(
            """
            INSERT INTO scene_memory(
              id, scope, scene_id, kind, text,
              created_at, updated_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                mem.id,
                mem.scope,
                mem.scene_id,
                mem.kind,
                mem.text,
                mem.created_at,
                mem.updated_at,
                mem.deleted_at,
            ],
        )

    def get(self, memory_id: str) -> SceneMemory:
        cur = self.conn.execute("SELECT * FROM scene_memory WHERE id = ?", [memory_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"scene_memory {memory_id!r} not found")
        return SceneMemory.model_validate(row_to_dict(cur, row, (), {}))

    def list_active_for_scene(self, scene_id: str) -> list[SceneMemory]:
        """Live scene rules — what gets injected into the system prompt."""
        cur = self.conn.execute(
            """
            SELECT * FROM scene_memory
             WHERE scope = 'scene' AND scene_id = ? AND deleted_at IS NULL
             ORDER BY created_at
            """,
            [scene_id],
        )
        rows = cur.fetchall()
        return [SceneMemory.model_validate(row_to_dict(cur, r, (), {})) for r in rows]

    def list_global_active(self) -> list[SceneMemory]:
        """Template rules used at scene-fork time."""
        cur = self.conn.execute(
            """
            SELECT * FROM scene_memory
             WHERE scope = 'global' AND deleted_at IS NULL
             ORDER BY created_at
            """
        )
        rows = cur.fetchall()
        return [SceneMemory.model_validate(row_to_dict(cur, r, (), {})) for r in rows]

    def update_text(self, memory_id: str, text: str) -> None:
        self.conn.execute(
            "UPDATE scene_memory SET text = ?, updated_at = ? WHERE id = ?",
            [text, now(), memory_id],
        )

    def soft_delete(self, memory_id: str) -> None:
        self.conn.execute(
            "UPDATE scene_memory SET deleted_at = ? WHERE id = ?",
            [now(), memory_id],
        )
