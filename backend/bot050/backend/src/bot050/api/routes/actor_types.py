"""/api/actor-types — controlled vocabulary, builtin + custom."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

import duckdb
from fastapi import APIRouter, Depends, status
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.errors import ConflictError, NotFoundError
from bot050.api.schemas.actor_types import ActorTypeCreate, ActorTypeRead
from bot050.api.schemas.common import ListResponse
from bot050.persistence.repositories.actor_types import ActorTypesRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound

if TYPE_CHECKING:
    from bot050.persistence.models import ActorTypeRecord

router = APIRouter(prefix="/api/actor-types", tags=["actor-types"])

ConnDep = Annotated[duckdb.DuckDBPyConnection, Depends(get_conn)]


from bot050.api.mappers import actor_type_to_read as _to_read  # noqa: E402


@router.get("", response_model=ListResponse[ActorTypeRead])
def list_actor_types(conn: ConnDep) -> ListResponse[ActorTypeRead]:
    repo = ActorTypesRepo(conn)
    items = [_to_read(a) for a in repo.list_all()]
    return ListResponse[ActorTypeRead](items=items)


@router.post("", response_model=ActorTypeRead, status_code=status.HTTP_201_CREATED)
def create_actor_type(body: ActorTypeCreate, conn: ConnDep) -> ActorTypeRead:
    repo = ActorTypesRepo(conn)
    type_key = f"custom:{body.type_key_suffix}"
    # Check for duplicate before insert — cleaner than DuckDB PK violation.
    try:
        repo.get(type_key)
    except RepoNotFound:
        pass
    else:
        raise ConflictError("ACTOR_TYPE_IN_USE", f"actor_type {type_key!r} already exists")
    repo.insert_custom(
        type_key=type_key,
        display_name=body.display_name,
        default_color=body.default_color,
        default_shape=body.default_shape,
        attributes=body.attributes,
        extra=body.extra,
    )
    return _to_read(repo.get(type_key))


@router.delete("/{type_key:path}", status_code=status.HTTP_204_NO_CONTENT)
def delete_actor_type(type_key: str, conn: ConnDep) -> Response:
    repo = ActorTypesRepo(conn)
    try:
        existing = repo.get(type_key)
    except RepoNotFound as exc:
        raise NotFoundError("ACTOR_TYPE_NOT_FOUND", f"actor_type {type_key!r} not found") from exc
    if existing.is_builtin:
        raise ConflictError("ACTOR_TYPE_IN_USE", "cannot delete a builtin actor type")
    try:
        repo.delete_custom(type_key)
    except duckdb.Error as exc:
        # M1's repo raises if the type is referenced by entities (FK guard).
        raise ConflictError("ACTOR_TYPE_IN_USE", f"actor_type {type_key!r} is in use") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
