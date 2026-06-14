"""/api/revisions — read-only audit log queries (Phase C Slice F.3).

Two query shapes the UI consumes:
  * Per-scene recent feed: `GET /api/revisions?scene_id=...&limit=N`
    powers the right-sidebar timeline showing recent edits across the
    scene. Returns newest-first, limit defaults to 100.
  * Per-row history:       `GET /api/revisions?table_name=...&row_id=...`
    powers the PropertyEditor history tab. Returns the full chronology
    for one row (no limit — per-row history is bounded by edit volume).

The two modes are mutually exclusive at the validation layer to keep
the route's contract narrow.

Phase 1 of commit-style history adds `GET /api/commits?scene_id=...`
which returns the same revisions grouped into batches (one per agent
commit_drafts call) plus standalone manual edits as synthetic single-
revision commits — see ``CommitRead`` for the wire shape.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query

from bot050.api.dependencies import get_conn
from bot050.api.errors import BadRequestError
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.revisions import (
    CommitRead,
    CommitRestoreResponse,
    RevisionRead,
)
from bot050.persistence.models import Revision
from bot050.persistence.repositories.commits import CommitsRepo
from bot050.persistence.repositories.revisions import RevisionsRepo
from bot050.services.restore_service import restore_to_commit

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/revisions", tags=["revisions"])
commits_router = APIRouter(prefix="/api/commits", tags=["commits"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


from bot050.api.mappers import revision_to_read as _to_read  # noqa: E402


@router.get("", response_model=ListResponse[RevisionRead])
def list_revisions(
    conn: ConnDep,
    scene_id: str | None = Query(default=None),
    table_name: str | None = Query(default=None),
    row_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
) -> ListResponse[RevisionRead]:
    repo = RevisionsRepo(conn)
    if scene_id is not None:
        if table_name is not None or row_id is not None:
            raise BadRequestError(
                "VALIDATION_ERROR",
                "scene_id and table_name/row_id are mutually exclusive",
            )
        items = [_to_read(r) for r in repo.list_by_scene(scene_id, limit=limit)]
        return ListResponse[RevisionRead](items=items)
    if table_name is not None and row_id is not None:
        items = [_to_read(r) for r in repo.list_by_row(table_name, row_id)]
        return ListResponse[RevisionRead](items=items)
    raise BadRequestError(
        "VALIDATION_ERROR",
        "supply scene_id, or both table_name and row_id",
    )


@commits_router.get("", response_model=ListResponse[CommitRead])
def list_commits(
    conn: ConnDep,
    scene_id: str = Query(...),
    limit: int = Query(default=50, ge=1, le=500),
) -> ListResponse[CommitRead]:
    """Unified commit-style timeline for a scene.

    Returns:
      * Real commits (agent commit_drafts batches) — one entry per
        commits row, with all bundled revisions inlined.
      * Synthetic commits — orphan revisions (commit_id IS NULL,
        e.g. legacy data or single-row manual edits) shown as
        single-revision entries so the UI can render one timeline
        without special-casing.

    Sorted newest-first by recorded_at so the user sees the latest
    change at the top. ``limit`` caps the COMBINED total.
    """
    commits_repo = CommitsRepo(conn)
    revs_repo = RevisionsRepo(conn)

    # Real commits — fetch a generous window then trim later.
    real_commits = commits_repo.list_by_scene(scene_id, limit=limit)
    real_entries: list[CommitRead] = []
    for c in real_commits:
        bundled = revs_repo.list_by_commit(c.id)
        real_entries.append(
            CommitRead(
                id=c.id,
                scene_id=c.scene_id,
                actor=c.actor,
                message=c.message,
                source=c.source,
                recorded_at=c.recorded_at,
                revisions=[_to_read(r) for r in bundled],
                revision_count=len(bundled),
            )
        )

    # Synthetic commits — orphan revisions wrapped one-to-one.
    orphans = revs_repo.list_orphans_by_scene(scene_id, limit=limit)
    synth_entries = [
        CommitRead(
            id=f"orphan:{r.id}",
            scene_id=r.scene_id,
            actor=r.actor,
            message=None,
            source="synthetic_orphan",
            recorded_at=r.recorded_at,
            revisions=[_to_read(r)],
            revision_count=1,
        )
        for r in orphans
    ]

    merged = real_entries + synth_entries
    merged.sort(key=lambda e: (e.recorded_at, e.id), reverse=True)
    return ListResponse[CommitRead](items=merged[:limit])


@commits_router.post(
    "/{commit_id}/restore",
    response_model=CommitRestoreResponse,
)
def restore_commit(commit_id: str, conn: ConnDep) -> CommitRestoreResponse:
    """Reset the scene back to the state at ``commit_id``.

    Reverse-applies every later revision in the same scene (insert →
    soft_delete; update → write before_json back; soft_delete → restore
    columns). The restore itself writes a new ``system_restore`` commit
    and an audit revision per reversed row, so the timeline accumulates
    forward and a rollback is itself rollback-able.

    The endpoint is not idempotent in the strict sense — calling it
    twice produces two ``system_restore`` commits — but the second one
    is essentially a no-op when no new edits have landed in between.
    """
    result = restore_to_commit(conn, commit_id)
    return CommitRestoreResponse(
        commit_id=result.commit_id,
        target_commit_id=result.target_commit_id,
        reverted_count=result.reverted_count,
        skipped_count=result.skipped_count,
    )
