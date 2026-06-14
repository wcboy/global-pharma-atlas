"""Domain-model → API-read DTO mappers, shared across the ``routes/`` blueprint.

Routes import the entity-specific mapper they need (typically aliased as
``_to_read``) instead of redefining identical bodies per file or cross-importing
from sibling routes.

Out of scope (each owns its own ``*_to_read`` for now):
- ``agents.AgentSession`` — domain shape still in flux.
- ``evidence_facts.*`` — untracked WIP; folds in here once that branch lands.
"""

from __future__ import annotations

from bot050.api.schemas.actor_types import ActorTypeRead
from bot050.api.schemas.attachments import AttachmentRead
from bot050.api.schemas.documents import DocumentRead
from bot050.api.schemas.entities import EntityRead
from bot050.api.schemas.groups import GroupRead
from bot050.api.schemas.ingestion import IngestionJobRead
from bot050.api.schemas.issues import IssueRead, SolutionRead
from bot050.api.schemas.narratives import NarrativeRead
from bot050.api.schemas.relations import RelationRead
from bot050.api.schemas.revisions import RevisionRead
from bot050.persistence.models import (
    ActorTypeRecord,
    Attachment,
    Document,
    Entity,
    Group,
    IngestionJob,
    Issue,
    Narrative,
    Relation,
    Revision,
    Solution,
)


def entity_to_read(entity: Entity) -> EntityRead:
    return EntityRead(
        id=entity.id,
        label=entity.label,
        node_kind=entity.node_kind,
        actor_type=entity.actor_type,
        description_short=entity.description_short,
        aliases=entity.aliases,
        source_refs=entity.source_refs,
        created_via=entity.created_via,
        attributes=entity.attributes,
        tags=entity.tags,
        extra=entity.extra,
        sub_entity_ids=entity.sub_entity_ids,
        secondary_actor_types=entity.secondary_actor_types,
        citations=entity.citations,
        verified=entity.verified,
        verified_by=entity.verified_by,
        verified_at=entity.verified_at,
        schema_version=entity.schema_version,
        created_at=entity.created_at,
        updated_at=entity.updated_at,
    )


def group_to_read(g: Group) -> GroupRead:
    return GroupRead(
        id=g.id,
        label=g.label,
        member_node_ids=g.member_node_ids,
        scene_ids=g.scene_ids,
        description=g.description,
        semantic_type=g.semantic_type,
        source_refs=g.source_refs,
        created_via=g.created_via,
        attributes=g.attributes,
        tags=g.tags,
        extra=g.extra,
        schema_version=g.schema_version,
        created_at=g.created_at,
        updated_at=g.updated_at,
    )


def relation_to_read(relation: Relation) -> RelationRead:
    return RelationRead(
        id=relation.id,
        src_id=relation.src_id,
        dst_id=relation.dst_id,
        scene_ids=relation.scene_ids,
        label=relation.label,
        interaction_type=relation.interaction_type,
        direction=relation.direction,
        description_short=relation.description_short,
        source_refs=relation.source_refs,
        created_via=relation.created_via,
        attributes=relation.attributes,
        tags=relation.tags,
        extra=relation.extra,
        citations=relation.citations,
        schema_version=relation.schema_version,
        created_at=relation.created_at,
        updated_at=relation.updated_at,
    )


def solution_to_read(solution: Solution) -> SolutionRead:
    return SolutionRead(
        id=solution.id,
        issue_id=solution.issue_id,
        label=solution.label,
        description=solution.description,
        status=solution.status,
        source_doc_ids=solution.source_doc_ids,
        source_refs=solution.source_refs,
        created_via=solution.created_via,
        attributes=solution.attributes,
        tags=solution.tags,
        extra=solution.extra,
        citations=solution.citations,
        schema_version=solution.schema_version,
        created_at=solution.created_at,
        updated_at=solution.updated_at,
    )


def issue_to_read(issue: Issue, solutions: list[Solution] | None = None) -> IssueRead:
    return IssueRead(
        id=issue.id,
        scene_id=issue.scene_id,
        label=issue.label,
        severity=issue.severity,
        status=issue.status,
        description=issue.description,
        anchored_entity_ids=issue.anchored_entity_ids,
        anchored_relation_ids=issue.anchored_relation_ids,
        source_doc_ids=issue.source_doc_ids,
        resolution_notes=issue.resolution_notes,
        source_refs=issue.source_refs,
        created_via=issue.created_via,
        attributes=issue.attributes,
        tags=issue.tags,
        extra=issue.extra,
        citations=issue.citations,
        solutions=[solution_to_read(solution) for solution in solutions or []],
        schema_version=issue.schema_version,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


def document_to_read(d: Document) -> DocumentRead:
    return DocumentRead(
        id=d.id,
        filename=d.filename,
        mime_type=d.mime_type,
        ingestor_used=d.ingestor_used,
        text_extracted=d.text_extracted,
        language=d.language,
        scene_id=d.scene_id,
        schema_version=d.schema_version,
        attributes=d.attributes,
        extra=d.extra,
        uploaded_at=d.uploaded_at,
    )


def narrative_to_read(n: Narrative) -> NarrativeRead:
    return NarrativeRead(
        id=n.id,
        parent_type=n.parent_type,
        parent_id=n.parent_id,
        scene_id=n.scene_id,
        text=n.text,
        source_ref=n.source_ref,
        content_hash=n.content_hash,
        schema_version=n.schema_version,
        attributes=n.attributes,
        extra=n.extra,
        extracted_at=n.extracted_at,
    )


def ingestion_job_to_read(job: IngestionJob) -> IngestionJobRead:
    return IngestionJobRead(
        id=job.id,
        document_id=job.document_id,
        scene_id=job.scene_id,
        trigger_mode=job.trigger_mode,
        status=job.status,
        result=job.result,
        error=job.error,
        llm_provider=job.llm_provider,
        llm_token_in=job.llm_token_in,
        llm_token_out=job.llm_token_out,
        attributes=job.attributes,
        extra=job.extra,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
    )


def attachment_to_read(att: Attachment) -> AttachmentRead:
    return AttachmentRead(
        id=att.id,
        scene_id=att.scene_id,
        filename=att.filename,
        mime_type=att.mime_type,
        size_bytes=att.size_bytes,
        sha256=att.sha256,
        uploaded_at=att.uploaded_at,
    )


def revision_to_read(rev: Revision) -> RevisionRead:
    return RevisionRead(
        id=rev.id,
        table_name=rev.table_name,
        row_id=rev.row_id,
        op=rev.op,
        before_json=rev.before_json,
        after_json=rev.after_json,
        actor=rev.actor,
        scene_id=rev.scene_id,
        commit_id=rev.commit_id,
        recorded_at=rev.recorded_at,
    )


def actor_type_to_read(a: ActorTypeRecord) -> ActorTypeRead:
    return ActorTypeRead(
        type_key=a.type_key,
        display_name=a.display_name,
        default_color=a.default_color,
        default_shape=a.default_shape,
        is_builtin=a.is_builtin,
        attributes=a.attributes,
        extra=a.extra,
        created_at=a.created_at,
    )


__all__ = [
    "actor_type_to_read",
    "attachment_to_read",
    "document_to_read",
    "entity_to_read",
    "group_to_read",
    "ingestion_job_to_read",
    "issue_to_read",
    "narrative_to_read",
    "relation_to_read",
    "revision_to_read",
    "solution_to_read",
]
