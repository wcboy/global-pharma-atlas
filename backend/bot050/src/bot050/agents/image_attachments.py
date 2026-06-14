"""Inline image attachment helpers for multimodal agent turns."""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bot050.api.errors import NotFoundError
from bot050.api.user_paths import attachments_disk_root_for_user
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Attachment


def _image_media_type(att: Attachment) -> str | None:
    mime = (att.mime_type or "").lower()
    if mime.startswith("image/"):
        return mime
    guessed, _ = mimetypes.guess_type(att.filename)
    if guessed and guessed.lower().startswith("image/"):
        return guessed.lower()
    return None


def image_blocks_for_attachments(
    *,
    conn: duckdb.DuckDBPyConnection,
    scene_id: str,
    attachment_ids: list[str],
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    """Load image attachments as Anthropic-compatible content blocks.

    Non-image attachment ids are validated but skipped: those files still
    follow the existing list_attachments/read_attachment tool path. Image
    files are inlined so vision-capable providers can inspect pixels in
    the same model turn where the user sends them.
    """
    if not attachment_ids:
        return []

    repo = AttachmentsRepo(conn)
    root = attachments_disk_root_for_user(user_id)
    blocks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for attachment_id in attachment_ids:
        if attachment_id in seen:
            continue
        seen.add(attachment_id)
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

        media_type = _image_media_type(att)
        if media_type is None:
            continue

        abs_path = root / att.storage_path
        if not abs_path.exists():
            raise NotFoundError(
                "ATTACHMENT_FILE_MISSING",
                f"attachment {attachment_id!r} row exists but file at {att.storage_path!r} is gone",
            )
        data = base64.b64encode(Path(abs_path).read_bytes()).decode("ascii")
        blocks.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": data,
                },
            }
        )
    return blocks
