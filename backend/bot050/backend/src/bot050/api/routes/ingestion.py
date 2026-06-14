"""/api/ingestion — job read, merge, stream snapshot, cancel."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict

from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.ingestion import IngestionJobRead
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.ingestion_jobs import IngestionJobsRepo
from bot050.persistence.types import JobStatus
from bot050.services.ingestion_service import IngestionService

if TYPE_CHECKING:
    from collections.abc import Iterator

    import duckdb

    from bot050.persistence.models import IngestionJob

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


class MergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted_indices: list[int] = []


from bot050.api.mappers import ingestion_job_to_read as _to_read  # noqa: E402


@router.get("", response_model=ListResponse[IngestionJobRead])
def list_jobs(
    conn: ConnDep,
    scene_id: Annotated[str, Query(description="Filter jobs by scene")],
) -> ListResponse[IngestionJobRead]:
    """List ingestion jobs for a scene, newest first.

    Powers the right-sidebar "语料管理" history panel — surfaces every
    GLM extraction the user has triggered against this scene, regardless
    of status (extracting/awaiting_review/done/failed)."""
    repo = IngestionJobsRepo(conn)
    rows = conn.execute(
        "SELECT id FROM ingestion_jobs WHERE scene_id = ? ORDER BY created_at DESC",
        [scene_id],
    ).fetchall()
    items = [_to_read(repo.get(r[0])) for r in rows]
    return ListResponse[IngestionJobRead](items=items)


@router.get("/{job_id}", response_model=IngestionJobRead)
def get_job(job_id: str, conn: ConnDep) -> IngestionJobRead:
    repo = IngestionJobsRepo(conn)
    try:
        job = repo.get(job_id)
    except RepoNotFound as exc:
        raise NotFoundError(
            "INGESTION_JOB_NOT_FOUND", f"ingestion_job {job_id!r} not found"
        ) from exc
    return _to_read(job)


@router.get("/{job_id}/stream")
def stream_job(job_id: str, conn: ConnDep) -> StreamingResponse:
    repo = IngestionJobsRepo(conn)
    try:
        job = repo.get(job_id)
    except RepoNotFound as exc:
        raise NotFoundError(
            "INGESTION_JOB_NOT_FOUND", f"ingestion_job {job_id!r} not found"
        ) from exc

    def events() -> Iterator[str]:
        yield f"event: status\ndata: {job.status.value}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/{job_id}/merge", response_model=IngestionJobRead)
def merge_job(job_id: str, body: MergeRequest, conn: ConnDep) -> IngestionJobRead:
    del body
    try:
        job = IngestionService(conn).merge_job(job_id)
    except RepoNotFound as exc:
        raise NotFoundError(
            "INGESTION_JOB_NOT_FOUND", f"ingestion_job {job_id!r} not found"
        ) from exc
    return _to_read(job)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_job(job_id: str, conn: ConnDep) -> Response:
    repo = IngestionJobsRepo(conn)
    try:
        repo.get(job_id)
    except RepoNotFound as exc:
        raise NotFoundError(
            "INGESTION_JOB_NOT_FOUND", f"ingestion_job {job_id!r} not found"
        ) from exc
    repo.set_status(job_id, JobStatus.CANCELLED)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
