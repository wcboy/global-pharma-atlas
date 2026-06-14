"""SolutionsRepo — proposals/notes resolving an issue.

Solutions are first-class rows owned by a parent issue. They follow the
same draft sandbox semantics as the rest of the domain (entities/relations/
groups/issues) — see `migrations/0014_draft_columns.sql` and `base.py`'s
draft helpers for the model.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Solution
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
    "issue_id",
    "label",
    "description",
    "status",
    "source_doc_ids",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "citations",
)

_SELECT_COLUMNS: tuple[str, ...] = (
    "id",
    "issue_id",
    "label",
    "description",
    "status",
    "source_doc_ids",
    "created_via",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "draft_session_id",
    "draft_replaces_id",
    "draft_pending_delete",
    "deleted_at",
    "created_at",
    "updated_at",
    "citations",
)
_SELECT_FIELDS = ", ".join(_SELECT_COLUMNS)
_SELECT_FIELDS_S = ", ".join(f"s.{col}" for col in _SELECT_COLUMNS)


class SolutionsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, solution: Solution) -> None:
        self.conn.execute(
            """
            INSERT INTO solutions(
              id, issue_id, label, description, status,
              source_doc_ids, created_via,
              schema_version, attributes, tags, extra,
              draft_session_id, draft_replaces_id, draft_pending_delete,
              deleted_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?, ?, ?, ?)
            """,
            [
                solution.id,
                solution.issue_id,
                solution.label,
                solution.description,
                solution.status,
                solution.source_doc_ids,
                solution.created_via.value,
                solution.schema_version,
                encode_json(solution.attributes),
                solution.tags,
                encode_json(solution.extra),
                solution.draft_session_id,
                solution.draft_replaces_id,
                solution.draft_pending_delete,
                solution.deleted_at,
                solution.created_at,
                solution.updated_at,
            ],
        )
        persist_citations(self, solution.id, solution.citations)

    def get(self, solution_id: str) -> Solution:
        cur = self.conn.execute(
            f"SELECT {_SELECT_FIELDS} FROM solutions WHERE id = ?",
            [solution_id],
        )
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"solution {solution_id!r} not found")
        return Solution.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_issue(self, issue_id: str) -> list[Solution]:
        cur = self.conn.execute(
            f"""
            SELECT {_SELECT_FIELDS} FROM solutions
            WHERE issue_id = ?
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            ORDER BY created_at
            """,
            [issue_id],
        )
        rows = cur.fetchall()
        return [
            Solution.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def list_alive_by_scene(self, scene_id: str) -> list[Solution]:
        """Every committed (non-draft, non-deleted) solution whose parent
        issue belongs to the given scene. Used by the agent's
        `get_graph_snapshot` to inventory solutions scene-wide without
        chaining one `list_by_issue` call per issue."""
        cur = self.conn.execute(
            f"""
            SELECT {_SELECT_FIELDS_S}
            FROM solutions s
            JOIN issues i ON i.id = s.issue_id
            WHERE i.scene_id = ?
              AND s.deleted_at IS NULL
              AND s.draft_session_id IS NULL
              AND i.deleted_at IS NULL
              AND i.draft_session_id IS NULL
            ORDER BY s.created_at
            """,
            [scene_id],
        )
        rows = cur.fetchall()
        return [
            Solution.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def update(
        self,
        solution_id: str,
        *,
        label: str | None = None,
        description: str | None = None,
        status: str | None = None,
        attributes: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        if label is not None:
            updates.append("label = ?")
            params.append(label)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if status is not None:
            updates.append("status = ?")
            params.append(status)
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
        params.append(solution_id)
        self.conn.execute(f"UPDATE solutions SET {', '.join(updates)} WHERE id = ?", params)

    def soft_delete(self, solution_id: str) -> None:
        self.conn.execute(
            "UPDATE solutions SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), solution_id],
        )

    def soft_delete_by_issue(self, issue_id: str) -> None:
        """Cascade helper: when an issue is hard-deleted (or its scene torn
        down), its committed alive solutions are soft-deleted in lockstep.
        Drafts are intentionally skipped."""
        self.conn.execute(
            """
            UPDATE solutions SET deleted_at = ?, updated_at = ?
            WHERE issue_id = ?
              AND deleted_at IS NULL
              AND draft_session_id IS NULL
            """,
            [now(), now(), issue_id],
        )

    def list_drafts(self, session_id: str) -> list[Solution]:
        cur, rows = list_session_drafts(self.conn, "solutions", session_id)
        return [
            Solution.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def commit_drafts(self, session_id: str) -> dict[str, int]:
        return commit_session_drafts(self.conn, "solutions", _COPY_FIELDS, session_id)

    def discard_drafts(self, session_id: str) -> int:
        return discard_session_drafts(self.conn, "solutions", session_id)
