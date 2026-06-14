"""IssuesRepo — scene-scoped CRUD for the 'policy-implementation problem' table.

`list_by_scene` filters drafts. The agent's draft view is reachable via
`list_drafts(session_id)`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Issue
from bot050.persistence.repositories.base import (
    NotFoundError,
    commit_session_drafts,
    discard_session_drafts,
    encode_json,
    list_session_drafts,
    now,
    row_to_dict,
)
from bot050.services.citations import persist_citations

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("attributes", "extra", "citations")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}, "citations": []}

_COPY_FIELDS: tuple[str, ...] = (
    "scene_id",
    "label",
    "severity",
    "status",
    "description",
    "anchored_entity_ids",
    "anchored_relation_ids",
    "source_doc_ids",
    "resolution_notes",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "citations",
)

_SELECT_COLUMNS: tuple[str, ...] = (
    "id",
    "scene_id",
    "label",
    "severity",
    "status",
    "description",
    "anchored_entity_ids",
    "anchored_relation_ids",
    "source_doc_ids",
    "resolution_notes",
    "created_via",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "deleted_at",
    "created_at",
    "updated_at",
    "draft_session_id",
    "draft_replaces_id",
    "draft_pending_delete",
    "citations",
)
_SELECT_FIELDS = ", ".join(_SELECT_COLUMNS)


class IssuesRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, issue: Issue) -> None:
        self.conn.execute(
            """
            INSERT INTO issues(
              id, scene_id, label, severity, status, description,
              anchored_entity_ids, anchored_relation_ids, source_doc_ids,
              resolution_notes, created_via,
              schema_version, attributes, tags, extra,
              deleted_at, created_at, updated_at,
              draft_session_id, draft_replaces_id, draft_pending_delete
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?, ?, ?, ?)
            """,
            [
                issue.id,
                issue.scene_id,
                issue.label,
                issue.severity.value,
                issue.status.value,
                issue.description,
                issue.anchored_entity_ids,
                issue.anchored_relation_ids,
                issue.source_doc_ids,
                issue.resolution_notes,
                issue.created_via.value,
                issue.schema_version,
                encode_json(issue.attributes),
                issue.tags,
                encode_json(issue.extra),
                issue.deleted_at,
                issue.created_at,
                issue.updated_at,
                issue.draft_session_id,
                issue.draft_replaces_id,
                issue.draft_pending_delete,
            ],
        )
        persist_citations(self, issue.id, issue.citations)

    def get(self, issue_id: str) -> Issue:
        cur = self.conn.execute(f"SELECT {_SELECT_FIELDS} FROM issues WHERE id = ?", [issue_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"issue {issue_id!r} not found")
        return Issue.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_scene(self, scene_id: str) -> list[Issue]:
        cur = self.conn.execute(
            f"""
            SELECT {_SELECT_FIELDS} FROM issues
            WHERE scene_id = ?
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            ORDER BY
              CASE severity
                WHEN 'critical' THEN 0
                WHEN 'high' THEN 1
                WHEN 'medium' THEN 2
                WHEN 'low' THEN 3
                ELSE 4
              END,
              created_at
            """,
            [scene_id],
        )
        rows = cur.fetchall()
        return [
            Issue.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_drafts(self, session_id: str) -> list[Issue]:
        cur, rows = list_session_drafts(self.conn, "issues", session_id)
        return [
            Issue.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def commit_drafts(self, session_id: str) -> dict[str, int]:
        return commit_session_drafts(self.conn, "issues", _COPY_FIELDS, session_id)

    def discard_drafts(self, session_id: str) -> int:
        return discard_session_drafts(self.conn, "issues", session_id)

    def update(
        self,
        issue_id: str,
        *,
        label: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        description: str | None = None,
        anchored_entity_ids: list[str] | None = None,
        anchored_relation_ids: list[str] | None = None,
        source_doc_ids: list[str] | None = None,
        resolution_notes: str | None = None,
        attributes: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        if label is not None:
            updates.append("label = ?")
            params.append(label)
        if severity is not None:
            updates.append("severity = ?")
            params.append(severity)
        if status is not None:
            updates.append("status = ?")
            params.append(status)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if anchored_entity_ids is not None:
            updates.append("anchored_entity_ids = ?")
            params.append(anchored_entity_ids)
        if anchored_relation_ids is not None:
            updates.append("anchored_relation_ids = ?")
            params.append(anchored_relation_ids)
        if source_doc_ids is not None:
            updates.append("source_doc_ids = ?")
            params.append(source_doc_ids)
        if resolution_notes is not None:
            updates.append("resolution_notes = ?")
            params.append(resolution_notes)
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
        params.append(issue_id)
        self.conn.execute(f"UPDATE issues SET {', '.join(updates)} WHERE id = ?", params)

    def soft_delete(self, issue_id: str) -> None:
        self.conn.execute(
            "UPDATE issues SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), issue_id],
        )

    def soft_delete_by_scene(self, scene_id: str) -> None:
        """Cascade helper: soft-delete every committed alive issue in the
        scene. Drafts are intentionally skipped."""
        self.conn.execute(
            """
            UPDATE issues SET deleted_at = ?, updated_at = ?
            WHERE scene_id = ?
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            """,
            [now(), now(), scene_id],
        )
