"""IngestionJobsRepo — async extraction state machine.

Status flows: pending -> extracting -> awaiting_review -> merging -> done
                                                       \\-> cancelled
                  any                    -> failed
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import IngestionJob
from bot050.persistence.repositories.base import (
    NotFoundError,
    encode_json,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.types import JobStatus

_JSON_FIELDS = ("result", "attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"result": None, "attributes": {}, "extra": {}}


class IngestionJobsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, job: IngestionJob) -> None:
        self.conn.execute(
            """
            INSERT INTO ingestion_jobs(
              id, document_id, scene_id, trigger_mode, status, result,
              error, llm_provider, llm_token_in, llm_token_out,
              attributes, extra, created_at, updated_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?::JSON, ?, ?, ?, ?, ?::JSON, ?::JSON, ?, ?, ?)
            """,
            [
                job.id,
                job.document_id,
                job.scene_id,
                job.trigger_mode.value,
                job.status.value,
                encode_json(job.result),
                job.error,
                job.llm_provider,
                job.llm_token_in,
                job.llm_token_out,
                encode_json(job.attributes),
                encode_json(job.extra),
                job.created_at,
                job.updated_at,
                job.completed_at,
            ],
        )

    def get(self, job_id: str) -> IngestionJob:
        cur = self.conn.execute("SELECT * FROM ingestion_jobs WHERE id = ?", [job_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"job {job_id!r} not found")
        return IngestionJob.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def set_status(self, job_id: str, status: JobStatus) -> None:
        self.conn.execute(
            "UPDATE ingestion_jobs SET status = ?, updated_at = ? WHERE id = ?",
            [status.value, now(), job_id],
        )

    def set_result(self, job_id: str, result: dict[str, Any]) -> None:
        self.conn.execute(
            "UPDATE ingestion_jobs SET result = ?::JSON, updated_at = ? WHERE id = ?",
            [encode_json(result), now(), job_id],
        )

    def set_completed(
        self,
        job_id: str,
        *,
        status: JobStatus,
        error: str | None = None,
        token_in: int | None = None,
        token_out: int | None = None,
    ) -> None:
        ts = now()
        self.conn.execute(
            """
            UPDATE ingestion_jobs
            SET status = ?, error = ?, llm_token_in = ?, llm_token_out = ?,
                updated_at = ?, completed_at = ?
            WHERE id = ?
            """,
            [status.value, error, token_in, token_out, ts, ts, job_id],
        )

    def list_by_status(self, status: JobStatus) -> list[IngestionJob]:
        cur = self.conn.execute(
            "SELECT * FROM ingestion_jobs WHERE status = ? ORDER BY created_at",
            [status.value],
        )
        rows = cur.fetchall()
        return [
            IngestionJob.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]
