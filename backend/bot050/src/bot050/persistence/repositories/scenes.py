"""ScenesRepo — top-level scene CRUD with soft-delete."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Scene
from bot050.persistence.repositories.base import (
    NotFoundError,
    encode_json,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}}


class ScenesRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, scene: Scene) -> None:
        self.conn.execute(
            """
            INSERT INTO scenes(
              id, name, description, schema_version,
              attributes, tags, extra, deleted_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?)
            """,
            [
                scene.id,
                scene.name,
                scene.description,
                scene.schema_version,
                encode_json(scene.attributes),
                scene.tags,
                encode_json(scene.extra),
                scene.deleted_at,
                scene.created_at,
                scene.updated_at,
            ],
        )

    def get(self, scene_id: str) -> Scene:
        cur = self.conn.execute("SELECT * FROM scenes WHERE id = ?", [scene_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"scene {scene_id!r} not found")
        record = row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS)
        return Scene.model_validate(record)

    def list_alive(self) -> list[Scene]:
        cur = self.conn.execute("SELECT * FROM scenes WHERE deleted_at IS NULL ORDER BY created_at")
        rows = cur.fetchall()
        return [
            Scene.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def find_alive_by_name(self, name: str) -> Scene | None:
        cur = self.conn.execute(
            "SELECT * FROM scenes WHERE name = ? AND deleted_at IS NULL LIMIT 1",
            [name],
        )
        row = cur.fetchone()
        if not row:
            return None
        return Scene.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def soft_delete(self, scene_id: str) -> None:
        # Mutate the name so the column-level UNIQUE index frees the slot
        # for a future scene with the same user-visible name. Without this,
        # `CREATE` would 500 on integrity error after delete (migration 0002
        # declares `name VARCHAR NOT NULL UNIQUE` and DuckDB's UNIQUE
        # honours soft-deleted rows). The marker keeps the original name
        # readable so audit/restore can recover it.
        ts = now()
        self.conn.execute(
            (
                "UPDATE scenes SET "
                "  name = name || '::deleted::' || id, "
                "  deleted_at = ?, "
                "  updated_at = ? "
                "WHERE id = ? AND deleted_at IS NULL"
            ),
            [ts, ts, scene_id],
        )

    def update(
        self,
        scene_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        attributes: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if attributes is not None:
            updates.append("attributes = ?::JSON")
            params.append(encode_json(attributes))
        if tags is not None:
            updates.append("tags = ?")
            params.append(tags)
        if not updates:
            return
        updates.append("updated_at = ?")
        params.append(now())
        params.append(scene_id)
        self.conn.execute(f"UPDATE scenes SET {', '.join(updates)} WHERE id = ?", params)
