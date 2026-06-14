"""Agent API DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from bot050.persistence.types import AgentRole


class AgentSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_id: str
    title: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)


class AgentSessionRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    scene_id: str
    title: str | None
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    # last_turn_input_tokens is the input size on the most recent
    # gateway turn — that IS the current context size, since GLM
    # re-sends the full history each call. The chat panel's context-
    # usage pill uses this as the numerator (Slice G.1).
    last_turn_input_tokens: int = 0
    cumulative_output_tokens: int = 0
    # Context-window denominator (default 1M for GLM-5.1) and the soft
    # threshold the indicator paints red at (default 815k = 81.5% of
    # the window). Copied from Settings so the frontend doesn't need
    # to fetch /api/config separately.
    context_window_tokens: int = 0
    compact_threshold_tokens: int = 0


class AgentMessageRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    role: AgentRole
    content: list[dict[str, Any]]
    ts: datetime


class AgentSessionDetail(BaseModel):
    """Session + its full message history. Returned by GET /sessions/{id}."""

    model_config = ConfigDict(extra="forbid")
    session: AgentSessionRead
    messages: list[AgentMessageRead]


class AgentTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=10000)
    # Attachment ids selected for this turn. Text-like files still flow
    # through list_attachments/read_attachment tools; image attachments
    # are additionally inlined into the model request as vision input.
    attachment_ids: list[str] = Field(default_factory=list, max_length=16)
    # Optional per-turn model override. When set, the route swaps the
    # AgentClient for this turn instead of using the deployment default.
    # `provider` is one of {"openai", "claude", "mimo"} in the public picker;
    # legacy "glm" overrides are still accepted server-side for backwards
    # compatibility. `model` is the gateway-side model id. Both must be
    # present together (or both absent). Unknown provider/model values
    # produce a 400.
    provider: str | None = None
    model: str | None = None


class AgentCodexExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attachment_ids: list[str] = Field(min_length=1, max_length=16)
    instructions: str | None = Field(default=None, min_length=1, max_length=10000)
    provider: str | None = None
    model: str | None = None


class AgentModelOption(BaseModel):
    """One row in /api/agent/models — describes a pickable (provider, model)
    pair the chat panel can switch to. Disabled options are still listed
    so the user understands why the option is unavailable (`disabled_reason`)
    without having to dig through env config."""

    model_config = ConfigDict(extra="forbid")
    provider: str
    model: str
    label: str
    description: str | None = None
    is_default: bool = False
    disabled: bool = False
    disabled_reason: str | None = None


class AgentModelsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    options: list[AgentModelOption]


class AgentCommitTableSummary(BaseModel):
    """Per-table counts emitted by /commit. Mirrors the tuple returned by
    `commit_session_drafts`: pure additions promoted, replacements applied,
    rows soft-deleted via tombstone."""

    model_config = ConfigDict(extra="forbid")
    added: int = 0
    replaced: int = 0
    deleted: int = 0


class AgentCommitResponse(BaseModel):
    """Result of POST /api/agent/sessions/{id}/commit. Per-table counts
    plus a top-level `total` so the UI can show "提交 N 项变更"."""

    model_config = ConfigDict(extra="forbid")
    entities: AgentCommitTableSummary
    relations: AgentCommitTableSummary
    groups: AgentCommitTableSummary
    issues: AgentCommitTableSummary
    solutions: AgentCommitTableSummary
    facts: AgentCommitTableSummary
    total: int


class AgentDiscardResponse(BaseModel):
    """Result of POST /api/agent/sessions/{id}/discard. Each value is the
    raw count of draft rows that were dropped (no add/replace/delete
    distinction at discard time — they all just go away)."""

    model_config = ConfigDict(extra="forbid")
    entities: int
    relations: int
    groups: int
    issues: int
    solutions: int
    facts: int
    total: int


class AgentDraftCounts(BaseModel):
    """Read-only view of how many drafts each table currently holds for a
    session. Returned by GET /sessions/{id}/drafts so the chat panel's
    sandbox status bar can show the count without paging through items."""

    model_config = ConfigDict(extra="forbid")
    entities: int
    relations: int
    groups: int
    issues: int
    solutions: int
    facts: int
    total: int


class AgentDraftItems(BaseModel):
    """Replay envelope for draft rows owned by this session.

    Each entry is a draft_* event shaped exactly like the SSE frames the
    runner emits during a live turn, so the frontend can hydrate the
    canvas through the same applyAgentDraftEvent reducer with no
    special-casing. Returned by GET /sessions/{id}/drafts/items.
    """

    model_config = ConfigDict(extra="forbid")
    events: list[dict[str, Any]]
