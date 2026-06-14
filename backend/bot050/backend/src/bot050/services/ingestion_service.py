from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bot050.alignment import AlignmentService, IssueAligner
from bot050.alignment.types import AlignedExtractionResult, MatchKind
from bot050.chunking import split_text
from bot050.config import get_settings
from bot050.ingestors import select_ingestor
from bot050.llm.methods import ExtractionMethod, get_extraction_method
from bot050.llm.provider import DocumentMeta, LLMProvider
from bot050.llm.schemas import ExtractionResult
from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity, Group, IngestionJob, Issue, Narrative, Relation
from bot050.persistence.repositories.documents import DocumentsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.ingestion_jobs import IngestionJobsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.narratives import NarrativesRepo, compute_content_hash
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import CreatedVia, JobStatus, ParentType, TriggerMode
from bot050.services._ocr_fallback import maybe_apply_ocr_fallback
from bot050.services.extraction_reducer import reduce_extractions

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    import duckdb

# (event_name, payload_dict) → awaitable. Used by extract_document to
# stream progress to the SSE endpoint without coupling the service to
# StreamingResponse.
ProgressCallback = "Callable[[str, dict[str, Any]], Awaitable[None]]"


class IngestionService:
    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        *,
        method: ExtractionMethod | None = None,
    ) -> None:
        self.conn = conn
        self.documents = DocumentsRepo(conn)
        self.entities = EntitiesRepo(conn)
        self.groups = GroupsRepo(conn)
        self.issues = IssuesRepo(conn)
        self.jobs = IngestionJobsRepo(conn)
        self.narratives = NarrativesRepo(conn)
        self.relations = RelationsRepo(conn)
        self.scenes = ScenesRepo(conn)
        # Phase 3 — strategy that wraps provider+chunk into an
        # ExtractionResult. Default to whatever Settings says (which
        # defaults to single_pass = the pre-Phase-3 behaviour).
        self._method = method or get_extraction_method(get_settings())

    async def extract_document(
        self,
        *,
        scene_id: str,
        document_id: str,
        trigger_mode: TriggerMode,
        provider: LLMProvider,
        progress_cb: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    ) -> IngestionJob:
        async def emit(event: str, data: dict[str, Any]) -> None:
            if progress_cb is not None:
                await progress_cb(event, data)

        scene = self.scenes.get(scene_id)
        document = self.documents.get(document_id)
        await emit(
            "phase",
            {
                "phase": "parsing_doc",
                "label": f"解析文件 {document.filename}...",
                "progress": 10,
            },
        )
        ingestor = select_ingestor(
            document.filename, document.mime_type, settings=get_settings()
        )
        extracted = ingestor.extract(Path(document.file_path or ""), mime_type=document.mime_type)
        # A3a: scanned PDFs whose pdf_text output is below the
        # chars-per-page threshold fall through to PdfOcrIngestor when
        # BOT050_OPENROUTER_API_KEY is configured. No-op for richer
        # extracts and for non-PDF flows.
        extracted = await maybe_apply_ocr_fallback(
            extracted,
            file_path=Path(document.file_path or ""),
            settings=get_settings(),
        )
        self.documents.update_extracted(
            document_id,
            text=extracted.text,
            language=extracted.language,
            ingestor_used=extracted.ingestor_used,
            ocr_used=extracted.ocr_used,
            ocr_confidence=extracted.ocr_confidence,
        )

        ts = datetime.now(tz=UTC)
        job = IngestionJob(
            id=new_id(),
            document_id=document_id,
            scene_id=scene_id,
            trigger_mode=trigger_mode,
            status=JobStatus.EXTRACTING,
            created_at=ts,
            updated_at=ts,
        )
        self.jobs.insert(job)

        chunks = split_text(extracted.text)
        await emit(
            "chunking",
            {
                "total_chunks": len(chunks),
                "label": f"已切分为 {len(chunks)} 段，开始 GLM 抽取...",
                "progress": 15,
            },
        )

        # Wrap each per-chunk call so the SSE stream sees real-time
        # progress as chunks complete. asyncio.gather still parallelizes
        # the actual GLM calls (bounded by the provider's HTTP client).
        completed = 0
        chunk_lock = asyncio.Lock()

        # Aggregate per-chunk token counters so a single
        # chunk_token_progress event reflects the GLM-level work
        # happening across ALL chunks in flight. Each chunk's
        # progress_cb sends absolute totals for THAT chunk, so we keep
        # a per-index dict and sum on each update.
        per_chunk_tokens: dict[int, dict[str, int]] = {}

        def make_chunk_progress_cb(
            chunk_index: int,
        ) -> Callable[[dict[str, Any]], Awaitable[None]]:
            async def chunk_cb(data: dict[str, Any]) -> None:
                # Only "tokens" events carry counts; "stream_open" etc
                # are useful for visibility but not aggregation.
                if data.get("event") != "tokens":
                    return
                async with chunk_lock:
                    per_chunk_tokens[chunk_index] = {
                        "thinking": int(data.get("thinking_chars", 0)),
                        "text": int(data.get("text_chars", 0)),
                        "json": int(data.get("chars", 0)),
                        "deltas": int(data.get("deltas", 0)),
                    }
                    total_thinking = sum(c["thinking"] for c in per_chunk_tokens.values())
                    total_text = sum(c["text"] for c in per_chunk_tokens.values())
                    total_json = sum(c["json"] for c in per_chunk_tokens.values())
                    total_deltas = sum(c["deltas"] for c in per_chunk_tokens.values())
                    active = len(per_chunk_tokens)
                    done = completed
                await emit(
                    "chunk_token_progress",
                    {
                        "thinking_chars": total_thinking,
                        "text_chars": total_text,
                        "chars": total_json,
                        "deltas": total_deltas,
                        "active_chunks": active,
                        "completed": done,
                        "total": len(chunks),
                        # Linear blend of per-chunk-completion baseline
                        # and an output-weighted booster — bar moves
                        # while a chunk is mid-flight, then jumps when
                        # it commits.
                        "progress": min(
                            80,
                            15 + int(65 * done / max(1, len(chunks))) + min(8, total_json // 500),
                        ),
                        "label": (
                            f"GLM 流式：思考 {total_thinking} · 输出 {total_json} 字"
                            f"（{active}/{len(chunks)} 段处理中，已完成 {done}）"
                        ),
                    },
                )

            return chunk_cb

        async def extract_one(chunk: Any) -> Any:
            nonlocal completed
            result = await self._method.extract(
                provider=provider,
                chunk_text=chunk.text,
                chunk_index=chunk.index,
                chunk_offset=chunk.offset,
                existing_entities=self.entities.list_alive(),
                scene=scene,
                document_meta=DocumentMeta(document_id=document_id, title=document.filename),
                progress_cb=make_chunk_progress_cb(chunk.index),
            )
            async with chunk_lock:
                completed += 1
                done_now = completed
            await emit(
                "chunk_done",
                {
                    "completed": done_now,
                    "total": len(chunks),
                    "progress": 15 + int(65 * done_now / max(1, len(chunks))),
                    "label": f"GLM 已完成 {done_now}/{len(chunks)} 段",
                },
            )
            return result

        # Heartbeat ticker — fires every 3s with elapsed time + current
        # completion count, so the user sees motion even when no chunk
        # has finished yet. Without this, single-chunk docs (or any
        # phase before first chunk_done) appear frozen at 15%.
        gather_done = asyncio.Event()

        async def chunk_heartbeat_loop() -> None:
            start_chunks = time.monotonic()
            while not gather_done.is_set():
                try:
                    await asyncio.wait_for(gather_done.wait(), timeout=3.0)
                except TimeoutError:
                    elapsed = int(time.monotonic() - start_chunks)
                    async with chunk_lock:
                        done_now = completed
                    base = 15 + int(65 * done_now / max(1, len(chunks)))
                    # Add a small "thinking" boost so the bar drifts even
                    # when no chunks have completed in this 3s window.
                    boost = min(8, int(elapsed * 0.1))
                    progress = min(80, base + boost)
                    await emit(
                        "chunk_heartbeat",
                        {
                            "elapsed_seconds": elapsed,
                            "completed": done_now,
                            "total": len(chunks),
                            "progress": progress,
                            "label": (
                                f"GLM 处理中... 已用 {elapsed}s ({done_now}/{len(chunks)} 段)"
                            ),
                        },
                    )

        heartbeat_task = asyncio.create_task(chunk_heartbeat_loop())
        try:
            parts = await asyncio.gather(*[extract_one(c) for c in chunks])
        finally:
            gather_done.set()
            await heartbeat_task
        await emit(
            "phase",
            {"phase": "aligning", "label": "对齐到现有图谱...", "progress": 85},
        )
        merged = self._merge_extractions([ExtractionResult.model_validate(part) for part in parts])
        aligned = AlignmentService(
            existing_entities=self.entities.list_alive(),
            relations_repo=self.relations,
        ).align(merged)
        self.jobs.set_result(job.id, self._result_payload(merged, aligned))
        self.jobs.set_status(job.id, JobStatus.AWAITING_REVIEW)
        await emit(
            "counts",
            {
                "entities": len(merged.entities),
                "relations": len(merged.relations),
                "groups": len(merged.groups),
                "issues": len(merged.issues),
            },
        )
        return self.jobs.get(job.id)

    def merge_job(self, job_id: str) -> IngestionJob:
        job = self.jobs.get(job_id)
        if job.result is None:
            self.jobs.set_completed(job_id, status=JobStatus.FAILED, error="job has no result")
            return self.jobs.get(job_id)

        aligned = AlignedExtractionResult.model_validate(job.result["aligned"])
        scene_id = job.scene_id
        if scene_id is None:
            self.jobs.set_completed(job_id, status=JobStatus.FAILED, error="job has no scene_id")
            return self.jobs.get(job_id)

        self.jobs.set_status(job_id, JobStatus.MERGING)
        label_to_id: dict[str, str] = {}
        ts = datetime.now(tz=UTC)

        for aligned_entity in aligned.entities:
            if aligned_entity.decision.match_kind == MatchKind.CONFLICT:
                continue
            if aligned_entity.decision.matched_id:
                label_to_id[aligned_entity.extracted.label] = aligned_entity.decision.matched_id
                continue
            entity_id = new_id()
            # NodeKind refactor: legacy actor_type values 'instrument' and
            # 'platform' are mapped onto the new NodeKind axis at insert
            # time. Mirrors migration 0029's backfill — the LLM scene-init
            # prompt may still emit them under the old vocabulary; we
            # normalize so the DB invariant (kind, actor_type) holds.
            from bot050.persistence.types import NodeKind

            extracted_actor_type = aligned_entity.extracted.actor_type
            if extracted_actor_type == "instrument":
                node_kind = NodeKind.INSTRUMENT
                actor_type_to_persist = "other"
            elif extracted_actor_type == "platform":
                node_kind = NodeKind.PLATFORM
                actor_type_to_persist = "other"
            else:
                node_kind = NodeKind.ACTOR
                actor_type_to_persist = extracted_actor_type
            self.entities.insert(
                Entity(
                    id=entity_id,
                    label=aligned_entity.extracted.label,
                    node_kind=node_kind,
                    actor_type=actor_type_to_persist,
                    description_short=aligned_entity.extracted.description_short,
                    aliases=aligned_entity.extracted.aliases,
                    created_via=CreatedVia.LLM_DOC
                    if job.document_id
                    else CreatedVia.LLM_SCENE_INIT,
                    attributes=aligned_entity.extracted.attributes,
                    created_at=ts,
                    updated_at=ts,
                )
            )
            label_to_id[aligned_entity.extracted.label] = entity_id

        for aligned_relation in aligned.relations:
            if aligned_relation.decision.match_kind == MatchKind.CONFLICT:
                continue
            relation_id = aligned_relation.decision.matched_id
            if relation_id is None:
                src_id = label_to_id.get(aligned_relation.extracted.src_label)
                dst_id = label_to_id.get(aligned_relation.extracted.dst_label)
                if src_id is None or dst_id is None:
                    continue
                relation_id = new_id()
                self.relations.insert(
                    Relation(
                        id=relation_id,
                        src_id=src_id,
                        dst_id=dst_id,
                        scene_ids=[scene_id],
                        label=aligned_relation.extracted.label,
                        interaction_type=aligned_relation.extracted.interaction_type,
                        direction=aligned_relation.extracted.direction,
                        description_short=aligned_relation.extracted.description_short,
                        created_via=CreatedVia.LLM_DOC
                        if job.document_id
                        else CreatedVia.LLM_SCENE_INIT,
                        attributes=aligned_relation.extracted.attributes,
                        created_at=ts,
                        updated_at=ts,
                    )
                )
            self._upsert_narrative(
                parent_type=ParentType.RELATION,
                parent_id=relation_id,
                scene_id=scene_id,
                text=aligned_relation.extracted.description_detailed,
                source_ref=job.document_id,
                ts=ts,
            )

        for extracted_group in aligned.raw.groups:
            member_ids = [
                label_to_id[label]
                for label in extracted_group.member_labels
                if label in label_to_id
            ]
            self.groups.insert(
                Group(
                    id=new_id(),
                    label=extracted_group.label,
                    member_node_ids=member_ids,
                    scene_ids=[scene_id],
                    description=extracted_group.description,
                    semantic_type=extracted_group.semantic_type,
                    created_via=CreatedVia.LLM_DOC
                    if job.document_id
                    else CreatedVia.LLM_SCENE_INIT,
                    attributes={},
                    created_at=ts,
                    updated_at=ts,
                )
            )

        # Build relation_index → relation_id map for issue anchor resolution.
        # We rebuilt it from aligned relations: entries where decision matched
        # an existing relation use that id; new relations got a fresh id; the
        # relation list order matches `aligned.relations`.
        relation_label_to_id: dict[int, str] = {}
        for idx, ar in enumerate(aligned.relations):
            if ar.decision.match_kind == MatchKind.CONFLICT:
                continue
            rid = ar.decision.matched_id
            if rid is not None:
                relation_label_to_id[idx] = rid
                continue
            src_id = label_to_id.get(ar.extracted.src_label)
            dst_id = label_to_id.get(ar.extracted.dst_label)
            if src_id is None or dst_id is None:
                continue
            existing = self.relations.find_triple_match(
                src_id, dst_id, ar.extracted.interaction_type
            )
            if existing is not None:
                relation_label_to_id[idx] = existing.id

        # Issue alignment + persistence: resolve LLM-given anchor labels into
        # actual entity_id / relation_id via IssueAligner, then insert.
        if aligned.raw.issues:
            existing_entities = self.entities.list_alive()
            existing_relations = self.relations.list_by_scene(scene_id)
            issue_aligner = IssueAligner(
                entity_label_to_id=label_to_id,
                existing_entities=existing_entities,
                existing_relations=existing_relations,
                extracted_relations=aligned.raw.relations,
                extracted_relation_label_to_id=relation_label_to_id,
            )
            doc_id = job.document_id
            for extracted_issue in aligned.raw.issues:
                ai = issue_aligner.align(extracted_issue)
                self.issues.insert(
                    Issue(
                        id=new_id(),
                        scene_id=scene_id,
                        label=extracted_issue.label,
                        severity=extracted_issue.severity,
                        status=extracted_issue.status,
                        description=extracted_issue.description,
                        anchored_entity_ids=ai.anchored_entity_ids,
                        anchored_relation_ids=ai.anchored_relation_ids,
                        source_doc_ids=[doc_id] if doc_id else [],
                        resolution_notes=extracted_issue.resolution_notes,
                        created_via=CreatedVia.LLM_DOC
                        if job.document_id
                        else CreatedVia.LLM_SCENE_INIT,
                        attributes={},
                        created_at=ts,
                        updated_at=ts,
                    )
                )

        self.jobs.set_completed(job_id, status=JobStatus.DONE)
        return self.jobs.get(job_id)

    def _upsert_narrative(
        self,
        *,
        parent_type: ParentType,
        parent_id: str,
        scene_id: str,
        text: str,
        source_ref: str | None,
        ts: datetime,
    ) -> None:
        self.narratives.upsert(
            Narrative(
                id=new_id(),
                parent_type=parent_type,
                parent_id=parent_id,
                scene_id=scene_id,
                text=text,
                source_ref=source_ref,
                content_hash=compute_content_hash(text),
                extracted_at=ts,
            )
        )

    def _merge_extractions(self, parts: list[ExtractionResult]) -> ExtractionResult:
        return reduce_extractions(parts)

    def _result_payload(
        self, extraction: ExtractionResult, aligned: AlignedExtractionResult
    ) -> dict[str, object]:
        return {
            "extraction": extraction.model_dump(mode="json"),
            "aligned": aligned.model_dump(mode="json"),
        }
