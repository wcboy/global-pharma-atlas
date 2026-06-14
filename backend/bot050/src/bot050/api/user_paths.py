"""Per-user disk roots when multi-user (JWT) mode is enabled."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from bot050.config import get_settings

if TYPE_CHECKING:
    from starlette.requests import Request


def attachments_disk_root_for_user(user_id: str | None) -> Path:
    """Root directory for chat attachments (contains ``scenes/``)."""
    base = Path(get_settings().attachments_root)
    if user_id and get_settings().jwt_secret:
        return base / "users" / user_id
    return base


def attachments_disk_root(request: Request | None) -> Path:
    uid = getattr(request.state, "user_id", None) if request is not None else None
    return attachments_disk_root_for_user(uid)


def data_uploads_root(request: Request | None) -> Path:
    base = Path(get_settings().data_uploads_dir)
    uid = getattr(request.state, "user_id", None) if request is not None else None
    if uid and get_settings().jwt_secret:
        return base.parent / "users" / uid / "uploads"
    return base
