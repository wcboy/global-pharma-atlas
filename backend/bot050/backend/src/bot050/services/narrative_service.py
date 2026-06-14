"""NarrativeService — wraps NarrativesRepo with content-hash dedup.

The repo's `upsert` already does the dedup write; this service adds:
  - parent existence check (so callers get a typed PARENT_NOT_FOUND
    instead of an opaque FK violation later);
  - returning the resulting `Narrative` (not just a bool);
  - id minting + timestamp injection.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from bot050.api.errors import NotFoundError as ApiNotFound
from bot050.persistence.ids import new_id
from bot050.persistence.models import Narrative
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.narratives import (
    NarrativesRepo,
    compute_content_hash,
)
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.types import ParentType

if TYPE_CHECKING:
    import duckdb


class NarrativeService:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn
        self.narratives = NarrativesRepo(conn)
        self.entities = EntitiesRepo(conn)
        self.relations = RelationsRepo(conn)

    def add_narrative(
        self,
        *,
        parent_type: ParentType,
        parent_id: str,
        scene_id: str | None,
        text: str,
        source_ref: str | None = None,
    ) -> Narrative:
        self._assert_parent_exists(parent_type, parent_id)
        h = compute_content_hash(text)
        existing = self.narratives.find_by_hash(parent_id, h)
        if existing is not None:
            return existing

        ts = datetime.now(tz=UTC)
        narrative = Narrative(
            id=new_id(),
            parent_type=parent_type,
            parent_id=parent_id,
            scene_id=scene_id,
            text=text,
            source_ref=source_ref,
            content_hash=h,
            extracted_at=ts,
        )
        self.narratives.insert(narrative)
        return narrative

    def _assert_parent_exists(self, parent_type: ParentType, parent_id: str) -> None:
        try:
            if parent_type == ParentType.ENTITY:
                e = self.entities.get(parent_id)
                if e.deleted_at is not None:
                    raise ApiNotFound("PARENT_NOT_FOUND", f"parent entity {parent_id!r} is deleted")
            else:
                r = self.relations.get(parent_id)
                if r.deleted_at is not None:
                    raise ApiNotFound(
                        "PARENT_NOT_FOUND", f"parent relation {parent_id!r} is deleted"
                    )
        except RepoNotFound as exc:
            raise ApiNotFound(
                "PARENT_NOT_FOUND", f"parent {parent_type.value} {parent_id!r} not found"
            ) from exc
