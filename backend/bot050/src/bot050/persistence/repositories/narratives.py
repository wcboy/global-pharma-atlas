"""NarrativesRepo — append-only narratives with content-hash dedup.

`compute_content_hash` normalizes whitespace and punctuation before hashing
so that surface-level edits (e.g., extra space, period style) are treated
as the same narrative. D-phase will upgrade dedup to embedding-cosine.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Narrative
from bot050.persistence.repositories.base import (
    encode_json,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.types import ParentType

_JSON_FIELDS = ("attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}}

# Strip ASCII + common Chinese punctuation for hash stability.
_PUNCT_RE = re.compile(r"[\s　\.,;:!?。，；：！？“”‘’\"'《》]+")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return _PUNCT_RE.sub("", text)


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


class NarrativesRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, narrative: Narrative) -> None:
        self.conn.execute(
            """
            INSERT INTO narratives(
              id, parent_type, parent_id, scene_id, text, source_ref,
              content_hash, schema_version, attributes, extra,
              embedding, extracted_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?::JSON, ?, ?, ?)
            """,
            [
                narrative.id,
                narrative.parent_type.value,
                narrative.parent_id,
                narrative.scene_id,
                narrative.text,
                narrative.source_ref,
                narrative.content_hash,
                narrative.schema_version,
                encode_json(narrative.attributes),
                encode_json(narrative.extra),
                narrative.embedding,
                narrative.extracted_at,
                narrative.deleted_at,
            ],
        )

    def find_by_hash(self, parent_id: str, content_hash: str) -> Narrative | None:
        cur = self.conn.execute(
            """
            SELECT * FROM narratives
            WHERE parent_id = ? AND content_hash = ? AND deleted_at IS NULL
            LIMIT 1
            """,
            [parent_id, content_hash],
        )
        row = cur.fetchone()
        if not row:
            return None
        return Narrative.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def upsert(self, narrative: Narrative) -> bool:
        """Insert if no narrative with this content_hash exists for the parent.

        Returns True if inserted, False if the content was already present.
        """
        if narrative.content_hash and self.find_by_hash(
            narrative.parent_id, narrative.content_hash
        ):
            return False
        self.insert(narrative)
        return True

    def list_by_parent(
        self, parent_type: ParentType, parent_id: str, scene_id: str | None = None
    ) -> list[Narrative]:
        if scene_id is None:
            cur = self.conn.execute(
                """
                SELECT * FROM narratives
                WHERE parent_type = ? AND parent_id = ? AND deleted_at IS NULL
                ORDER BY extracted_at DESC
                """,
                [parent_type.value, parent_id],
            )
        else:
            cur = self.conn.execute(
                """
                SELECT * FROM narratives
                WHERE parent_type = ? AND parent_id = ? AND deleted_at IS NULL
                  AND (scene_id = ? OR scene_id IS NULL)
                ORDER BY extracted_at DESC
                """,
                [parent_type.value, parent_id, scene_id],
            )
        rows = cur.fetchall()
        return [
            Narrative.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]
