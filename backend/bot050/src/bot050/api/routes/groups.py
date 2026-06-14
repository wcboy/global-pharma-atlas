"""/api/groups — scene-scoped grouping overlays."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.groups import GroupCreate, GroupRead, GroupUpdate
from bot050.persistence.ids import new_id
from bot050.persistence.models import Group
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.commits import make_manual_commit
from bot050.persistence.repositories.groups import GroupsRepo

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/groups", tags=["groups"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


from bot050.api.mappers import group_to_read as _to_read  # noqa: E402


@router.post("", response_model=GroupRead, status_code=status.HTTP_201_CREATED)
def create_group(body: GroupCreate, conn: ConnDep) -> GroupRead:
    ts = datetime.now(tz=UTC)
    g = Group(
        id=new_id(),
        label=body.label,
        member_node_ids=body.member_node_ids,
        scene_ids=body.scene_ids,
        description=body.description,
        semantic_type=body.semantic_type,
        source_refs=body.source_refs,
        created_via=body.created_via,
        attributes=body.attributes,
        tags=body.tags,
        extra=body.extra,
        created_at=ts,
        updated_at=ts,
    )
    cid = make_manual_commit(conn, scene_id=g.scene_ids[0] if g.scene_ids else None)
    GroupsRepo(conn).insert(g, actor="user", commit_id=cid)
    return _to_read(g)


@router.get("", response_model=ListResponse[GroupRead])
def list_groups(
    conn: ConnDep,
    scene_id: str | None = Query(default=None),
) -> ListResponse[GroupRead]:
    repo = GroupsRepo(conn)
    if scene_id is None:
        rows = conn.execute(
            "SELECT id FROM groups WHERE deleted_at IS NULL ORDER BY created_at"
        ).fetchall()
        items = [_to_read(repo.get(r[0])) for r in rows]
    else:
        assert_scene_alive(conn, scene_id)
        items = [_to_read(g) for g in repo.list_by_scene(scene_id)]
    return ListResponse[GroupRead](items=items)


@router.patch("/{group_id}", response_model=GroupRead)
def update_group(
    group_id: str,
    body: GroupUpdate,
    conn: ConnDep,
) -> GroupRead:
    repo = GroupsRepo(conn)
    try:
        existing = repo.get(group_id)
    except RepoNotFound as exc:
        raise NotFoundError("GROUP_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("GROUP_NOT_FOUND", f"group {group_id!r} is deleted")
    cid = make_manual_commit(conn, scene_id=existing.scene_ids[0] if existing.scene_ids else None)
    repo.update(
        group_id,
        label=body.label,
        description=body.description,
        member_node_ids=body.member_node_ids,
        semantic_type=body.semantic_type,
        attributes=body.attributes,
        tags=body.tags,
        actor="user",
        commit_id=cid,
    )
    return _to_read(repo.get(group_id))


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(group_id: str, conn: ConnDep) -> Response:
    repo = GroupsRepo(conn)
    try:
        existing = repo.get(group_id)
    except RepoNotFound as exc:
        raise NotFoundError("GROUP_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("GROUP_NOT_FOUND", f"group {group_id!r} is deleted")
    cid = make_manual_commit(conn, scene_id=existing.scene_ids[0] if existing.scene_ids else None)
    repo.soft_delete(group_id, actor="user", commit_id=cid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
