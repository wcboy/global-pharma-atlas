"""ActorTypesRepo — controlled vocabulary with custom-type extension.

Built-ins (is_builtin = TRUE) are seeded by migration 0011 and may not be
deleted. User-defined types must use the "custom:" prefix and is_builtin =
FALSE.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import ActorTypeRecord
from bot050.persistence.repositories.base import (
    NotFoundError,
    encode_json,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

CUSTOM_PREFIX = "custom:"
_JSON_FIELDS = ("attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}}


class ActorTypesRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def list_all(self) -> list[ActorTypeRecord]:
        cur = self.conn.execute("SELECT * FROM actor_types ORDER BY type_key")
        rows = cur.fetchall()
        return [
            ActorTypeRecord.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]

    def get(self, type_key: str) -> ActorTypeRecord:
        cur = self.conn.execute("SELECT * FROM actor_types WHERE type_key = ?", [type_key])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"actor type {type_key!r} not found")
        return ActorTypeRecord.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def insert_custom(
        self,
        type_key: str,
        display_name: str,
        default_color: str | None = None,
        default_shape: str = "rect",
        attributes: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        if not type_key.startswith(CUSTOM_PREFIX):
            raise ValueError(
                f"custom actor types must use {CUSTOM_PREFIX!r} prefix; got {type_key!r}"
            )
        self.conn.execute(
            """
            INSERT INTO actor_types(
              type_key, display_name, default_color, default_shape,
              is_builtin, attributes, extra, created_at
            ) VALUES (?, ?, ?, ?, FALSE, ?::JSON, ?::JSON, ?)
            """,
            [
                type_key,
                display_name,
                default_color,
                default_shape,
                encode_json(attributes or {}),
                encode_json(extra or {}),
                now(),
            ],
        )

    def delete_custom(self, type_key: str) -> None:
        cur = self.conn.execute("SELECT is_builtin FROM actor_types WHERE type_key = ?", [type_key])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"actor type {type_key!r} not found")
        if row[0]:
            raise ValueError(f"cannot delete builtin actor type {type_key!r}")
        self.conn.execute("DELETE FROM actor_types WHERE type_key = ?", [type_key])
