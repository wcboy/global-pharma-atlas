from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.llm import AlignmentHint, ExtractedEntity, ExtractedRelation, ExtractionResult
from bot050.llm.provider import DocumentMeta, LLMProvider
from bot050.llm.schemas import ExtractedIssue
from bot050.persistence.ids import new_id
from bot050.persistence.models import Document, Scene
from bot050.persistence.repositories.documents import DocumentsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.ingestion_jobs import IngestionJobsRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import ActorType, EdgeType, JobStatus, Severity, TriggerMode
from bot050.services.ingestion_service import IngestionService

if TYPE_CHECKING:
    from pathlib import Path

    import duckdb
    from pydantic import BaseModel

    from bot050.llm.schemas import SceneGenerationConstraints


class StubProvider(LLMProvider):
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


@pytest.fixture
def scene_and_doc(conn: duckdb.DuckDBPyConnection, tmp_path: Path) -> dict[str, str]:
    ts = datetime.now(tz=UTC)
    scene_id = new_id()
    ScenesRepo(conn).insert(Scene(id=scene_id, name="商保支付", created_at=ts, updated_at=ts))
    path = tmp_path / "source.md"
    path.write_text("患者向商保公司缴纳保费。", encoding="utf-8")
    doc_id = new_id()
    DocumentsRepo(conn).insert(
        Document(
            id=doc_id,
            filename="source.md",
            mime_type="text/markdown",
            file_path=str(path),
            scene_id=scene_id,
            uploaded_at=ts,
        )
    )
    return {"scene_id": scene_id, "doc_id": doc_id}


@pytest.mark.asyncio
async def test_extract_document_creates_awaiting_review_job(
    conn: duckdb.DuckDBPyConnection, scene_and_doc: dict[str, str]
) -> None:
    service = IngestionService(conn)

    job = await service.extract_document(
        scene_id=scene_and_doc["scene_id"],
        document_id=scene_and_doc["doc_id"],
        trigger_mode=TriggerMode.D2,
        provider=StubProvider(),
    )

    assert job.status == JobStatus.AWAITING_REVIEW
    assert job.document_id == scene_and_doc["doc_id"]
    assert job.result is not None
    assert job.result["aligned"]["summary"]["total_entities"] == 2
    doc = DocumentsRepo(conn).get(scene_and_doc["doc_id"])
    assert doc.text_extracted == "患者向商保公司缴纳保费。"
    assert doc.ingestor_used == "markdown"


@pytest.mark.asyncio
async def test_merge_job_persists_entities_relation_and_narrative(
    conn: duckdb.DuckDBPyConnection, scene_and_doc: dict[str, str]
) -> None:
    service = IngestionService(conn)
    job = await service.extract_document(
        scene_id=scene_and_doc["scene_id"],
        document_id=scene_and_doc["doc_id"],
        trigger_mode=TriggerMode.D2,
        provider=StubProvider(),
    )

    merged = service.merge_job(job.id)

    assert merged.status == JobStatus.DONE
    assert len(EntitiesRepo(conn).list_alive()) == 2
    relations = RelationsRepo(conn).list_by_scene(scene_and_doc["scene_id"])
    assert len(relations) == 1
    narratives = conn.execute("SELECT text FROM narratives").fetchall()
    assert narratives == [("患者向商保公司缴纳保费。",)]
    assert IngestionJobsRepo(conn).get(job.id).status == JobStatus.DONE


@pytest.mark.asyncio
async def test_extract_document_uses_injected_method(
    conn: duckdb.DuckDBPyConnection, scene_and_doc: dict[str, str]
) -> None:
    """Phase 3c — IngestionService routes per-chunk extraction through the
    injected ExtractionMethod, not directly through provider.extract_from_chunk.

    A method that raises a sentinel error must surface through extract_document;
    that proves the call site actually went through the strategy layer (and
    didn't sneak past it via the old direct-provider path).
    """

    class _MarkerMethod:
        async def extract(self, **kwargs: object) -> ExtractionResult:
            raise RuntimeError(f"sentinel:method-was-called(chunk_index={kwargs.get('chunk_index')})")

    service = IngestionService(conn, method=_MarkerMethod())

    with pytest.raises(RuntimeError, match="sentinel:method-was-called"):
        await service.extract_document(
            scene_id=scene_and_doc["scene_id"],
            document_id=scene_and_doc["doc_id"],
            trigger_mode=TriggerMode.D2,
            provider=StubProvider(),
        )


def test_merge_extractions_concat_issues(conn: duckdb.DuckDBPyConnection) -> None:
    # ExtractionResult.issues from each chunk must survive reduction.
    # Pre-fix bug: _merge_extractions silently dropped the issues field.
    service = IngestionService(conn)
    issue_a = ExtractedIssue(
        label="惠民保陷入死亡螺旋",
        severity=Severity.HIGH,
        description="参保率下降叠加逆向选择导致基金不可持续。",
    )
    issue_b = ExtractedIssue(
        label="数据共享缺失",
        severity=Severity.MEDIUM,
        description="医保和商保数据孤岛阻碍精算定价。",
    )
    chunk_a = ExtractionResult(issues=[issue_a])
    chunk_b = ExtractionResult(issues=[issue_b])

    merged = service._merge_extractions([chunk_a, chunk_b])

    assert len(merged.issues) == 2
    assert {i.label for i in merged.issues} == {"惠民保陷入死亡螺旋", "数据共享缺失"}
