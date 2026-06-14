"""/api/scenes/{scene_id}/facts — Evidence/Fact read API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query

from bot050.api.dependencies import get_conn
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.evidence_facts import EvidenceFactRead
from bot050.persistence.models import EvidenceFact
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/scenes/{scene_id}/facts", tags=["evidence-facts"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


def _to_read(fact: EvidenceFact) -> EvidenceFactRead:
    return EvidenceFactRead(
        id=fact.id,
        scene_id=fact.scene_id,
        fact_type=fact.fact_type,
        subject_label=fact.subject_label,
        predicate=fact.predicate,
        object_text=fact.object_text,
        metric_key=fact.metric_key,
        value=fact.value,
        value_text=fact.value_text,
        unit=fact.unit,
        time_period=fact.time_period,
        geography=fact.geography,
        material_type=fact.material_type,
        confidence=fact.confidence,
        description=fact.description,
        source_doc_ids=fact.source_doc_ids,
        source_refs=fact.source_refs,
        linked_entity_ids=fact.linked_entity_ids,
        linked_relation_ids=fact.linked_relation_ids,
        linked_issue_ids=fact.linked_issue_ids,
        linked_solution_ids=fact.linked_solution_ids,
        created_via=fact.created_via,
        attributes=fact.attributes,
        tags=fact.tags,
        extra=fact.extra,
        citations=fact.citations,
        schema_version=fact.schema_version,
        created_at=fact.created_at,
        updated_at=fact.updated_at,
    )


@router.get("", response_model=ListResponse[EvidenceFactRead])
def list_evidence_facts(
    scene_id: str,
    conn: ConnDep,
    fact_type: str | None = Query(default=None),
    metric_key: str | None = Query(default=None),
) -> ListResponse[EvidenceFactRead]:
    assert_scene_alive(conn, scene_id)
    repo = EvidenceFactsRepo(conn)
    return ListResponse[EvidenceFactRead](
        items=[
            _to_read(fact)
            for fact in repo.list_by_scene(scene_id, fact_type=fact_type, metric_key=metric_key)
        ]
    )
