"""EntitiesRepo — global entity CRUD, alias-based lookup, soft-delete.

`list_alive` and `find_by_label_or_alias` filter out draft rows by default —
the public graph view never sees an agent's in-progress drafts. Use
`list_drafts(session_id)` (or pass `include_session=...` to the lookup
helpers) when the caller needs the agent's working view.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Entity
from bot050.persistence.repositories.base import (
    NotFoundError,
    commit_session_drafts,
    discard_session_drafts,
    encode_json,
    list_session_drafts,
    now,
    record_revision,
    row_to_dict,
    serialize_for_audit,
)
from bot050.services.citations import persist_citations

if TYPE_CHECKING:
    from datetime import datetime

    import duckdb

    from bot050.persistence.repositories.relations import RelationsRepo

_JSON_FIELDS = ("attributes", "extra", "citations")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}, "citations": []}


def _entity_audit_dict(entity: Entity) -> dict[str, Any]:
    """JSON-safe snapshot for audit. Drops `embedding` (binary, no audit
    value) and ISO-formats datetimes via `serialize_for_audit`."""
    raw = entity.model_dump(mode="json")
    raw.pop("embedding", None)
    return serialize_for_audit(raw)


# Fields copied from a draft row onto its replaced original at commit time.
# Order matters only for the SQL string; the underlying UPDATE is set-based.
_COPY_FIELDS: tuple[str, ...] = (
    "label",
    "node_kind",
    "actor_type",
    "description_short",
    "aliases",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "embedding",
    "sub_entity_ids",
    "secondary_actor_types",
    "citations",
)


class EntitiesRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(
        self,
        entity: Entity,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO entities(
              id, label, node_kind, actor_type, description_short,
              aliases, created_via,
              schema_version, attributes, tags, extra,
              embedding, sub_entity_ids, secondary_actor_types,
              deleted_at, created_at, updated_at,
              draft_session_id, draft_replaces_id, draft_pending_delete,
              verified, verified_by, verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                entity.id,
                entity.label,
                entity.node_kind.value,
                entity.actor_type,
                entity.description_short,
                entity.aliases,
                entity.created_via.value,
                entity.schema_version,
                encode_json(entity.attributes),
                entity.tags,
                encode_json(entity.extra),
                entity.embedding,
                entity.sub_entity_ids,
                entity.secondary_actor_types,
                entity.deleted_at,
                entity.created_at,
                entity.updated_at,
                entity.draft_session_id,
                entity.draft_replaces_id,
                entity.draft_pending_delete,
                entity.verified,
                entity.verified_by,
                entity.verified_at,
            ],
        )
        persist_citations(self, entity.id, entity.citations)
        # Drafts (draft_session_id != NULL) are audited only on commit;
        # auditing per-draft-write would flood the timeline with churn the
        # user never committed. Skip insert auditing for in-flight drafts.
        if actor is not None and entity.draft_session_id is None:
            record_revision(
                self.conn,
                table="entities",
                row_id=entity.id,
                op="insert",
                before=None,
                after=_entity_audit_dict(entity),
                actor=actor,
                scene_id=scene_id,
                commit_id=commit_id,
            )

    def get(self, entity_id: str) -> Entity:
        cur = self.conn.execute("SELECT * FROM entities WHERE id = ?", [entity_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"entity {entity_id!r} not found")
        return Entity.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_alive_by_ids(self, entity_ids: set[str]) -> list[Entity]:
        if not entity_ids:
            return []
        placeholders = ", ".join("?" for _ in entity_ids)
        cur = self.conn.execute(
            f"""
            SELECT * FROM entities
            WHERE id IN ({placeholders})
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            ORDER BY created_at
            """,
            list(entity_ids),
        )
        rows = cur.fetchall()
        return [
            Entity.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_alive(self, actor_type: str | None = None) -> list[Entity]:
        if actor_type is None:
            cur = self.conn.execute(
                "SELECT * FROM entities "
                "WHERE deleted_at IS NULL AND draft_session_id IS NULL "
                "ORDER BY created_at"
            )
        else:
            cur = self.conn.execute(
                "SELECT * FROM entities "
                "WHERE deleted_at IS NULL AND draft_session_id IS NULL "
                "AND actor_type = ? ORDER BY created_at",
                [actor_type],
            )
        rows = cur.fetchall()
        return [
            Entity.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def find_by_label_or_alias(self, candidate: str) -> list[Entity]:
        """Case-insensitive lookup against label OR aliases (Stage S1 alignment).

        Returns only committed entities; agent drafts are intentionally excluded
        so ingestion-time alignment never matches a row that may be discarded.
        """
        cur = self.conn.execute(
            """
            SELECT * FROM entities
            WHERE deleted_at IS NULL
              AND draft_session_id IS NULL
              AND (
                lower(label) = lower(?)
                OR list_contains(
                     list_transform(aliases, x -> lower(x)),
                     lower(?)
                   )
              )
            """,
            [candidate, candidate],
        )
        rows = cur.fetchall()
        return [
            Entity.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_drafts(self, session_id: str) -> list[Entity]:
        cur, rows = list_session_drafts(self.conn, "entities", session_id)
        return [
            Entity.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def commit_drafts(
        self,
        session_id: str,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> dict[str, int]:
        return commit_session_drafts(
            self.conn,
            "entities",
            _COPY_FIELDS,
            session_id,
            actor=actor,
            scene_id=scene_id,
            audit_json_fields=_JSON_FIELDS,
            audit_json_defaults=_JSON_DEFAULTS,
            commit_id=commit_id,
        )

    def discard_drafts(self, session_id: str) -> int:
        return discard_session_drafts(self.conn, "entities", session_id)

    def update(
        self,
        entity_id: str,
        *,
        label: str | None = None,
        node_kind: str | None = None,
        actor_type: str | None = None,
        description_short: str | None = None,
        aliases: list[str] | None = None,
        attributes: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        sub_entity_ids: list[str] | None = None,
        secondary_actor_types: list[str] | None = None,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        if label is not None:
            updates.append("label = ?")
            params.append(label)
        if node_kind is not None:
            updates.append("node_kind = ?")
            params.append(node_kind)
        if actor_type is not None:
            updates.append("actor_type = ?")
            params.append(actor_type)
        if description_short is not None:
            updates.append("description_short = ?")
            params.append(description_short)
        if aliases is not None:
            updates.append("aliases = ?")
            params.append(aliases)
        if attributes is not None:
            updates.append("attributes = ?::JSON")
            params.append(encode_json(attributes))
        if tags is not None:
            updates.append("tags = ?")
            params.append(tags)
        if sub_entity_ids is not None:
            updates.append("sub_entity_ids = ?")
            params.append(sub_entity_ids)
        if secondary_actor_types is not None:
            updates.append("secondary_actor_types = ?")
            params.append(secondary_actor_types)
        if not updates:
            return
        before = _entity_audit_dict(self.get(entity_id)) if actor is not None else None
        updates.append("updated_at = ?")
        params.append(now())
        params.append(entity_id)
        self.conn.execute(f"UPDATE entities SET {', '.join(updates)} WHERE id = ?", params)
        if actor is not None:
            record_revision(
                self.conn,
                table="entities",
                row_id=entity_id,
                op="update",
                before=before,
                after=_entity_audit_dict(self.get(entity_id)),
                actor=actor,
                scene_id=scene_id,
                commit_id=commit_id,
            )

    def set_verified(
        self,
        entity_id: str,
        *,
        verified: bool,
        verified_by: str | None = None,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        """Set or clear the (verified, verified_by, verified_at) tri-tuple.

        verified=True requires `verified_by` and stamps verified_at = now().
        verified=False resets the tuple to (FALSE, NULL, NULL) — un-verify
        clears the reviewer + timestamp so the DB never carries stale
        "approved by Alice in March" alongside verified=FALSE.
        """
        if verified:
            if verified_by is None or not verified_by.strip():
                raise ValueError("verified_by must be provided when verified=True")
            new_by: str | None = verified_by
            new_at: datetime | None = now()
        else:
            new_by = None
            new_at = None

        before = _entity_audit_dict(self.get(entity_id)) if actor is not None else None
        ts = now()
        self.conn.execute(
            "UPDATE entities SET verified = ?, verified_by = ?, verified_at = ?, "
            "updated_at = ? WHERE id = ?",
            [verified, new_by, new_at, ts, entity_id],
        )
        if actor is not None:
            record_revision(
                self.conn,
                table="entities",
                row_id=entity_id,
                op="update",
                before=before,
                after=_entity_audit_dict(self.get(entity_id)),
                actor=actor,
                scene_id=scene_id,
                commit_id=commit_id,
            )

    def soft_delete(
        self,
        entity_id: str,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        before = _entity_audit_dict(self.get(entity_id)) if actor is not None else None
        self.conn.execute(
            "UPDATE entities SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), entity_id],
        )
        if actor is not None:
            record_revision(
                self.conn,
                table="entities",
                row_id=entity_id,
                op="soft_delete",
                before=before,
                after=None,
                actor=actor,
                scene_id=scene_id,
                commit_id=commit_id,
            )

    def soft_delete_with_cascade(
        self,
        entity_id: str,
        *,
        relations_repo: RelationsRepo,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        """Soft-delete the entity and every alive relation touching it.

        The relations cascade is part of the entity-deletion semantic, not
        FK enforcement: DuckDB does not natively cascade ON DELETE for soft
        deletes, so the application layer owns the invariant.

        Each cascaded relation produces its own revision row so the per-
        scene timeline can show the deletion fan-out alongside the user's
        click. Cascade revisions are tagged with the same actor/scene/commit
        as the originating delete so rollback can undo the whole cascade
        as one atomic unit.
        """
        self.soft_delete(entity_id, actor=actor, scene_id=scene_id, commit_id=commit_id)
        relations_repo.soft_delete_all_touching(
            entity_id, actor=actor, scene_id=scene_id, commit_id=commit_id
        )
