"""/api/issues — scene-scoped policy-implementation problem CRUD."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.issues import IssueCreate, IssueRead, IssueUpdate, SolutionRead
from bot050.persistence.ids import new_id
from bot050.persistence.models import Issue, Solution
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/issues", tags=["issues"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


from bot050.api.mappers import (  # noqa: E402
    issue_to_read as _to_read,
    solution_to_read as _solution_to_read,
)


@router.post("", response_model=IssueRead, status_code=status.HTTP_201_CREATED)
def create_issue(body: IssueCreate, conn: ConnDep) -> IssueRead:
    assert_scene_alive(conn, body.scene_id)
    ts = datetime.now(tz=UTC)
    issue = Issue(
        id=new_id(),
        scene_id=body.scene_id,
        label=body.label,
        severity=body.severity,
        status=body.status,
        description=body.description,
        anchored_entity_ids=body.anchored_entity_ids,
        anchored_relation_ids=body.anchored_relation_ids,
        source_doc_ids=body.source_doc_ids,
        resolution_notes=body.resolution_notes,
        created_via=body.created_via,
        attributes=body.attributes,
        tags=body.tags,
        extra=body.extra,
        created_at=ts,
        updated_at=ts,
    )
    IssuesRepo(conn).insert(issue)
    return _to_read(issue)


@router.get("", response_model=ListResponse[IssueRead])
def list_issues(
    conn: ConnDep,
    scene_id: Annotated[str, Query(description="Scene to list issues for")],
) -> ListResponse[IssueRead]:
    assert_scene_alive(conn, scene_id)
    repo = IssuesRepo(conn)
    solutions_repo = SolutionsRepo(conn)
    items = [_to_read(i, solutions_repo.list_by_issue(i.id)) for i in repo.list_by_scene(scene_id)]
    return ListResponse[IssueRead](items=items)


@router.get("/{issue_id}", response_model=IssueRead)
def read_issue(issue_id: str, conn: ConnDep) -> IssueRead:
    repo = IssuesRepo(conn)
    try:
        issue = repo.get(issue_id)
    except RepoNotFound as exc:
        raise NotFoundError("ISSUE_NOT_FOUND", str(exc)) from exc
    if issue.deleted_at is not None:
        raise NotFoundError("ISSUE_NOT_FOUND", f"issue {issue_id!r} is deleted")
    return _to_read(issue, SolutionsRepo(conn).list_by_issue(issue.id))


@router.patch("/{issue_id}", response_model=IssueRead)
def update_issue(issue_id: str, body: IssueUpdate, conn: ConnDep) -> IssueRead:
    repo = IssuesRepo(conn)
    try:
        existing = repo.get(issue_id)
    except RepoNotFound as exc:
        raise NotFoundError("ISSUE_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("ISSUE_NOT_FOUND", f"issue {issue_id!r} is deleted")
    repo.update(
        issue_id,
        label=body.label,
        severity=body.severity.value if body.severity is not None else None,
        status=body.status.value if body.status is not None else None,
        description=body.description,
        anchored_entity_ids=body.anchored_entity_ids,
        anchored_relation_ids=body.anchored_relation_ids,
        source_doc_ids=body.source_doc_ids,
        resolution_notes=body.resolution_notes,
        attributes=body.attributes,
        tags=body.tags,
    )
    updated = repo.get(issue_id)
    return _to_read(updated, SolutionsRepo(conn).list_by_issue(updated.id))


@router.delete("/{issue_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_issue(issue_id: str, conn: ConnDep) -> Response:
    repo = IssuesRepo(conn)
    try:
        existing = repo.get(issue_id)
    except RepoNotFound as exc:
        raise NotFoundError("ISSUE_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    repo.soft_delete(issue_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
