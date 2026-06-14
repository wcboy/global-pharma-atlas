"""RelationsRepo — scene-scoped edges with triple-equality lookup.

Existing read methods (list_by_scene, list_by_endpoint, find_triple_match)
hide draft rows by default. The agent's draft layer is reachable via
`list_drafts(session_id)`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Relation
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
    import duckdb

    from bot050.persistence.types import Direction, EdgeType

_JSON_FIELDS = ("attributes", "extra", "citations")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}, "citations": []}


def _relation_audit_dict(relation: Relation) -> dict[str, Any]:
    raw = relation.model_dump(mode="json")
    raw.pop("embedding", None)
    return serialize_for_audit(raw)


def _scene_for_audit(scene_id: str | None, scene_ids: list[str]) -> str | None:
    """Pick a scene_id for the revision row. Caller-supplied scene takes
    precedence; falls back to the row's first scene to give the per-scene
    timeline best-effort coverage when the API doesn't pass an active
    scene context."""
    if scene_id is not None:
        return scene_id
    return scene_ids[0] if scene_ids else None


_COPY_FIELDS: tuple[str, ...] = (
    "src_id",
    "dst_id",
    "scene_ids",
    "label",
    "interaction_type",
    "direction",
    "description_short",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "embedding",
    "citations",
)


class RelationsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(
        self,
        relation: Relation,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO relations(
              id, src_id, dst_id, scene_ids, label, interaction_type, direction,
              description_short, created_via,
              schema_version, attributes, tags, extra,
              embedding,
              deleted_at, created_at, updated_at,
              draft_session_id, draft_replaces_id, draft_pending_delete
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                relation.id,
                relation.src_id,
                relation.dst_id,
                relation.scene_ids,
                relation.label,
                relation.interaction_type.value,
                relation.direction.value,
                relation.description_short,
                relation.created_via.value,
                relation.schema_version,
                encode_json(relation.attributes),
                relation.tags,
                encode_json(relation.extra),
                relation.embedding,
                relation.deleted_at,
                relation.created_at,
                relation.updated_at,
                relation.draft_session_id,
                relation.draft_replaces_id,
                relation.draft_pending_delete,
            ],
        )
        persist_citations(self, relation.id, relation.citations)
        if actor is not None and relation.draft_session_id is None:
            record_revision(
                self.conn,
                table="relations",
                row_id=relation.id,
                op="insert",
                before=None,
                after=_relation_audit_dict(relation),
                actor=actor,
                scene_id=_scene_for_audit(scene_id, relation.scene_ids),
                commit_id=commit_id,
            )

    def get(self, relation_id: str) -> Relation:
        cur = self.conn.execute("SELECT * FROM relations WHERE id = ?", [relation_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"relation {relation_id!r} not found")
        return Relation.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_scene(self, scene_id: str) -> list[Relation]:
        cur = self.conn.execute(
            """
            SELECT * FROM relations
            WHERE list_contains(scene_ids, ?)
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            ORDER BY created_at
            """,
            [scene_id],
        )
        rows = cur.fetchall()
        return [
            Relation.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_by_endpoint(self, entity_id: str) -> list[Relation]:
        cur = self.conn.execute(
            """
            SELECT * FROM relations
            WHERE (src_id = ? OR dst_id = ?)
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            ORDER BY created_at
            """,
            [entity_id, entity_id],
        )
        rows = cur.fetchall()
        return [
            Relation.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def find_triple_match(
        self, src_id: str, dst_id: str, interaction_type: EdgeType
    ) -> Relation | None:
        cur = self.conn.execute(
            """
            SELECT * FROM relations
            WHERE src_id = ? AND dst_id = ? AND interaction_type = ?
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            LIMIT 1
            """,
            [src_id, dst_id, interaction_type.value],
        )
        row = cur.fetchone()
        if not row:
            return None
        return Relation.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_drafts(self, session_id: str) -> list[Relation]:
        cur, rows = list_session_drafts(self.conn, "relations", session_id)
        return [
            Relation.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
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
            "relations",
            _COPY_FIELDS,
            session_id,
            actor=actor,
            scene_id=scene_id,
            audit_json_fields=_JSON_FIELDS,
            audit_json_defaults=_JSON_DEFAULTS,
            commit_id=commit_id,
        )

    def discard_drafts(self, session_id: str) -> int:
        return discard_session_drafts(self.conn, "relations", session_id)

    def update(
        self,
        relation_id: str,
        *,
        label: str | None = None,
        interaction_type: EdgeType | None = None,
        description_short: str | None = None,
        direction: Direction | None = None,
        attributes: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        """Patch a relation in place. Mirrors EntitiesRepo.update — added
        in F.2 so the API route stops needing inline SQL and audit hooks
        live in one place."""
        updates: list[str] = []
        params: list[Any] = []
        if label is not None:
            updates.append("label = ?")
            params.append(label)
        if interaction_type is not None:
            updates.append("interaction_type = ?")
            params.append(interaction_type.value)
        if description_short is not None:
            updates.append("description_short = ?")
            params.append(description_short)
        if direction is not None:
            updates.append("direction = ?")
            params.append(direction.value)
        if attributes is not None:
            updates.append("attributes = ?::JSON")
            params.append(encode_json(attributes))
        if tags is not None:
            updates.append("tags = ?")
            params.append(tags)
        if not updates:
            return
        before_model = self.get(relation_id) if actor is not None else None
        updates.append("updated_at = ?")
        params.append(now())
        params.append(relation_id)
        self.conn.execute(f"UPDATE relations SET {', '.join(updates)} WHERE id = ?", params)
        if actor is not None:
            after_model = self.get(relation_id)
            record_revision(
                self.conn,
                table="relations",
                row_id=relation_id,
                op="update",
                before=_relation_audit_dict(before_model) if before_model else None,
                after=_relation_audit_dict(after_model),
                actor=actor,
                scene_id=_scene_for_audit(scene_id, after_model.scene_ids),
                commit_id=commit_id,
            )

    def add_scene(
        self,
        relation_id: str,
        scene_id: str,
        *,
        actor: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        relation = self.get(relation_id)
        if scene_id in relation.scene_ids:
            return
        new_scenes = [*relation.scene_ids, scene_id]
        before = _relation_audit_dict(relation) if actor is not None else None
        self.conn.execute(
            "UPDATE relations SET scene_ids = ?, updated_at = ? WHERE id = ?",
            [new_scenes, now(), relation_id],
        )
        if actor is not None:
            record_revision(
                self.conn,
                table="relations",
                row_id=relation_id,
                op="update",
                before=before,
                after=_relation_audit_dict(self.get(relation_id)),
                actor=actor,
                scene_id=scene_id,
                commit_id=commit_id,
            )

    def soft_delete(
        self,
        relation_id: str,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        before = _relation_audit_dict(self.get(relation_id)) if actor is not None else None
        self.conn.execute(
            "UPDATE relations SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), relation_id],
        )
        if actor is not None:
            record_revision(
                self.conn,
                table="relations",
                row_id=relation_id,
                op="soft_delete",
                before=before,
                after=None,
                actor=actor,
                scene_id=_scene_for_audit(scene_id, before["scene_ids"] if before else []),
                commit_id=commit_id,
            )

    def soft_delete_all_touching(
        self,
        entity_id: str,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        """Cascade helper: soft-delete every committed alive relation touching
        the entity.

        Drafts (`draft_session_id IS NOT NULL`) are skipped — cascading manual
        deletions into agent drafts would corrupt sessions and isn't part of
        the cascade contract.
        """
        affected_ids: list[str] = []
        snapshots: dict[str, dict[str, Any]] = {}
        if actor is not None:
            cur = self.conn.execute(
                """
                SELECT id FROM relations
                WHERE (src_id = ? OR dst_id = ?)
                  AND deleted_at IS NULL
                  AND draft_session_id IS NULL
                """,
                [entity_id, entity_id],
            )
            affected_ids = [r[0] for r in cur.fetchall()]
            snapshots = {rid: _relation_audit_dict(self.get(rid)) for rid in affected_ids}
        self.conn.execute(
            """
            UPDATE relations SET deleted_at = ?, updated_at = ?
            WHERE (src_id = ? OR dst_id = ?)
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            """,
            [now(), now(), entity_id, entity_id],
        )
        if actor is not None:
            for rid in affected_ids:
                snap = snapshots[rid]
                record_revision(
                    self.conn,
                    table="relations",
                    row_id=rid,
                    op="soft_delete",
                    before=snap,
                    after=None,
                    actor=actor,
                    scene_id=_scene_for_audit(scene_id, snap.get("scene_ids", [])),
                    commit_id=commit_id,
                )

    def soft_delete_by_scene(
        self,
        scene_id: str,
        *,
        actor: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        """Cascade helper for scene delete.

        Relations that list multiple scenes only lose this ``scene_id`` from
        ``scene_ids`` (other scenes keep the edge). Relations that reference
        exclusively this scene are soft-deleted. Drafts are skipped (see
        ``soft_delete_all_touching`` for rationale).
        """
        # Phase 1 — strip ``scene_id`` from multi-scene rows (do not tombstone).
        strip_ids: list[str] = []
        strip_before: dict[str, dict[str, Any]] = {}
        if actor is not None:
            cur = self.conn.execute(
                """
                SELECT id FROM relations
                WHERE list_contains(scene_ids, ?)
                  AND len(scene_ids) > 1
                  AND deleted_at IS NULL
                  AND draft_session_id IS NULL
                """,
                [scene_id],
            )
            strip_ids = [r[0] for r in cur.fetchall()]
            strip_before = {rid: _relation_audit_dict(self.get(rid)) for rid in strip_ids}
        self.conn.execute(
            """
            UPDATE relations
            SET scene_ids = list_filter(scene_ids, x -> x <> ?),
                updated_at = ?
            WHERE list_contains(scene_ids, ?)
              AND len(scene_ids) > 1
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            """,
            [scene_id, now(), scene_id],
        )
        if actor is not None:
            for rid in strip_ids:
                after_model = self.get(rid)
                record_revision(
                    self.conn,
                    table="relations",
                    row_id=rid,
                    op="update",
                    before=strip_before[rid],
                    after=_relation_audit_dict(after_model),
                    actor=actor,
                    scene_id=scene_id,
                    commit_id=commit_id,
                )

        # Phase 2 — tombstone rows that still reference only this scene.
        affected_ids: list[str] = []
        snapshots: dict[str, dict[str, Any]] = {}
        if actor is not None:
            cur = self.conn.execute(
                """
                SELECT id FROM relations
                WHERE list_contains(scene_ids, ?)
                  AND deleted_at IS NULL
                  AND draft_session_id IS NULL
                """,
                [scene_id],
            )
            affected_ids = [r[0] for r in cur.fetchall()]
            snapshots = {rid: _relation_audit_dict(self.get(rid)) for rid in affected_ids}
        self.conn.execute(
            """
            UPDATE relations SET deleted_at = ?, updated_at = ?
            WHERE list_contains(scene_ids, ?)
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            """,
            [now(), now(), scene_id],
        )
        if actor is not None:
            for rid in affected_ids:
                record_revision(
                    self.conn,
                    table="relations",
                    row_id=rid,
                    op="soft_delete",
                    before=snapshots[rid],
                    after=None,
                    actor=actor,
                    scene_id=scene_id,
                    commit_id=commit_id,
                )
