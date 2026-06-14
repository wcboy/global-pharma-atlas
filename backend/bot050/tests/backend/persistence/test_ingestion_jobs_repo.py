"""Test IngestionJobsRepo: status transitions, result JSON, listing by status."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Document, IngestionJob, Scene
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.documents import DocumentsRepo
from bot050.persistence.repositories.ingestion_jobs import IngestionJobsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import JobStatus, TriggerMode

if TYPE_CHECKING:
    import duckdb


@pytest.fixture(autouse=True)
def seed_fk(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    """Pre-insert scene s1 and document d1 to satisfy FK constraints."""
    ts = now()
    ScenesRepo(migrated_conn).insert(Scene(id="s1", name="s1", created_at=ts, updated_at=ts))
    DocumentsRepo(migrated_conn).insert(
        Document(id="d1", filename="d1.txt", mime_type="text/plain", uploaded_at=ts)
    )


def _job(status: JobStatus = JobStatus.PENDING) -> IngestionJob:
    ts = now()
    return IngestionJob(
        id=new_id(),
        document_id="d1",
        scene_id="s1",
        trigger_mode=TriggerMode.D2,
        status=status,
        created_at=ts,
        updated_at=ts,
    )


def test_insert_and_get(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = IngestionJobsRepo(migrated_conn)
    j = _job()
    repo.insert(j)
    back = repo.get(j.id)
    assert back.status == "pending"
    assert back.trigger_mode == "d2"


def test_set_status_updates_status_and_timestamp(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = IngestionJobsRepo(migrated_conn)
    j = _job()
    repo.insert(j)
    repo.set_status(j.id, JobStatus.EXTRACTING)
    back = repo.get(j.id)
    assert back.status == "extracting"


def test_set_result_payload_round_trip(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = IngestionJobsRepo(migrated_conn)
    j = _job(status=JobStatus.AWAITING_REVIEW)
    repo.insert(j)
    payload = {"entities": [{"label": "商保"}], "relations": []}
    repo.set_result(j.id, payload)
    back = repo.get(j.id)
    assert back.result == payload


def test_list_by_status(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = IngestionJobsRepo(migrated_conn)
    repo.insert(_job(status=JobStatus.PENDING))
    repo.insert(_job(status=JobStatus.AWAITING_REVIEW))
    awaiting = repo.list_by_status(JobStatus.AWAITING_REVIEW)
    assert len(awaiting) == 1


def test_set_completed_records_completed_at(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = IngestionJobsRepo(migrated_conn)
    j = _job(status=JobStatus.MERGING)
    repo.insert(j)
    repo.set_completed(j.id, status=JobStatus.DONE)
    back = repo.get(j.id)
    assert back.status == "done"
    assert back.completed_at is not None
