"""DTOs for /api/entities/merge-candidates + POST .../merge/... — A2.

Wire shape mirrors `services.entity_merge.MergeCandidate` /
`MergeResult` 1:1 so the route layer is a thin adapter; the service
keeps the business contract.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class MergeCandidateRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_id: str
    secondary_id: str
    primary_label: str
    secondary_label: str
    score: float
    actor_type: str


class MergeCandidatesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MergeCandidateRead]


class MergeRequest(BaseModel):
    """POST body. ``dry_run=true`` returns deltas without writing —
    used by the UI to render the confirmation dialog with the actual
    counts the merge would touch."""

    model_config = ConfigDict(extra="forbid")

    dry_run: bool = False


class MergeResultRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_id: str
    secondary_id: str
    added_aliases: list[str]
    merged_citation_count: int
    relations_redirected: int
    issues_swapped: int
    dry_run: bool
