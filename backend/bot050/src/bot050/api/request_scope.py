"""Context-local values for code paths that lack a Starlette Request (e.g. agent tools)."""

from __future__ import annotations

from contextvars import ContextVar

_attachment_user_id: ContextVar[str | None] = ContextVar("bot050_attachment_user_id", default=None)


def set_attachment_disk_user_id(user_id: str | None) -> None:
    _attachment_user_id.set(user_id)


def get_attachment_disk_user_id() -> str | None:
    return _attachment_user_id.get()
