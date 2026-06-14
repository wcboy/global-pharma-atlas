"""Shared citation persistence helpers."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from bot050.persistence.models import Citation
from bot050.persistence.repositories.base import encode_json, record_revision, serialize_for_audit

_REPO_TABLES = {
    "EntitiesRepo": "entities",
    "RelationsRepo": "relations",
    "IssuesRepo": "issues",
    "SolutionsRepo": "solutions",
    "EvidenceFactsRepo": "evidence_facts",
}


def _table_for_repo(repo: Any) -> str:
    table = _REPO_TABLES.get(type(repo).__name__)
    if table is None:
        raise TypeError(f"unsupported citation repository: {type(repo).__name__}")
    return table


def _validate_citations(citations: Iterable[Citation]) -> list[Citation]:
    validated: list[Citation] = []
    for raw in citations:
        citation = raw if isinstance(raw, Citation) else Citation.model_validate(raw)
        if not citation.doc_id.strip():
            raise ValueError("citation doc_id must not be empty")
        if (
            citation.offset_start is not None
            and citation.offset_end is not None
            and citation.offset_start > citation.offset_end
        ):
            raise ValueError("citation offset_start must be <= offset_end")
        validated.append(citation)
    return validated


def _audit_dict(model: Any) -> dict[str, Any]:
    raw = model.model_dump(mode="json")
    raw.pop("embedding", None)
    return serialize_for_audit(raw)


def persist_citations(
    repo: Any,
    row_id: str,
    citations: Iterable[Citation],
    *,
    actor: str | None = None,
    scene_id: str | None = None,
    commit_id: str | None = None,
) -> None:
    """Persist validated citations for one domain row.

    The helper owns only the `citations` column. `source_refs` is intentionally
    left untouched because callers read it as a value derived from citations.
    """
    table = _table_for_repo(repo)
    validated = _validate_citations(citations)
    before = _audit_dict(repo.get(row_id)) if actor is not None else None

    repo.conn.execute(
        f"UPDATE {table} SET citations = ?::JSON WHERE id = ?",
        [encode_json([citation.model_dump() for citation in validated]), row_id],
    )

    if actor is not None:
        record_revision(
            repo.conn,
            table=table,
            row_id=row_id,
            op="update",
            before=before,
            after=_audit_dict(repo.get(row_id)),
            actor=actor,
            scene_id=scene_id,
            commit_id=commit_id,
        )
