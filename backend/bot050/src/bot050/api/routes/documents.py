"""/api/documents — file upload (no extraction) + list/delete."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import Response

from bot050.api._upload_guard import assert_payload_size
from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.documents import DocumentRead
from bot050.api.user_paths import data_uploads_root
from bot050.persistence.ids import new_id
from bot050.persistence.models import Document
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.documents import DocumentsRepo

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/documents", tags=["documents"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


from bot050.api.mappers import document_to_read as _to_read  # noqa: E402


@router.post("/upload", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_document(
    request: Request,
    conn: ConnDep,
    file: Annotated[UploadFile, File()],
    scene_id: Annotated[str | None, Form()] = None,
) -> DocumentRead:
    raw = file.file.read()
    assert_payload_size(raw, label="document")
    uploads = data_uploads_root(request)
    uploads.mkdir(parents=True, exist_ok=True)
    doc_id = new_id()
    suffix = Path(file.filename or "").suffix
    target = uploads / f"{doc_id}{suffix}"
    target.write_bytes(raw)

    doc = Document(
        id=doc_id,
        filename=file.filename or "unnamed",
        mime_type=file.content_type,
        file_path=str(target),
        scene_id=scene_id,
        uploaded_at=datetime.now(tz=UTC),
    )
    DocumentsRepo(conn).insert(doc)
    return _to_read(doc)


@router.get("", response_model=ListResponse[DocumentRead])
def list_documents(
    conn: ConnDep,
    scene_id: Annotated[str | None, Query()] = None,
) -> ListResponse[DocumentRead]:
    repo = DocumentsRepo(conn)
    if scene_id is None:
        rows = conn.execute(
            "SELECT id FROM documents WHERE deleted_at IS NULL ORDER BY uploaded_at"
        ).fetchall()
        items = [_to_read(repo.get(r[0])) for r in rows]
    else:
        assert_scene_alive(conn, scene_id)
        items = [_to_read(d) for d in repo.list_by_scene(scene_id)]
    return ListResponse[DocumentRead](items=items)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, conn: ConnDep) -> Response:
    repo = DocumentsRepo(conn)
    try:
        existing = repo.get(document_id)
    except RepoNotFound as exc:
        raise NotFoundError("DOCUMENT_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("DOCUMENT_NOT_FOUND", f"document {document_id!r} is deleted")
    repo.soft_delete(document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
