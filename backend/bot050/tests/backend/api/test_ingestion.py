"""Tests for /api/ingestion endpoints + scene-level ingestion flows."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from bot050.api.routes.scenes import get_provider
from bot050.llm import (
    AlignmentHint,
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
    LLMProvider,
)
from bot050.persistence.types import ActorType, EdgeType

if TYPE_CHECKING:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from pydantic import BaseModel

    from bot050.llm.provider import DocumentMeta
    from bot050.llm.schemas import SceneGenerationConstraints


class _DocProvider(LLMProvider):
    @property
    def supports_tool_use(self) -> bool:
        return True

    async def generate_initial_scene(
        self,
        *,
        scene_name: str,
        scene_description: str,
        existing_entities: list[object],
        constraints: SceneGenerationConstraints,
        progress_cb: object | None = None,
    ) -> ExtractionResult:
        return ExtractionResult()

    async def extract_from_chunk(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[object],
        scene: object,
        document_meta: DocumentMeta,
        target_schema: type[BaseModel] = ExtractionResult,
        progress_cb: object | None = None,
    ) -> BaseModel:
        return ExtractionResult(
            entities=[
                ExtractedEntity(
                    label="患者",
                    actor_type=ActorType.PATIENT,
                    description_short="患者主体",
                    aliases=[],
                    attributes={},
                    alignment=AlignmentHint(
                        suggested_match_id=None, confidence=0.0, reasoning="new"
                    ),
                ),
                ExtractedEntity(
                    label="商保公司",
                    actor_type=ActorType.PAYER,
                    description_short="支付方",
                    aliases=[],
                    attributes={},
                    alignment=AlignmentHint(
                        suggested_match_id=None, confidence=0.0, reasoning="new"
                    ),
                ),
            ],
            relations=[
                ExtractedRelation(
                    src_label="患者",
                    dst_label="商保公司",
                    label="缴纳保费",
                    interaction_type=EdgeType.MONEY_FLOW,
                    direction="directed",
                    description_short="保费支付",
                    description_detailed="患者向商保公司缴纳保费。",
                    attributes={},
                    alignment=AlignmentHint(
                        suggested_match_id=None, confidence=0.0, reasoning="new"
                    ),
                )
            ],
        )

    async def extract_entities_only(self, **kwargs: object) -> ExtractionResult:
        raise NotImplementedError("two-stage path not used in single-pass tests")

    async def extract_relations_given_entities(
        self, **kwargs: object
    ) -> ExtractionResult:
        raise NotImplementedError("two-stage path not used in single-pass tests")


def test_get_unknown_job_returns_404(client: TestClient) -> None:
    r = client.get("/api/ingestion/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "INGESTION_JOB_NOT_FOUND"


def test_get_job_returns_payload_when_seeded(client: TestClient, app: FastAPI) -> None:
    """Seed a job directly via the IngestionJobsRepo and read it back."""
    from bot050.persistence.ids import new_id
    from bot050.persistence.models import IngestionJob
    from bot050.persistence.repositories.ingestion_jobs import IngestionJobsRepo
    from bot050.persistence.types import JobStatus, TriggerMode

    job_id = new_id()
    ts = datetime.now(tz=UTC)
    IngestionJobsRepo(app.state.db).insert(
        IngestionJob(
            id=job_id,
            trigger_mode=TriggerMode.D1,
            status=JobStatus.PENDING,
            created_at=ts,
            updated_at=ts,
        )
    )
    r = client.get(f"/api/ingestion/{job_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == job_id
    assert body["status"] == "pending"
    assert body["trigger_mode"] == "d1"


def test_stream_unknown_job_returns_404(client: TestClient) -> None:
    r = client.get("/api/ingestion/anything/stream")
    assert r.status_code == 404
    assert r.json()["error_code"] == "INGESTION_JOB_NOT_FOUND"


def test_merge_unknown_job_returns_404(client: TestClient) -> None:
    r = client.post("/api/ingestion/anything/merge", json={"accepted_indices": []})
    assert r.status_code == 404
    assert r.json()["error_code"] == "INGESTION_JOB_NOT_FOUND"


def test_delete_unknown_job_returns_404(client: TestClient) -> None:
    r = client.delete("/api/ingestion/anything")
    assert r.status_code == 404
    assert r.json()["error_code"] == "INGESTION_JOB_NOT_FOUND"


def test_scene_ingest_creates_awaiting_review_job(client: TestClient, app: FastAPI) -> None:
    app.dependency_overrides[get_provider] = lambda: _DocProvider()
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    try:
        r = client.post(
            f"/api/scenes/{sid}/ingest",
            files={"file": ("a.md", b"\xe6\x82\xa3\xe8\x80\x85", "text/markdown")},
            data={"trigger_mode": "d2"},
        )
    finally:
        app.dependency_overrides.pop(get_provider, None)
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["scene_id"] == sid
    assert body["status"] == "awaiting_review"
    assert body["result"]["aligned"]["summary"]["total_entities"] == 2


def test_merge_job_persists_preview(client: TestClient, app: FastAPI) -> None:
    app.dependency_overrides[get_provider] = lambda: _DocProvider()
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    try:
        job_id = client.post(
            f"/api/scenes/{sid}/ingest",
            files={"file": ("a.md", b"\xe6\x82\xa3\xe8\x80\x85", "text/markdown")},
            data={"trigger_mode": "d2"},
        ).json()["id"]
    finally:
        app.dependency_overrides.pop(get_provider, None)

    r = client.post(f"/api/ingestion/{job_id}/merge", json={"accepted_indices": []})

    assert r.status_code == 200, r.json()
    assert r.json()["status"] == "done"
    assert client.get(f"/api/entities?scene_id={sid}").json()["total"] == 2
    assert client.get(f"/api/relations?scene_id={sid}").json()["total"] == 1


def test_scene_ingest_accepts_docx_upload(client: TestClient, app: FastAPI) -> None:
    from docx import Document

    app.dependency_overrides[get_provider] = lambda: _DocProvider()
    sid = client.post("/api/scenes", json={"name": "DOCX"}).json()["id"]
    doc = Document()
    doc.add_paragraph("患者向商保公司缴纳保费。")
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    try:
        r = client.post(
            f"/api/scenes/{sid}/ingest",
            files={
                "file": (
                    "sample.docx",
                    buffer,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"trigger_mode": "d2"},
        )
    finally:
        app.dependency_overrides.pop(get_provider, None)

    assert r.status_code == 201, r.json()
    assert r.json()["status"] == "awaiting_review"


def test_scene_ingest_accepts_pdf_upload(client: TestClient, app: FastAPI) -> None:
    from pypdf import PdfWriter

    app.dependency_overrides[get_provider] = lambda: _DocProvider()
    sid = client.post("/api/scenes", json={"name": "PDF"}).json()["id"]
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = io.BytesIO()
    writer.write(buffer)
    buffer.seek(0)
    try:
        r = client.post(
            f"/api/scenes/{sid}/ingest",
            files={"file": ("sample.pdf", buffer, "application/pdf")},
            data={"trigger_mode": "d2"},
        )
    finally:
        app.dependency_overrides.pop(get_provider, None)

    assert r.status_code == 201, r.json()
    assert r.json()["status"] == "awaiting_review"
