"""/api/scenes/{scene_id}/memory — Phase C Slice C.5.

Lightweight CRUD over scope='scene' rows so the right-side UI can show
+ delete + add per-scene rules without going through the agent. The
agent's own writes (via remember_rule / forget_rule tools) hit the same
table; both surfaces are equivalent.

Global rules (scope='global') are intentionally NOT exposed here — they
live in the same table but are managed out-of-band (seed at provisioning
time, fork into new scenes at scene-creation time).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.schemas.scene_memory import (
    SceneMemoryCreate,
    SceneMemoryList,
    SceneMemoryRead,
)
from bot050.persistence.ids import new_id
from bot050.persistence.models import SceneMemory
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.scene_memory import SceneMemoryRepo
from bot050.persistence.repositories.scenes import ScenesRepo

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/scenes/{scene_id}/memory", tags=["scene-memory"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


def _assert_scene_alive(conn: duckdb.DuckDBPyConnection, scene_id: str) -> None:
    try:
        scene = ScenesRepo(conn).get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")


@router.get("", response_model=SceneMemoryList)
def list_scene_memory(scene_id: str, conn: ConnDep) -> SceneMemoryList:
    _assert_scene_alive(conn, scene_id)
    rows = SceneMemoryRepo(conn).list_active_for_scene(scene_id)
    return SceneMemoryList.from_rows(rows)


@router.post(
    "",
    response_model=SceneMemoryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_scene_memory(scene_id: str, body: SceneMemoryCreate, conn: ConnDep) -> SceneMemoryRead:
    """User-driven add (e.g. typed into the right-side rules panel).

    Mirrors what the agent's `remember_rule` tool does — both produce
    scope='scene' rows. We keep the two surfaces independent so the UI
    can write rules without an active agent session.
    """
    _assert_scene_alive(conn, scene_id)
    ts = datetime.now(tz=UTC)
    mem = SceneMemory(
        id=new_id(),
        scope="scene",
        scene_id=scene_id,
        kind=body.kind,
        text=body.text,
        created_at=ts,
        updated_at=ts,
    )
    SceneMemoryRepo(conn).insert(mem)
    return SceneMemoryRead.from_row(mem)


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_scene_memory(scene_id: str, memory_id: str, conn: ConnDep) -> Response:
    _assert_scene_alive(conn, scene_id)
    repo = SceneMemoryRepo(conn)
    try:
        mem = repo.get(memory_id)
    except RepoNotFound as exc:
        raise NotFoundError("MEMORY_NOT_FOUND", str(exc)) from exc
    if mem.scope != "scene" or mem.scene_id != scene_id:
        raise NotFoundError(
            "MEMORY_NOT_FOUND",
            f"memory {memory_id!r} is not a rule of scene {scene_id!r}",
        )
    if mem.deleted_at is None:
        repo.soft_delete(memory_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
