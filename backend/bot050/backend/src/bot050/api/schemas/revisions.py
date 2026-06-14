"""Revision read DTO (Phase C Slice F.3).

Wire format mirrors the persistence model 1:1; before_json / after_json
are passed through as opaque dicts so the UI can render whichever fields
it cares about per row type.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from bot050.api.schemas._types import UtcDatetime


class RevisionRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    table_name: str
    row_id: str
    op: str
    before_json: dict[str, Any] | None = None
    after_json: dict[str, Any] | None = None
    actor: str
    scene_id: str | None = None
    commit_id: str | None = None
    recorded_at: UtcDatetime


class CommitRead(BaseModel):
    """One entry in the unified revision timeline.

    Real commits (allocated by ``commit_session_drafts``) carry the
    ``commits`` row metadata plus their bundled revisions. Synthetic
    commits represent legacy / manual single-row edits whose
    ``commit_id`` is NULL — exactly one revision wrapped to fit the
    same shape so the frontend renders one entry per visible event.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    scene_id: str | None = None
    actor: str
    message: str | None = None
    source: str  # 'agent_commit' | 'manual_edit' | 'synthetic_orphan' | 'system_restore'
    recorded_at: UtcDatetime
    revisions: list[RevisionRead]
    revision_count: int


class CommitRestoreResponse(BaseModel):
    """Result of POST /api/commits/{id}/restore."""

    model_config = ConfigDict(extra="forbid")

    commit_id: str
    """ID of the new system_restore commit that documents this rollback."""

    target_commit_id: str
    """The commit the scene was rolled back to."""

    reverted_count: int
    """How many revisions were reverse-applied."""

    skipped_count: int
    """Revisions whose snapshot was missing or whose table the
    restorer cannot handle (e.g. issues / solutions). Surfaced so the
    UI can warn the user that the rollback isn't 100% complete."""
