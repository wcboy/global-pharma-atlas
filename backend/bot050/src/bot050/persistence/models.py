"""Pydantic v2 models that mirror the DDL.

Every persistent table has a corresponding model. `ExtensibleBase` carries
the fields shared by all "domain" tables: schema_version, attributes/tags/
extra (extensibility hooks), deleted_at (soft-delete), and timestamps.

Conversion to/from DuckDB rows lives in the repository layer
(`repositories/base.py`); models stay storage-agnostic.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # pydantic needs runtime access to datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from bot050.persistence.types import (
    AgentRole,
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
    IssueStatus,
    JobStatus,
    NodeKind,
    ParentType,
    Severity,
    TriggerMode,
)


def _source_refs_from_citations(citations: list[Citation]) -> list[str]:
    return sorted({citation.doc_id for citation in citations})


class Citation(BaseModel):
    """Cite-1: source-text anchor for an agent-extracted fact.

    Carried as a list on entities/relations/issues/solutions so the future
    ``📑 引用原文`` UI can jump from a row back to the document segment
    that backed the assertion. ``offset_start`` / ``offset_end`` are
    character offsets into the parent document's extracted text when
    available; ``note`` is an optional free-text comment from the agent.
    """

    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(description="Attachment or document id this citation points at.")
    snippet: str = Field(
        description="The literal source text that backs the claim. Keep under ~500 chars."
    )
    offset_start: int | None = None
    offset_end: int | None = None
    note: str | None = None
    anchor_id: str | None = None
    source_title: str | None = None
    source_path: str | None = None
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    quote_hash: str | None = None
    evidence_role: Literal[
        "relation_evidence",
        "issue_problem_evidence",
        "solution_evidence",
        "fact_evidence",
        "mechanism_bridge",
    ] | None = None


class ExtensibleBase(BaseModel):
    """Base for every domain row that supports extensibility + soft-delete."""

    model_config = ConfigDict(extra="forbid")

    id: str
    schema_version: int = 1
    attributes: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DraftableMixin(BaseModel):
    """Adds the agent-sandbox draft columns. Mixed into every table the
    agent can author rows in: entities, relations, groups, issues, solutions.

    `draft_session_id` NULL means the row is committed/live. NOT NULL means
    the row only exists in that agent_session's draft layer.

    `draft_replaces_id` together with `draft_pending_delete` encodes the
    copy-on-write update/delete operations — see migration 0014 for the
    semantics.
    """

    draft_session_id: str | None = None
    draft_replaces_id: str | None = None
    draft_pending_delete: bool = False


class Scene(ExtensibleBase):
    name: str
    description: str | None = None


class ActorTypeRecord(BaseModel):
    """Controlled-vocabulary row; lighter than ExtensibleBase (no soft-delete)."""

    model_config = ConfigDict(extra="forbid")

    type_key: str
    display_name: str
    default_color: str | None = None
    default_shape: str = "rect"
    is_builtin: bool = True
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class Entity(ExtensibleBase, DraftableMixin):
    label: str
    # NodeKind refactor — the top-level ontology axis. Defaults to
    # `actor` so legacy entities without an explicit kind read as actors.
    # `actor_type` below is only meaningful when `node_kind == ACTOR`;
    # for instrument/platform we set actor_type='other'. See
    # `docs/proposals/NODEKIND_REFACTOR.md`.
    node_kind: NodeKind = NodeKind.ACTOR
    actor_type: str
    description_short: str | None = None
    aliases: list[str] = Field(default_factory=list)
    created_via: CreatedVia
    embedding: bytes | None = None
    # Slice H.2 — IDs of more-specific Entity rows nested under this one.
    # Parent stays the abstract concept ("大型跨国药企"); children are
    # specific instances ("辉瑞", "默沙东"). Children are independent
    # Entity rows; this list is the parent→children pointer.
    sub_entity_ids: list[str] = Field(default_factory=list)
    # Slice N — supplemental actor classifications. Use case: 患者组织
    # is primarily an `association` (so the canvas inherits the
    # association color/shape), but also reads as `patient` from a
    # stakeholder-mapping perspective. The PRIMARY axis stays in
    # `actor_type` (drives layout, color, parent/child consistency,
    # palette grouping); secondaries are supplemental tags rendered as
    # small chips. Order is preserved; duplicates of `actor_type` should
    # be filtered by callers (validation lives in the API/agent layer).
    secondary_actor_types: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    # A3b — human ground-truth approval. Tri-tuple: (verified, verified_by,
    # verified_at) is either all-set (TRUE, "user", ts) or all-cleared
    # (FALSE, None, None). Un-verifying resets all three so we never carry
    # stale "approved by Alice in March" alongside verified=False.
    verified: bool = False
    verified_by: str | None = None
    verified_at: datetime | None = None

    @computed_field
    @property
    def source_refs(self) -> list[str]:
        return _source_refs_from_citations(self.citations)


class Relation(ExtensibleBase, DraftableMixin):
    src_id: str
    dst_id: str
    scene_ids: list[str] = Field(default_factory=list)
    label: str
    interaction_type: EdgeType
    direction: Direction = Direction.DIRECTED
    description_short: str | None = None
    created_via: CreatedVia
    embedding: bytes | None = None
    citations: list[Citation] = Field(default_factory=list)

    @computed_field
    @property
    def source_refs(self) -> list[str]:
        return _source_refs_from_citations(self.citations)


class Group(ExtensibleBase, DraftableMixin):
    label: str
    member_node_ids: list[str] = Field(default_factory=list)
    scene_ids: list[str] = Field(default_factory=list)
    description: str | None = None
    semantic_type: GroupSemanticType
    source_refs: list[str] = Field(default_factory=list)
    created_via: CreatedVia


class Narrative(BaseModel):
    """Narratives are append-only with content_hash dedup; no full ExtensibleBase."""

    model_config = ConfigDict(extra="forbid")

    id: str
    parent_type: ParentType
    parent_id: str
    scene_id: str | None = None
    text: str
    source_ref: str | None = None
    content_hash: str | None = None
    schema_version: int = 1
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    embedding: bytes | None = None
    extracted_at: datetime
    deleted_at: datetime | None = None


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    filename: str
    mime_type: str | None = None
    ingestor_used: str | None = None
    file_path: str | None = None
    text_extracted: str | None = None
    language: str | None = None
    scene_id: str | None = None
    schema_version: int = 1
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    uploaded_at: datetime
    deleted_at: datetime | None = None
    # A3a: OCR provenance. ocr_used=True means text_extracted came from
    # an OCR pipeline (PdfOcrIngestor / OcrIngestor) rather than direct
    # text extraction; ocr_confidence is the page-averaged scalar (None
    # when the row was not OCR'd).
    ocr_used: bool = False
    ocr_confidence: float | None = None


class Attachment(BaseModel):
    """File uploaded via the chat panel for agent consumption.

    Distinct from Document: attachments live on disk under a scene-scoped
    folder and are read on demand by the agent's `read_attachment` tool
    (Slice B). Documents feed DocumentIngest's one-shot extraction
    pipeline and are never touched again at runtime.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    scene_id: str
    filename: str
    mime_type: str | None = None
    size_bytes: int
    sha256: str
    # Relative to settings.attachments_root, e.g.
    # "scenes/<scene_id>/attachments/<id>.pdf". Stored relative so the
    # data directory can move without rewriting rows.
    storage_path: str
    uploaded_at: datetime
    deleted_at: datetime | None = None


class SceneMemory(BaseModel):
    """Per-scene (or global-template) directive for the agent.

    Phase C Slice C.5. Read by `build_system_prompt` and injected as
    `# 场景规则` so the agent honors user-stated preferences (e.g.
    extraction granularity) across sessions. ``scope='global'`` rows
    are templates copied into new scenes at creation time; the live
    per-turn injection only reads ``scope='scene'`` rows for the
    active scene.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    scope: str  # 'global' | 'scene'
    scene_id: str | None = None
    kind: str  # 'rule' | 'glossary' | 'fact'
    text: str
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None


class Revision(BaseModel):
    """Audit-log row for entity/relation/group writes.

    Phase C Slice F. Every write flowing through the repo layer is
    expected to drop a Revision row so the UI can render a per-item
    history timeline AND a per-scene recent-changes feed. The producer
    fills both `before_json` (snapshot before the write) and
    `after_json` (snapshot after) where applicable; insert/soft_delete
    leave one of them null per the table schema's design notes.

    `commit_id` (added in migration 0031) groups multiple revisions
    that landed atomically as one logical commit (an agent
    commit_drafts batch). Null for individual manual edits that
    weren't routed through a commit-allocating call site — the read
    path treats those as standalone single-revision entries.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    table_name: str  # 'entities' | 'relations' | 'groups' | future
    row_id: str
    op: str  # 'insert' | 'update' | 'soft_delete' | 'restore' | future
    before_json: dict[str, Any] | None = None
    after_json: dict[str, Any] | None = None
    actor: str  # 'user' | 'agent:<session_id>' | 'system' | future
    scene_id: str | None = None
    commit_id: str | None = None
    recorded_at: datetime


class Commit(BaseModel):
    """Atomic revision batch — git-commit analogue (migration 0031).

    Each agent ``commit_drafts`` call writes one row here, then the
    contained revisions all share its ``id``. Manual single-row edits
    don't currently allocate a Commit (they still appear in the
    unified timeline as standalone entries with commit_id=NULL on the
    revision); the future per-row migration will give them one too.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    scene_id: str | None = None
    actor: str  # 'user' | 'agent:<session_id>' | 'system'
    message: str | None = None
    source: str  # 'agent_commit' | 'manual_edit' | future
    recorded_at: datetime


class GenericLink(BaseModel):
    """Polymorphic link reserved for D/E phase. Read-only in MVP."""

    model_config = ConfigDict(extra="forbid")

    id: str
    src_type: str
    src_id: str
    dst_type: str
    dst_id: str
    link_kind: str
    scene_id: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    deleted_at: datetime | None = None


class Issue(ExtensibleBase, DraftableMixin):
    """Policy-implementation problem surfaced in a scene. Anchored to any
    number of entities/relations and to the source documents from which
    it was extracted (or empty if user-created manually)."""

    scene_id: str
    label: str
    severity: Severity
    status: IssueStatus = IssueStatus.OPEN
    description: str | None = None
    anchored_entity_ids: list[str] = Field(default_factory=list)
    anchored_relation_ids: list[str] = Field(default_factory=list)
    source_doc_ids: list[str] = Field(default_factory=list)
    resolution_notes: str | None = None
    created_via: CreatedVia
    citations: list[Citation] = Field(default_factory=list)

    @computed_field
    @property
    def source_refs(self) -> list[str]:
        return _source_refs_from_citations(self.citations)


class Solution(ExtensibleBase, DraftableMixin):
    """First-class proposal/note resolving an issue. One issue can
    accumulate many solutions; status tracks adoption (proposed → adopted /
    rejected). Mirrors Issue's anchoring style for source provenance."""

    issue_id: str
    label: str
    description: str | None = None
    status: str = "proposed"
    source_doc_ids: list[str] = Field(default_factory=list)
    created_via: CreatedVia
    citations: list[Citation] = Field(default_factory=list)

    @computed_field
    @property
    def source_refs(self) -> list[str]:
        return _source_refs_from_citations(self.citations)


class EvidenceFact(ExtensibleBase, DraftableMixin):
    """Traceable fact card extracted from source material.

    Facts are deliberately not graph nodes. They attach evidence such as
    metrics, operating rules, and cases to existing graph rows so report
    agents can retrieve concrete details without bloating topology.
    """

    scene_id: str
    fact_type: str
    subject_label: str
    predicate: str | None = None
    object_text: str
    metric_key: str | None = None
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    time_period: str | None = None
    geography: str | None = None
    material_type: str | None = None
    confidence: str = "direct"
    description: str | None = None
    source_doc_ids: list[str] = Field(default_factory=list)
    linked_entity_ids: list[str] = Field(default_factory=list)
    linked_relation_ids: list[str] = Field(default_factory=list)
    linked_issue_ids: list[str] = Field(default_factory=list)
    linked_solution_ids: list[str] = Field(default_factory=list)
    created_via: CreatedVia
    citations: list[Citation] = Field(default_factory=list)

    @computed_field
    @property
    def source_refs(self) -> list[str]:
        return _source_refs_from_citations(self.citations)


class AgentSession(BaseModel):
    """Chat-with-graph conversation, scoped to one scene.

    Settings carries per-session knobs (provider, model, temperature,
    global_memory toggle). JSON column lets us add knobs without
    touching DDL. Soft-delete via deleted_at follows the rest of the
    schema's convention.

    `last_turn_input_tokens` reflects the input_tokens reported by the
    gateway on the most recent turn — that IS the current context size,
    since GLM re-sends the full history each call. SET (not ADD) per
    turn. The DB column is still named `cumulative_input_tokens`
    because DuckDB disallows ALTER on tables with incoming FKs and
    `agent_messages.session_id` references this table; the alias maps
    the storage name to the semantically-correct field name without a
    structural migration.

    `cumulative_output_tokens` stays additive — output is purely per-
    turn fresh content, so summing it gives a useful billing metric.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    scene_id: str
    title: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    last_turn_input_tokens: int = Field(default=0, alias="cumulative_input_tokens")
    cumulative_output_tokens: int = 0


class AgentMessage(BaseModel):
    """One row per message-on-the-wire. `content` is the Anthropic
    content-block array verbatim — list of dicts whose `type` is one
    of: text, tool_use, tool_result. We persist it raw so any provider
    impl can replay history without translating wire formats.

    `superseded_at` (Slice G.2): set when the runner rolls this message
    into an auto-compact summary. The runner's prompt-builder and the
    history API filter superseded rows out so the next turn fits under
    the context-window threshold; we keep them on disk for audit."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    role: AgentRole
    content: list[dict[str, Any]]
    ts: datetime
    superseded_at: datetime | None = None


class IngestionJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    document_id: str | None = None
    scene_id: str | None = None
    trigger_mode: TriggerMode
    status: JobStatus
    result: dict[str, Any] | None = None
    error: str | None = None
    llm_provider: str | None = None
    llm_token_in: int | None = None
    llm_token_out: int | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
