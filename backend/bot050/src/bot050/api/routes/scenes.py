"""/api/scenes routes — pure CRUD (counts via list_alive + per-scene relations)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import Response, StreamingResponse

from bot050.alignment import AlignmentService
from bot050.api._upload_guard import assert_payload_size
from bot050.api.dependencies import get_conn
from bot050.api.downloads import content_disposition_attachment
from bot050.api.errors import BadRequestError, ConflictError, NotFoundError, NotImplementedStub
from bot050.api.llm_context import merge_llm_settings
from bot050.api.mappers import (
    entity_to_read,
    group_to_read,
    relation_to_read,
)
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.entities import EntityRead
from bot050.api.schemas.ingestion import IngestionJobRead
from bot050.api.schemas.relations import RelationRead
from bot050.api.schemas.scenes import (
    SceneCreate,
    SceneExport,
    SceneRead,
    SceneUpdate,
    SceneWithCounts,
)
from bot050.api.schemas.scenes_generate import SceneGenerateRequest, SceneGenerateResponse
from bot050.api.user_paths import data_uploads_root
from bot050.llm import LLMProvider, get_llm_provider
from bot050.persistence.ids import new_id
from bot050.persistence.models import Document, IngestionJob, Scene
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.commits import make_manual_commit
from bot050.persistence.repositories.documents import DocumentsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.ingestion_jobs import IngestionJobsRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import JobStatus, TriggerMode
from bot050.services.exporters.scene_html_exporter import (
    build_scene_snapshot,
    render_scene_snapshot_html,
)
from bot050.services.graph_service import GraphService
from bot050.services.ingestion_service import IngestionService

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import duckdb

router = APIRouter(prefix="/api/scenes", tags=["scenes"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]

_log = logging.getLogger(__name__)


def get_provider(request: Request) -> LLMProvider:
    return get_llm_provider(merge_llm_settings(request))


ProviderDep = Annotated[LLMProvider, Depends(get_provider)]


class SceneExportLayout(StrEnum):
    BRIEF = "brief"
    DETAILED = "detailed"


def _compact_entity_read(entity: EntityRead) -> EntityRead:
    return entity.model_copy(
        update={
            "description_short": None,
            "source_refs": [],
            "attributes": {},
            "tags": [],
            "extra": {},
            "citations": [],
        }
    )


def _compact_relation_read(relation: RelationRead) -> RelationRead:
    return relation.model_copy(
        update={
            "description_short": None,
            "source_refs": [],
            "attributes": {},
            "tags": [],
            "extra": {},
            "citations": [],
        }
    )


def _job_to_read(job: IngestionJob) -> IngestionJobRead:
    return IngestionJobRead(
        id=job.id,
        document_id=job.document_id,
        scene_id=job.scene_id,
        trigger_mode=job.trigger_mode,
        status=job.status,
        result=job.result,
        error=job.error,
        llm_provider=job.llm_provider,
        llm_token_in=job.llm_token_in,
        llm_token_out=job.llm_token_out,
        attributes=job.attributes,
        extra=job.extra,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
    )


def _to_read(scene: Scene) -> SceneRead:
    return SceneRead(
        id=scene.id,
        name=scene.name,
        description=scene.description,
        attributes=scene.attributes,
        tags=scene.tags,
        extra=scene.extra,
        schema_version=scene.schema_version,
        created_at=scene.created_at,
        updated_at=scene.updated_at,
    )


@router.get("", response_model=ListResponse[SceneWithCounts])
def list_scenes(conn: ConnDep) -> ListResponse[SceneWithCounts]:
    repo = ScenesRepo(conn)
    rels = RelationsRepo(conn)
    scenes = repo.list_alive()
    items: list[SceneWithCounts] = []
    for s in scenes:
        # Counts are best-effort: one corrupt relation row must not take down
        # the entire scene list (empty sidebar / "all scenes vanished").
        try:
            scene_relations = rels.list_by_scene(s.id)
            entity_ids = {r.src_id for r in scene_relations} | {r.dst_id for r in scene_relations}
            rel_count = len(scene_relations)
            ent_count = len(entity_ids)
        except Exception:
            _log.exception("list_scenes: failed to compute counts for scene %r", s.id)
            ent_count = 0
            rel_count = 0
        items.append(
            SceneWithCounts(
                **_to_read(s).model_dump(),
                entity_count=ent_count,
                relation_count=rel_count,
            )
        )
    return ListResponse[SceneWithCounts](items=items)


@router.post("", response_model=SceneRead, status_code=status.HTTP_201_CREATED)
def create_scene(body: SceneCreate, conn: ConnDep) -> SceneRead:
    repo = ScenesRepo(conn)
    if repo.find_alive_by_name(body.name) is not None:
        raise ConflictError(
            "SCENE_NAME_CONFLICT",
            f"scene name {body.name!r} already exists",
        )
    ts = datetime.now(tz=UTC)
    scene = Scene(
        id=new_id(),
        name=body.name,
        description=body.description,
        attributes=body.attributes,
        tags=body.tags,
        extra=body.extra,
        created_at=ts,
        updated_at=ts,
    )
    repo.insert(scene)
    _fork_global_memory_into(conn, scene.id, ts)
    return _to_read(scene)


def _fork_global_memory_into(conn: duckdb.DuckDBPyConnection, scene_id: str, ts: datetime) -> None:
    """Phase C Slice C.6 — snapshot-fork global rules into a new scene.

    Each ``scope='global'`` row is copied as a fresh ``scope='scene'``
    row with the new scene's id. After this call, the new scene and
    the global template are independent: editing the global rule does
    NOT propagate; the agent's per-scene injection only reads
    scope='scene' rows.

    Failures in the fork must NOT roll back scene creation — a missing
    rule fork is recoverable; a missing scene is not. Log and move on.
    """
    from bot050.persistence.ids import new_id as _new_id  # local — avoid cycle
    from bot050.persistence.models import SceneMemory
    from bot050.persistence.repositories.scene_memory import SceneMemoryRepo

    repo = SceneMemoryRepo(conn)
    try:
        templates = repo.list_global_active()
    except Exception:
        return
    for t in templates:
        try:
            repo.insert(
                SceneMemory(
                    id=_new_id(),
                    scope="scene",
                    scene_id=scene_id,
                    kind=t.kind,
                    text=t.text,
                    created_at=ts,
                    updated_at=ts,
                )
            )
        except Exception:
            # Skip bad rows; partial seed is better than zero seed.
            continue


@router.get("/{scene_id}", response_model=SceneRead)
def read_scene(scene_id: str, conn: ConnDep) -> SceneRead:
    repo = ScenesRepo(conn)
    try:
        scene = repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
    return _to_read(scene)


@router.patch("/{scene_id}", response_model=SceneRead)
def update_scene(
    scene_id: str,
    body: SceneUpdate,
    conn: ConnDep,
) -> SceneRead:
    repo = ScenesRepo(conn)
    try:
        existing = repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
    if body.name is not None and body.name != existing.name:
        duplicate = repo.find_alive_by_name(body.name)
        if duplicate is not None and duplicate.id != scene_id:
            raise ConflictError(
                "SCENE_NAME_CONFLICT",
                f"scene name {body.name!r} already exists",
            )
    repo.update(
        scene_id,
        name=body.name,
        description=body.description,
        attributes=body.attributes,
        tags=body.tags,
    )
    return _to_read(repo.get(scene_id))


@router.delete("/{scene_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_scene(scene_id: str, conn: ConnDep) -> Response:
    repo = ScenesRepo(conn)
    try:
        existing = repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
    cid = make_manual_commit(conn, scene_id=scene_id)
    GraphService(conn).delete_scene_cascading(scene_id, actor="user", commit_id=cid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{scene_id}/graph-lite")
def read_scene_graph_lite(scene_id: str, conn: ConnDep) -> dict[str, object]:
    view = GraphService(conn).get_scene_view(scene_id)
    return {
        "scene": _to_read(view.scene).model_dump(mode="json"),
        "entities": [
            [
                entity.id,
                entity.label,
                entity.node_kind.value,
                entity.actor_type,
                entity.sub_entity_ids,
                entity.secondary_actor_types,
            ]
            for entity in view.entities
        ],
        "relations": [
            [
                relation.id,
                relation.src_id,
                relation.dst_id,
                relation.label,
                relation.interaction_type.value,
                relation.direction.value,
                relation.scene_ids,
            ]
            for relation in view.relations
        ],
        "groups": [group_to_read(group).model_dump(mode="json") for group in view.groups],
    }


@router.get("/{scene_id}/export")
def export_scene(
    scene_id: str,
    conn: ConnDep,
    format: str = "json",
    compact: bool = False,
    layout: Annotated[
        SceneExportLayout,
        Query(description="HTML snapshot layout: brief or detailed"),
    ] = SceneExportLayout.DETAILED,
) -> object:
    # Scene-existence check must run before the format guard so unknown scenes
    # produce 404 SCENE_NOT_FOUND rather than 501 NOT_IMPLEMENTED_M9.
    repo = ScenesRepo(conn)
    try:
        existing = repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
    if format not in ("json", "svg", "html"):
        raise BadRequestError(
            "INVALID_FORMAT", f"format must be 'json', 'svg', or 'html' (got {format!r})"
        )
    if format == "html":
        snapshot = build_scene_snapshot(conn, scene_id)
        html_layout = "brief" if layout == SceneExportLayout.BRIEF else "detailed"
        return Response(
            content=render_scene_snapshot_html(snapshot, layout=html_layout),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": content_disposition_attachment(
                    snapshot.scene.name,
                    "html",
                    fallback_id=snapshot.scene.id,
                ),
            },
        )
    if format == "svg":
        raise NotImplementedStub(
            "NOT_IMPLEMENTED_M9", "SVG export is rendered by the frontend (M9)"
        )
    view = GraphService(conn).get_scene_view(scene_id)
    entities = [entity_to_read(e) for e in view.entities]
    relations = [relation_to_read(r) for r in view.relations]
    if compact:
        entities = [_compact_entity_read(e) for e in entities]
        relations = [_compact_relation_read(r) for r in relations]
    return SceneExport(
        scene=_to_read(view.scene),
        entities=entities,
        relations=relations,
        groups=[group_to_read(g) for g in view.groups],
    )


def _sse(event: str, data: object) -> bytes:
    """Format an SSE message frame. Always uses ensure_ascii=False so Chinese
    phase labels survive intact across the wire."""
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n".encode()


@router.post("/{scene_id}/generate/stream")
async def generate_scene_stream(
    scene_id: str,
    body: SceneGenerateRequest,
    conn: ConnDep,
    provider: ProviderDep,
) -> StreamingResponse:
    """SSE variant of /generate that emits phase summaries while the GLM
    request is in flight. The caller fetches the full result via /generate
    or by calling /api/ingestion/{job_id} once the `done` event arrives.

    Stages emitted:
      preparing → calling_llm → parsing → aligning → done | error
    Each stage carries `{phase, label, progress}`; a `counts` event in
    between gives the user instant feedback on how many items GLM produced.
    """

    async def events() -> AsyncIterator[bytes]:
        # Track the GLM background task so the finally-block can cancel
        # it on client disconnect. Without this, a frontend abort closes
        # the SSE TCP connection but the orphan glm_task keeps running
        # for the full timeout window, burning gateway tokens nobody
        # will ever read.
        glm_task: asyncio.Task[Any] | None = None
        try:
            yield _sse(
                "phase",
                {"phase": "preparing", "label": "准备 GLM 调用...", "progress": 5},
            )
            scene_repo = ScenesRepo(conn)
            try:
                scene = scene_repo.get(scene_id)
            except RepoNotFound as exc:
                yield _sse("error", {"message": f"SCENE_NOT_FOUND: {exc}"})
                return
            if scene.deleted_at is not None:
                yield _sse("error", {"message": "SCENE_NOT_FOUND: scene is deleted"})
                return
            existing = EntitiesRepo(conn).list_alive()
            yield _sse(
                "phase",
                {
                    "phase": "calling_llm",
                    "label": "向 GLM 中转站发起流式请求...",
                    "progress": 20,
                },
            )

            # Real-streaming variant: hand the GLM call a progress queue
            # so the gateway's SSE token deltas surface to the browser.
            # Without this, the GLM POST is a 30-300s black box; with it,
            # the user sees "GLM 已生成 1234 字符" tick as bytes arrive.
            # Heartbeats are still emitted in 3s gaps when no token
            # event has arrived — covers the gateway-pre-response window.
            progress_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

            async def push_progress(data: dict[str, Any]) -> None:
                await progress_queue.put(data)

            start = time.monotonic()
            glm_task = asyncio.create_task(
                provider.generate_initial_scene(
                    scene_name=scene.name,
                    scene_description=body.prompt,
                    existing_entities=existing,
                    constraints=body.constraints,
                    progress_cb=push_progress,
                )
            )

            def _progress_for_event(item: dict[str, Any]) -> int:
                # Two-phase mapping that mirrors GLM-5.1's protocol:
                #   thinking phase: 20% → 40% as model reasons
                #   tool_use phase: 40% → 60% as JSON output streams
                # parsing/aligning take it from 65 → 100 afterwards.
                thinking = int(item.get("thinking_chars", 0))
                chars = int(item.get("chars", 0))
                if chars == 0:
                    return min(40, 20 + thinking // 150)
                return min(60, 40 + chars // 150)

            while not glm_task.done():
                try:
                    item = await asyncio.wait_for(progress_queue.get(), timeout=3.0)
                    elapsed = int(time.monotonic() - start)
                    yield _sse(
                        "stream_progress",
                        {
                            **item,
                            "elapsed_seconds": elapsed,
                            "progress": (
                                _progress_for_event(item) if isinstance(item, dict) else 20
                            ),
                        },
                    )
                except TimeoutError:
                    elapsed = int(time.monotonic() - start)
                    yield _sse(
                        "heartbeat",
                        {
                            "elapsed_seconds": elapsed,
                            "label": f"等待 GLM 中转站首字节响应... 已用 {elapsed}s",
                            "progress": min(20, 5 + int(elapsed * 0.3)),
                        },
                    )

            # Drain any progress events queued after task completion.
            while not progress_queue.empty():
                item = progress_queue.get_nowait()
                elapsed = int(time.monotonic() - start)
                yield _sse(
                    "stream_progress",
                    {
                        **item,
                        "elapsed_seconds": elapsed,
                        "progress": (_progress_for_event(item) if isinstance(item, dict) else 60),
                    },
                )

            try:
                extraction = glm_task.result()
            except Exception as exc:
                yield _sse("error", {"message": f"GLM_FAILED: {exc}"})
                return
            yield _sse(
                "counts",
                {
                    "entities": len(extraction.entities),
                    "relations": len(extraction.relations),
                    "groups": len(extraction.groups),
                    "issues": len(extraction.issues),
                },
            )
            yield _sse(
                "phase",
                {
                    "phase": "parsing",
                    "label": (
                        f"已抽取 {len(extraction.entities)} 个实体 / "
                        f"{len(extraction.relations)} 条关系 / "
                        f"{len(extraction.issues)} 个问题"
                    ),
                    "progress": 65,
                },
            )
            yield _sse(
                "phase",
                {
                    "phase": "aligning",
                    "label": "对齐到现有图谱...",
                    "progress": 85,
                },
            )
            aligned = AlignmentService(
                existing_entities=existing,
                relations_repo=RelationsRepo(conn),
            ).align(extraction)
            ts = datetime.now(tz=UTC)
            job = IngestionJob(
                id=new_id(),
                scene_id=scene_id,
                trigger_mode=body.trigger_mode,
                status=JobStatus.AWAITING_REVIEW,
                result={
                    "extraction": extraction.model_dump(mode="json"),
                    "aligned": aligned.model_dump(mode="json"),
                },
                created_at=ts,
                updated_at=ts,
            )
            IngestionJobsRepo(conn).insert(job)
            yield _sse(
                "done",
                {
                    "job_id": job.id,
                    "scene_id": scene_id,
                    "summary": aligned.summary.model_dump(mode="json"),
                    "counts": {
                        "entities": len(extraction.entities),
                        "relations": len(extraction.relations),
                        "groups": len(extraction.groups),
                        "issues": len(extraction.issues),
                    },
                },
            )
        except Exception as exc:  # pragma: no cover - last-resort surface
            yield _sse("error", {"message": f"INTERNAL: {exc}"})
        finally:
            # Cancellation propagation: when the client aborts the
            # stream (or any other path exits this generator), make
            # sure the orphan GLM task gets cancelled. Awaiting it
            # afterward lets httpx's AsyncClient context manager run
            # its __aexit__ and actually close the upstream TCP
            # connection to the gateway — without this, the gateway
            # keeps streaming bytes into a closed socket until its
            # own timeout fires.
            if glm_task is not None and not glm_task.done():
                glm_task.cancel()
                try:
                    await glm_task
                except (asyncio.CancelledError, Exception):
                    pass

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post(
    "/{scene_id}/generate",
    response_model=SceneGenerateResponse,
    status_code=status.HTTP_200_OK,
)
async def generate_scene(
    scene_id: str,
    body: SceneGenerateRequest,
    conn: ConnDep,
    provider: ProviderDep,
) -> SceneGenerateResponse:
    scene_repo = ScenesRepo(conn)
    try:
        scene = scene_repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
    existing = EntitiesRepo(conn).list_alive()
    extraction = await provider.generate_initial_scene(
        scene_name=scene.name,
        scene_description=body.prompt,
        existing_entities=existing,
        constraints=body.constraints,
    )
    aligned = AlignmentService(
        existing_entities=existing,
        relations_repo=RelationsRepo(conn),
    ).align(extraction)
    ts = datetime.now(tz=UTC)
    job = IngestionJob(
        id=new_id(),
        scene_id=scene_id,
        trigger_mode=body.trigger_mode,
        status=JobStatus.AWAITING_REVIEW,
        result={
            "extraction": extraction.model_dump(mode="json"),
            "aligned": aligned.model_dump(mode="json"),
        },
        created_at=ts,
        updated_at=ts,
    )
    IngestionJobsRepo(conn).insert(job)
    return SceneGenerateResponse(
        scene_id=scene_id,
        job_id=job.id,
        extraction=extraction,
        aligned=aligned,
    )


@router.post(
    "/{scene_id}/ingest",
    response_model=IngestionJobRead,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_into_scene(
    scene_id: str,
    conn: ConnDep,
    request: Request,
    provider: ProviderDep,
    file: Annotated[UploadFile, File()],
    trigger_mode: Annotated[TriggerMode, Form()] = TriggerMode.D2,
) -> IngestionJobRead:
    scene_repo = ScenesRepo(conn)
    try:
        scene = scene_repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")

    raw = await file.read()
    assert_payload_size(raw, label="ingest")
    uploads = data_uploads_root(request)
    uploads.mkdir(parents=True, exist_ok=True)
    doc_id = new_id()
    suffix = Path(file.filename or "").suffix
    target = uploads / f"{doc_id}{suffix}"
    target.write_bytes(raw)
    ts = datetime.now(tz=UTC)
    doc = Document(
        id=doc_id,
        filename=file.filename or "unnamed",
        mime_type=file.content_type,
        file_path=str(target),
        scene_id=scene_id,
        uploaded_at=ts,
    )
    DocumentsRepo(conn).insert(doc)
    job = await IngestionService(conn).extract_document(
        scene_id=scene_id,
        document_id=doc_id,
        trigger_mode=trigger_mode,
        provider=provider,
    )
    return _job_to_read(job)


@router.post("/{scene_id}/ingest/stream")
async def ingest_into_scene_stream(
    scene_id: str,
    conn: ConnDep,
    request: Request,
    provider: ProviderDep,
    file: Annotated[UploadFile, File()],
    trigger_mode: Annotated[TriggerMode, Form()] = TriggerMode.D2,
) -> StreamingResponse:
    """SSE variant of /ingest. The actual extraction work happens inside
    IngestionService.extract_document, which now accepts a progress
    callback we pipe into this stream via an asyncio.Queue. The user
    sees: parsing_doc → chunking → chunk_done × N → aligning → counts
    → done. Per-chunk events make the previously-opaque 30-180s wait
    legible — the user can watch chunks tick by in real time."""
    scene_repo = ScenesRepo(conn)
    try:
        scene = scene_repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")

    # Read + persist the upload synchronously before streaming begins —
    # the file body must be drained before the request handler returns
    # control to the streaming loop.
    raw = await file.read()
    assert_payload_size(raw, label="ingest")
    uploads = data_uploads_root(request)
    uploads.mkdir(parents=True, exist_ok=True)
    doc_id = new_id()
    suffix = Path(file.filename or "").suffix
    target = uploads / f"{doc_id}{suffix}"
    target.write_bytes(raw)
    ts = datetime.now(tz=UTC)
    DocumentsRepo(conn).insert(
        Document(
            id=doc_id,
            filename=file.filename or "unnamed",
            mime_type=file.content_type,
            file_path=str(target),
            scene_id=scene_id,
            uploaded_at=ts,
        )
    )

    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def progress_cb(event: str, data: dict[str, Any]) -> None:
        await queue.put((event, data))

    async def run_ingestion() -> None:
        try:
            job = await IngestionService(conn).extract_document(
                scene_id=scene_id,
                document_id=doc_id,
                trigger_mode=trigger_mode,
                provider=provider,
                progress_cb=progress_cb,
            )
            await queue.put(
                (
                    "done",
                    {
                        "job_id": job.id,
                        "scene_id": scene_id,
                        "document_id": doc_id,
                    },
                )
            )
        except Exception as exc:  # pragma: no cover - surfaced via SSE
            await queue.put(("error", {"message": f"INGESTION_FAILED: {exc}"}))
        finally:
            await queue.put(None)  # sentinel — ends the consumer loop

    async def events() -> AsyncIterator[bytes]:
        # Mirror the cancellation pattern from /generate/stream — the
        # ingestion task fires N parallel GLM calls (one per chunk),
        # each potentially long-running. Without explicit cancel on
        # client disconnect, every orphan call burns its full timeout.
        task: asyncio.Task[None] | None = None
        try:
            yield _sse(
                "phase",
                {
                    "phase": "uploading",
                    "label": f"已接收 {file.filename}，启动抽取...",
                    "progress": 5,
                },
            )
            task = asyncio.create_task(run_ingestion())
            while True:
                item = await queue.get()
                if item is None:
                    break
                event, data = item
                yield _sse(event, data)
            await task
        finally:
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

    return StreamingResponse(events(), media_type="text/event-stream")
