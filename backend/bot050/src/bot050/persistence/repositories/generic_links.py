"""GenericLinksRepo — polymorphic links reserved for D/E phase.

Read paths only need a few simple lookups (by kind, by endpoint). MVP does
not write to this table; it exists so D-phase can layer on without DDL
churn.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import GenericLink
from bot050.persistence.repositories.base import (
    encode_json,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}}


class GenericLinksRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, link: GenericLink) -> None:
        self.conn.execute(
            """
            INSERT INTO generic_links(
              id, src_type, src_id, dst_type, dst_id, link_kind,
              scene_id, attributes, extra, created_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?::JSON, ?::JSON, ?, ?)
            """,
            [
                link.id,
                link.src_type,
                link.src_id,
                link.dst_type,
                link.dst_id,
                link.link_kind,
                link.scene_id,
                encode_json(link.attributes),
                encode_json(link.extra),
                link.created_at,
                link.deleted_at,
            ],
        )

    def list_by_kind(self, link_kind: str) -> list[GenericLink]:
        cur = self.conn.execute(
            "SELECT * FROM generic_links WHERE link_kind = ? AND deleted_at IS NULL "
            "ORDER BY created_at",
            [link_kind],
        )
        rows = cur.fetchall()
        return [
            GenericLink.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]

    def list_by_endpoint(self, *, src_type: str, src_id: str) -> list[GenericLink]:
        cur = self.conn.execute(
            "SELECT * FROM generic_links "
            "WHERE src_type = ? AND src_id = ? AND deleted_at IS NULL "
            "ORDER BY created_at",
            [src_type, src_id],
        )
        rows = cur.fetchall()
        return [
            GenericLink.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]

    def soft_delete(self, link_id: str) -> None:
        self.conn.execute(
            "UPDATE generic_links SET deleted_at = ? WHERE id = ?",
            [now(), link_id],
        )
