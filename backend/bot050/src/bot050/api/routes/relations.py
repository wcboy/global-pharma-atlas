"""/api/relations — scene-scoped edges."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.relations import (
    RelationBatchCreate,
    RelationBatchResponse,
    RelationCreate,
    RelationRead,
    RelationUpdate,
)
from bot050.persistence.ids import new_id
from bot050.persistence.models import Relation
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.commits import make_manual_commit
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.services.graph_service import GraphService

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/relations", tags=["relations"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


from bot050.api.mappers import relation_to_read as _to_read  # noqa: E402


def _assert_endpoint_alive(conn: duckdb.DuckDBPyConnection, eid: str) -> None:
    repo = EntitiesRepo(conn)
    try:
        entity = repo.get(eid)
    except RepoNotFound as exc:
        raise NotFoundError("ENTITY_NOT_FOUND", f"entity {eid!r} not found") from exc
    if entity.deleted_at is not None:
        raise NotFoundError("ENTITY_NOT_FOUND", f"entity {eid!r} is deleted")


@router.post("", response_model=RelationRead, status_code=status.HTTP_201_CREATED)
def create_relation(body: RelationCreate, conn: ConnDep) -> RelationRead:
    _assert_endpoint_alive(conn, body.src_id)
    _assert_endpoint_alive(conn, body.dst_id)
    ts = datetime.now(tz=UTC)
    rel = Relation(
        id=new_id(),
        src_id=body.src_id,
        dst_id=body.dst_id,
        scene_ids=body.scene_ids,
        label=body.label,
        interaction_type=body.interaction_type,
        direction=body.direction,
        description_short=body.description_short,
        created_via=body.created_via,
        attributes=body.attributes,
        tags=body.tags,
        extra=body.extra,
        created_at=ts,
        updated_at=ts,
    )
    cid = make_manual_commit(conn, scene_id=rel.scene_ids[0] if rel.scene_ids else None)
    RelationsRepo(conn).insert(rel, actor="user", commit_id=cid)
    return _to_read(rel)


@router.post(
    "/batch",
    response_model=RelationBatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def batch_create_relations(
    body: RelationBatchCreate,
    conn: ConnDep,
) -> RelationBatchResponse:
    if not body.items:
        return RelationBatchResponse(ids=[])
    items = [it.model_dump(mode="json") for it in body.items]
    # Pick a scene_id for the commit row from the first item with scene_ids;
    # batches that span scenes still get a single commit, surfaced under
    # whichever scene's timeline that first scene_id resolves to. Pure
    # cross-scene batches are rare in practice.
    first_scene: str | None = None
    for it in items:
        scene_ids = it.get("scene_ids") or []
        if scene_ids:
            first_scene = str(scene_ids[0])
            break
    cid = make_manual_commit(conn, scene_id=first_scene)
    ids = GraphService(conn).batch_create_relations(items, actor="user", commit_id=cid)
    return RelationBatchResponse(ids=ids)


@router.get("", response_model=ListResponse[RelationRead])
def list_relations(
    conn: ConnDep,
    scene_id: str | None = Query(default=None),
) -> ListResponse[RelationRead]:
    repo = RelationsRepo(conn)
    if scene_id is None:
        rows = conn.execute(
            "SELECT id FROM relations WHERE deleted_at IS NULL ORDER BY created_at"
        ).fetchall()
        items = [_to_read(repo.get(r[0])) for r in rows]
        return ListResponse[RelationRead](items=items)
    assert_scene_alive(conn, scene_id)
    items = [_to_read(r) for r in repo.list_by_scene(scene_id)]
    return ListResponse[RelationRead](items=items)


@router.patch("/{relation_id}", response_model=RelationRead)
def update_relation(
    relation_id: str,
    body: RelationUpdate,
    conn: ConnDep,
) -> RelationRead:
    repo = RelationsRepo(conn)
    try:
        existing = repo.get(relation_id)
    except RepoNotFound as exc:
        raise NotFoundError("RELATION_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("RELATION_NOT_FOUND", f"relation {relation_id!r} is deleted")
    cid = make_manual_commit(conn, scene_id=existing.scene_ids[0] if existing.scene_ids else None)
    repo.update(
        relation_id,
        label=body.label,
        interaction_type=body.interaction_type,
        description_short=body.description_short,
        direction=body.direction,
        attributes=body.attributes,
        tags=body.tags,
        actor="user",
        commit_id=cid,
    )
    return _to_read(repo.get(relation_id))


@router.delete("/{relation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_relation(relation_id: str, conn: ConnDep) -> Response:
    repo = RelationsRepo(conn)
    try:
        existing = repo.get(relation_id)
    except RepoNotFound as exc:
        raise NotFoundError("RELATION_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("RELATION_NOT_FOUND", f"relation {relation_id!r} is deleted")
    cid = make_manual_commit(conn, scene_id=existing.scene_ids[0] if existing.scene_ids else None)
    repo.soft_delete(relation_id, actor="user", commit_id=cid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
