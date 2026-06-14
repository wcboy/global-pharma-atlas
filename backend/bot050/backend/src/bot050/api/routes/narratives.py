"""/api/narratives — append-only with content-hash dedup."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.narratives import NarrativeCreate, NarrativeRead
from bot050.persistence.repositories.base import now as _now_ts
from bot050.persistence.repositories.narratives import NarrativesRepo
from bot050.persistence.types import ParentType  # noqa: TC001 — FastAPI resolves at runtime
from bot050.services.narrative_service import NarrativeService

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Narrative

router = APIRouter(prefix="/api/narratives", tags=["narratives"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


from bot050.api.mappers import narrative_to_read as _to_read  # noqa: E402


@router.post("", response_model=NarrativeRead, status_code=status.HTTP_201_CREATED)
def create_narrative(body: NarrativeCreate, conn: ConnDep) -> NarrativeRead:
    svc = NarrativeService(conn)
    n = svc.add_narrative(
        parent_type=body.parent_type,
        parent_id=body.parent_id,
        scene_id=body.scene_id,
        text=body.text,
        source_ref=body.source_ref,
    )
    return _to_read(n)


@router.get("", response_model=ListResponse[NarrativeRead])
def list_narratives(
    conn: ConnDep,
    parent_type: Annotated[ParentType, Query()],
    parent_id: Annotated[str, Query()],
    scene_id: Annotated[str | None, Query()] = None,
) -> ListResponse[NarrativeRead]:
    repo = NarrativesRepo(conn)
    items = [_to_read(n) for n in repo.list_by_parent(parent_type, parent_id, scene_id=scene_id)]
    return ListResponse[NarrativeRead](items=items)


@router.delete("/{narrative_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_narrative(narrative_id: str, conn: ConnDep) -> Response:
    # NarrativesRepo doesn't expose soft_delete in M1; do it inline.
    row = conn.execute("SELECT deleted_at FROM narratives WHERE id = ?", [narrative_id]).fetchone()
    if row is None:
        raise NotFoundError("NARRATIVE_NOT_FOUND", f"narrative {narrative_id!r} not found")
    if row[0] is not None:
        raise NotFoundError("NARRATIVE_NOT_FOUND", f"narrative {narrative_id!r} is deleted")
    conn.execute("UPDATE narratives SET deleted_at = ? WHERE id = ?", [_now_ts(), narrative_id])
    return Response(status_code=status.HTTP_204_NO_CONTENT)
