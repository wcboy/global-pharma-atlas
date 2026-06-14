"""Controlled vocabularies for entities, relations, groups, and jobs.

Every enum here has its values stored as VARCHAR in DuckDB. The str-mixin
makes them transparent at the storage boundary while still giving us
exhaustiveness checks in code.

Locale rule: in Chinese policy research, third-party administrators are
TPA, not PBM (PBM is US-specific). Prompt templates and post-processing
defend against PBM leaking into actor labels.
"""

from __future__ import annotations

from enum import StrEnum


class NodeKind(StrEnum):
    """Top-level ontology axis for an entity node.

    `actor` covers human/organizational subjects with agency (governments,
    payers, providers, etc.). `instrument` covers policy artifacts and
    insurance products that have no agency themselves but are wielded by
    actors. `platform` covers infrastructure / digital systems.

    `actor_type` (below) is only meaningful when `node_kind = actor`. For
    instrument/platform nodes we store `actor_type = 'other'` per the
    NODEKIND_REFACTOR §9 Q2 decision.

    See `docs/proposals/NODEKIND_REFACTOR.md` for the full rationale.
    """

    ACTOR = "actor"
    INSTRUMENT = "instrument"
    PLATFORM = "platform"


class ActorType(StrEnum):
    GOVERNMENT = "government"
    PAYER = "payer"
    PROVIDER = "provider"
    SUPPLIER = "supplier"
    PATIENT = "patient"
    INTERMEDIARY = "intermediary"
    # Slice J — added 2026-04-28 to drain the bloated `other` bucket in
    # the 商业保险支付场景2 dataset. `instrument` and `platform` are
    # retained on this enum for backwards-compat (legacy DB rows + old
    # imports), but the NodeKind refactor moves them onto the NodeKind
    # axis — new entities should use `NodeKind.INSTRUMENT` / `.PLATFORM`
    # with `actor_type = OTHER`. The actor-only literal in
    # `agents/tools/write.py` (used by the LLM) drops them.
    PLATFORM = "platform"
    ASSOCIATION = "association"
    CHARITY = "charity"
    INSTRUMENT = "instrument"
    # Slice O addition (2026-04-28).
    MEDIA = "media"
    OTHER = "other"


# Subset of ActorType values that are valid when `node_kind = actor`.
# Excludes the legacy `instrument` / `platform` placeholders that the
# NodeKind refactor migrates to their own kinds.
ACTOR_KIND_ACTOR_TYPES: frozenset[ActorType] = frozenset(
    {
        ActorType.GOVERNMENT,
        ActorType.PAYER,
        ActorType.PROVIDER,
        ActorType.SUPPLIER,
        ActorType.PATIENT,
        ActorType.INTERMEDIARY,
        ActorType.ASSOCIATION,
        ActorType.CHARITY,
        ActorType.MEDIA,
        ActorType.OTHER,
    }
)


class EdgeType(StrEnum):
    MONEY_FLOW = "money_flow"
    INFORMATION_FLOW = "information_flow"
    SERVICE_FLOW = "service_flow"
    POLICY_FLOW = "policy_flow"
    CONTRACTUAL = "contractual"
    OTHER = "other"


class GroupSemanticType(StrEnum):
    PROCESS = "process"
    INSTITUTIONAL = "institutional"
    GEOGRAPHIC = "geographic"
    INFORMAL = "informal"


class CreatedVia(StrEnum):
    MANUAL = "manual"
    LLM_SCENE_INIT = "llm_scene"
    LLM_DOC = "llm_doc"
    LLM_AGENT = "llm_agent"


class JobStatus(StrEnum):
    PENDING = "pending"
    EXTRACTING = "extracting"
    AWAITING_REVIEW = "awaiting_review"
    MERGING = "merging"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ParentType(StrEnum):
    ENTITY = "entity"
    RELATION = "relation"


class TriggerMode(StrEnum):
    D1 = "d1"
    D2 = "d2"
    D3 = "d3"


class Direction(StrEnum):
    DIRECTED = "directed"
    UNDIRECTED = "undirected"


class Severity(StrEnum):
    """Issue severity scale. 4 levels chosen to match practitioner triage
    language in policy interviews ("最严重 / 严重 / 一般 / 轻微")."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class IssueStatus(StrEnum):
    """Issue resolution lifecycle. Coarse on purpose — mirrors the
    practitioner narrative of "未解决 / 推进中 / 已落地"."""

    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"


class AgentRole(StrEnum):
    """Roles the agent loop persists. Mirrors Anthropic Messages API:
    tool results live inside `user`-role messages as `tool_result`
    content blocks — there is no separate "tool" role on the wire."""

    USER = "user"
    ASSISTANT = "assistant"
