"""GET /api/config — used by the frontend on bootstrap to populate the
node/edge palette and trigger-mode selector."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends

from bot050.api.dependencies import get_conn
from bot050.api.schemas.config import ActorTypeOption, ConfigRead
from bot050.config import get_settings
from bot050.persistence.repositories.actor_types import ActorTypesRepo
from bot050.persistence.types import (
    Direction,
    EdgeType,
    GroupSemanticType,
    TriggerMode,
)

if TYPE_CHECKING:
    import duckdb

router = APIRouter(tags=["config"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


@router.get("/api/config", response_model=ConfigRead)
def read_config(conn: ConnDep) -> ConfigRead:
    repo = ActorTypesRepo(conn)
    types = repo.list_all()
    return ConfigRead(
        actor_types=[
            ActorTypeOption(
                type_key=t.type_key,
                display_name=t.display_name,
                default_color=t.default_color,
                default_shape=t.default_shape,
                is_builtin=t.is_builtin,
            )
            for t in types
        ],
        edge_types=[e.value for e in EdgeType],
        group_semantic_types=[g.value for g in GroupSemanticType],
        trigger_modes=[t.value for t in TriggerMode],
        directions=[d.value for d in Direction],
        llm_provider=get_settings().llm_provider,
    )
