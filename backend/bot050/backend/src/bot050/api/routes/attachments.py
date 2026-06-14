"""/api/scenes/{scene_id}/attachments — chat-uploaded files.

Slice A of Phase C (chat-driven file ingestion). The chat panel uploads
here when the user clicks the 📎 button; subsequent slices add the
agent's `read_attachment` tool (B) and the chat-panel UI (C).

Storage layout on disk:
    <attachments_root>/scenes/<scene_id>/attachments/<id><ext>

The on-disk path is NEVER exposed to the client — downloads go through
GET /api/scenes/{scene_id}/attachments/{attachment_id} which streams the
file with the original filename in Content-Disposition.

Hashing: every upload is sha256'd at write time so duplicate detection
becomes trivial in later slices (we don't dedupe yet — keeping each
upload as its own row preserves the agent's "I see a new file" cue).
"""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from fastapi.responses import FileResponse, Response

from bot050.api._upload_guard import assert_payload_size
from bot050.api.dependencies import get_conn
from bot050.api.errors import NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.attachments import AttachmentList, AttachmentRead
from bot050.api.user_paths import attachments_disk_root
from bot050.persistence.ids import new_id
from bot050.persistence.models import Attachment
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/scenes/{scene_id}/attachments", tags=["attachments"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]

_log = logging.getLogger(__name__)


from bot050.api.mappers import attachment_to_read as _to_read  # noqa: E402


def _scene_attachments_dir(scene_id: str, request: Request) -> Path:
    """Resolve the on-disk folder that holds this scene's attachments.

    Under multi-user mode, files live under ``attachments_root/users/<id>/``.
    """
    return attachments_disk_root(request) / "scenes" / scene_id / "attachments"


def _relative_storage_path(scene_id: str, attachment_id: str, suffix: str) -> str:
    """The path we persist into attachments.storage_path.

    Stored relative to attachments_root so the data dir can move without
    rewriting rows. Always uses POSIX separators for consistency on
    Windows checkouts (the path is a key, not a filesystem operation).
    """
    return f"scenes/{scene_id}/attachments/{attachment_id}{suffix}"


@router.post(
    "",
    response_model=AttachmentRead,
    status_code=status.HTTP_201_CREATED,
)
def upload_attachment(
    scene_id: str,
    request: Request,
    conn: ConnDep,
    file: Annotated[UploadFile, File()],
) -> AttachmentRead:
    """Upload a file for the agent to read.

    Storage: writes the raw bytes to
    <attachments_root>/scenes/<scene_id>/attachments/<id><ext> and
    persists a row. The chat panel surfaces the new file as a pill in
    the conversation; the agent's read_attachment tool (Slice B) loads
    from disk on demand.

    Returns 413 if the file exceeds the configured max_upload_bytes
    ceiling (Sec-2). Body is read once for size+sha256+disk write —
    UploadFile already spools to disk, so memory usage stays bounded.
    """
    assert_scene_alive(conn, scene_id)

    # Read once into memory: we need the bytes for size, sha256, AND
    # the disk write. UploadFile's underlying spool handles >RAM data
    # gracefully; the 50MB cap caps the worst case.
    raw = file.file.read()
    assert_payload_size(raw, label="attachment")

    attachment_id = new_id()
    suffix = Path(file.filename or "").suffix
    folder = _scene_attachments_dir(scene_id, request)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{attachment_id}{suffix}"
    target.write_bytes(raw)

    sha = hashlib.sha256(raw).hexdigest()
    att = Attachment(
        id=attachment_id,
        scene_id=scene_id,
        filename=file.filename or "unnamed",
        mime_type=file.content_type,
        size_bytes=len(raw),
        sha256=sha,
        storage_path=_relative_storage_path(scene_id, attachment_id, suffix),
        uploaded_at=datetime.now(tz=UTC),
    )
    AttachmentsRepo(conn).insert(att)
    _log.info(
        "attachment uploaded scene=%s id=%s size=%d filename=%s",
        scene_id,
        attachment_id,
        len(raw),
        file.filename,
    )
    return _to_read(att)


@router.get("", response_model=AttachmentList)
def list_attachments(scene_id: str, conn: ConnDep) -> AttachmentList:
    """List undeleted attachments for this scene, oldest first.

    Used by the future "files" panel for browser-clickable download
    links AND by the chat panel for the system-level "agent already
    sees: a.pdf, b.docx" cue.
    """
    assert_scene_alive(conn, scene_id)
    rows = AttachmentsRepo(conn).list_by_scene(scene_id)
    return AttachmentList.from_rows(rows)


@router.get("/{attachment_id}")
def download_attachment(
    scene_id: str, attachment_id: str, request: Request, conn: ConnDep
) -> FileResponse:
    """Stream the raw bytes back with the original filename.

    Browser direct-link friendly: clicking the file pill in the panel
    triggers a normal download via Content-Disposition. The on-disk
    path (storage_path) is reconstructed from settings.attachments_root
    so a relocated data dir picks up the new root automatically.
    """
    assert_scene_alive(conn, scene_id)
    repo = AttachmentsRepo(conn)
    try:
        att = repo.get(attachment_id)
    except RepoNotFound as exc:
        raise NotFoundError("ATTACHMENT_NOT_FOUND", str(exc)) from exc
    if att.scene_id != scene_id:
        raise NotFoundError(
            "ATTACHMENT_NOT_FOUND",
            f"attachment {attachment_id!r} does not belong to scene {scene_id!r}",
        )
    if att.deleted_at is not None:
        raise NotFoundError("ATTACHMENT_NOT_FOUND", f"attachment {attachment_id!r} is deleted")
    abs_path = attachments_disk_root(request) / att.storage_path
    if not abs_path.exists():
        # Row exists but file was wiped out-of-band (e.g. someone deleted
        # the data dir). Surface a clear error so the chat panel can show
        # a "file missing on disk" badge instead of crashing.
        raise NotFoundError(
            "ATTACHMENT_FILE_MISSING",
            f"attachment {attachment_id!r} row exists but file at {att.storage_path!r} is gone",
        )
    return FileResponse(
        path=str(abs_path),
        filename=att.filename,
        media_type=att.mime_type or "application/octet-stream",
    )


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    scene_id: str, attachment_id: str, request: Request, conn: ConnDep
) -> Response:
    """Soft-delete the row + unlink the file on disk.

    We unlink rather than retain because attachments are user-uploaded
    content with no audit value — once the user removes one we shouldn't
    keep the bytes around. The row stays for foreign-key integrity in
    case a future agent_messages table references it.
    """
    assert_scene_alive(conn, scene_id)
    repo = AttachmentsRepo(conn)
    try:
        att = repo.get(attachment_id)
    except RepoNotFound as exc:
        raise NotFoundError("ATTACHMENT_NOT_FOUND", str(exc)) from exc
    if att.scene_id != scene_id:
        raise NotFoundError(
            "ATTACHMENT_NOT_FOUND",
            f"attachment {attachment_id!r} does not belong to scene {scene_id!r}",
        )
    if att.deleted_at is not None:
        # Idempotent: re-deleting a deleted row is fine.
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    abs_path = attachments_disk_root(request) / att.storage_path
    if abs_path.exists():
        try:
            os.unlink(abs_path)
        except OSError as exc:
            # Log but proceed with row delete — leaving an orphan row
            # pointing at a half-removed file would be worse than a
            # rare orphan file on disk.
            _log.warning("failed to unlink attachment file %s: %s", abs_path, exc)
    repo.soft_delete(attachment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
