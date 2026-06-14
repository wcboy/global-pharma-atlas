"""EvidenceFactsRepo — scene-scoped trace cards for source facts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import EvidenceFact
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
    "fact_type",
    "subject_label",
    "predicate",
    "object_text",
    "metric_key",
    "value",
    "value_text",
    "unit",
    "time_period",
    "geography",
    "material_type",
    "confidence",
    "description",
    "source_doc_ids",
    "linked_entity_ids",
    "linked_relation_ids",
    "linked_issue_ids",
    "linked_solution_ids",
    "created_via",
    "schema_version",
    "attributes",
    "tags",
    "extra",
    "citations",
)

_SELECT_COLUMNS: tuple[str, ...] = (
    "id",
    "scene_id",
    "fact_type",
    "subject_label",
    "predicate",
    "object_text",
    "metric_key",
    "value",
    "value_text",
    "unit",
    "time_period",
    "geography",
    "material_type",
    "confidence",
    "description",
    "source_doc_ids",
    "linked_entity_ids",
    "linked_relation_ids",
    "linked_issue_ids",
    "linked_solution_ids",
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


class EvidenceFactsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, fact: EvidenceFact) -> None:
        self.conn.execute(
            """
            INSERT INTO evidence_facts(
              id, scene_id, fact_type, subject_label, predicate, object_text,
              metric_key, value, value_text, unit, time_period, geography,
              material_type, confidence, description, source_doc_ids,
              linked_entity_ids, linked_relation_ids, linked_issue_ids,
              linked_solution_ids, created_via, schema_version, attributes,
              tags, extra, draft_session_id, draft_replaces_id,
              draft_pending_delete, deleted_at, created_at, updated_at
            ) VALUES (
              ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
              ?, ?, ?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?, ?, ?, ?
            )
            """,
            [
                fact.id,
                fact.scene_id,
                fact.fact_type,
                fact.subject_label,
                fact.predicate,
                fact.object_text,
                fact.metric_key,
                fact.value,
                fact.value_text,
                fact.unit,
                fact.time_period,
                fact.geography,
                fact.material_type,
                fact.confidence,
                fact.description,
                fact.source_doc_ids,
                fact.linked_entity_ids,
                fact.linked_relation_ids,
                fact.linked_issue_ids,
                fact.linked_solution_ids,
                fact.created_via.value,
                fact.schema_version,
                encode_json(fact.attributes),
                fact.tags,
                encode_json(fact.extra),
                fact.draft_session_id,
                fact.draft_replaces_id,
                fact.draft_pending_delete,
                fact.deleted_at,
                fact.created_at,
                fact.updated_at,
            ],
        )
        persist_citations(self, fact.id, fact.citations)

    def get(self, fact_id: str) -> EvidenceFact:
        cur = self.conn.execute(
            f"SELECT {_SELECT_FIELDS} FROM evidence_facts WHERE id = ?",
            [fact_id],
        )
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"evidence_fact {fact_id!r} not found")
        return EvidenceFact.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_scene(
        self,
        scene_id: str,
        *,
        fact_type: str | None = None,
        metric_key: str | None = None,
    ) -> list[EvidenceFact]:
        clauses = [
            "scene_id = ?",
            "deleted_at IS NULL",
            "draft_session_id IS NULL",
        ]
        params: list[Any] = [scene_id]
        if fact_type is not None:
            clauses.append("fact_type = ?")
            params.append(fact_type)
        if metric_key is not None:
            clauses.append("metric_key = ?")
            params.append(metric_key)
        cur = self.conn.execute(
            f"""
            SELECT {_SELECT_FIELDS} FROM evidence_facts
            WHERE {" AND ".join(clauses)}
            ORDER BY created_at
            """,
            params,
        )
        rows = cur.fetchall()
        return [
            EvidenceFact.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))
            for row in rows
        ]

    def list_drafts(self, session_id: str) -> list[EvidenceFact]:
        cur, rows = list_session_drafts(self.conn, "evidence_facts", session_id)
        return [
            EvidenceFact.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))
            for row in rows
        ]

    def commit_drafts(self, session_id: str) -> dict[str, int]:
        return commit_session_drafts(self.conn, "evidence_facts", _COPY_FIELDS, session_id)

    def discard_drafts(self, session_id: str) -> int:
        return discard_session_drafts(self.conn, "evidence_facts", session_id)

    def soft_delete(self, fact_id: str) -> None:
        self.conn.execute(
            "UPDATE evidence_facts SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), fact_id],
        )
