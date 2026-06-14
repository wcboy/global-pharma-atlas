"""GroupsRepo — dashed-boundary regions over multiple entities, scene-scoped.

`list_by_scene` filters drafts. The agent's draft view is reachable via
`list_drafts(session_id)`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Group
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

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.types import GroupSemanticType

_JSON_FIELDS = ("attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}}


def _group_audit_dict(group: Group) -> dict[str, Any]:
    return serialize_for_audit(group.model_dump(mode="json"))


def _scene_for_audit(scene_id: str | None, scene_ids: list[str]) -> str | None:
    if scene_id is not None:
        return scene_id
    return scene_ids[0] if scene_ids else None


_COPY_FIELDS: tuple[str, ...] = (
    "label",
    "member_node_ids",
    "scene_ids",
    "description",
    "semantic_type",
    "source_refs",
    "schema_version",
    "attributes",
    "tags",
    "extra",
)


class GroupsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(
        self,
        group: Group,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO groups(
              id, label, member_node_ids, scene_ids, description, semantic_type,
              source_refs, created_via,
              schema_version, attributes, tags, extra,
              deleted_at, created_at, updated_at,
              draft_session_id, draft_replaces_id, draft_pending_delete
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?, ?, ?, ?)
            """,
            [
                group.id,
                group.label,
                group.member_node_ids,
                group.scene_ids,
                group.description,
                group.semantic_type.value,
                group.source_refs,
                group.created_via.value,
                group.schema_version,
                encode_json(group.attributes),
                group.tags,
                encode_json(group.extra),
                group.deleted_at,
                group.created_at,
                group.updated_at,
                group.draft_session_id,
                group.draft_replaces_id,
                group.draft_pending_delete,
            ],
        )
        if actor is not None and group.draft_session_id is None:
            record_revision(
                self.conn,
                table="groups",
                row_id=group.id,
                op="insert",
                before=None,
                after=_group_audit_dict(group),
                actor=actor,
                scene_id=_scene_for_audit(scene_id, group.scene_ids),
                commit_id=commit_id,
            )

    def get(self, group_id: str) -> Group:
        cur = self.conn.execute("SELECT * FROM groups WHERE id = ?", [group_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"group {group_id!r} not found")
        return Group.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_scene(self, scene_id: str) -> list[Group]:
        cur = self.conn.execute(
            """
            SELECT * FROM groups
            WHERE list_contains(scene_ids, ?)
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            ORDER BY created_at
            """,
            [scene_id],
        )
        rows = cur.fetchall()
        return [
            Group.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_drafts(self, session_id: str) -> list[Group]:
        cur, rows = list_session_drafts(self.conn, "groups", session_id)
        return [
            Group.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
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
            "groups",
            _COPY_FIELDS,
            session_id,
            actor=actor,
            scene_id=scene_id,
            audit_json_fields=_JSON_FIELDS,
            audit_json_defaults=_JSON_DEFAULTS,
            commit_id=commit_id,
        )

    def discard_drafts(self, session_id: str) -> int:
        return discard_session_drafts(self.conn, "groups", session_id)

    def update(
        self,
        group_id: str,
        *,
        label: str | None = None,
        description: str | None = None,
        member_node_ids: list[str] | None = None,
        semantic_type: GroupSemanticType | None = None,
        attributes: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        if label is not None:
            updates.append("label = ?")
            params.append(label)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if member_node_ids is not None:
            updates.append("member_node_ids = ?")
            params.append(member_node_ids)
        if semantic_type is not None:
            updates.append("semantic_type = ?")
            params.append(semantic_type.value)
        if attributes is not None:
            updates.append("attributes = ?::JSON")
            params.append(encode_json(attributes))
        if tags is not None:
            updates.append("tags = ?")
            params.append(tags)
        if not updates:
            return
        before_model = self.get(group_id) if actor is not None else None
        updates.append("updated_at = ?")
        params.append(now())
        params.append(group_id)
        self.conn.execute(f"UPDATE groups SET {', '.join(updates)} WHERE id = ?", params)
        if actor is not None:
            after_model = self.get(group_id)
            record_revision(
                self.conn,
                table="groups",
                row_id=group_id,
                op="update",
                before=_group_audit_dict(before_model) if before_model else None,
                after=_group_audit_dict(after_model),
                actor=actor,
                scene_id=_scene_for_audit(scene_id, after_model.scene_ids),
                commit_id=commit_id,
            )

    def soft_delete(
        self,
        group_id: str,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        before = _group_audit_dict(self.get(group_id)) if actor is not None else None
        self.conn.execute(
            "UPDATE groups SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), group_id],
        )
        if actor is not None:
            record_revision(
                self.conn,
                table="groups",
                row_id=group_id,
                op="soft_delete",
                before=before,
                after=None,
                actor=actor,
                scene_id=_scene_for_audit(scene_id, before["scene_ids"] if before else []),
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

        Groups that list multiple scenes only lose this ``scene_id`` from
        ``scene_ids``. Groups that belong exclusively to this scene are
        soft-deleted. Drafts are skipped.
        """
        strip_ids: list[str] = []
        strip_before: dict[str, dict[str, Any]] = {}
        if actor is not None:
            cur = self.conn.execute(
                """
                SELECT id FROM groups
                WHERE list_contains(scene_ids, ?)
                  AND len(scene_ids) > 1
                  AND deleted_at IS NULL
                  AND draft_session_id IS NULL
                """,
                [scene_id],
            )
            strip_ids = [r[0] for r in cur.fetchall()]
            strip_before = {gid: _group_audit_dict(self.get(gid)) for gid in strip_ids}
        self.conn.execute(
            """
            UPDATE groups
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
            for gid in strip_ids:
                after_model = self.get(gid)
                record_revision(
                    self.conn,
                    table="groups",
                    row_id=gid,
                    op="update",
                    before=strip_before[gid],
                    after=_group_audit_dict(after_model),
                    actor=actor,
                    scene_id=scene_id,
                    commit_id=commit_id,
                )

        affected_ids: list[str] = []
        snapshots: dict[str, dict[str, Any]] = {}
        if actor is not None:
            cur = self.conn.execute(
                """
                SELECT id FROM groups
                WHERE list_contains(scene_ids, ?)
                  AND deleted_at IS NULL
                  AND draft_session_id IS NULL
                """,
                [scene_id],
            )
            affected_ids = [r[0] for r in cur.fetchall()]
            snapshots = {gid: _group_audit_dict(self.get(gid)) for gid in affected_ids}
        self.conn.execute(
            """
            UPDATE groups SET deleted_at = ?, updated_at = ?
            WHERE list_contains(scene_ids, ?)
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            """,
            [now(), now(), scene_id],
        )
        if actor is not None:
            for gid in affected_ids:
                record_revision(
                    self.conn,
                    table="groups",
                    row_id=gid,
                    op="soft_delete",
                    before=snapshots[gid],
                    after=None,
                    actor=actor,
                    scene_id=scene_id,
                    commit_id=commit_id,
                )
