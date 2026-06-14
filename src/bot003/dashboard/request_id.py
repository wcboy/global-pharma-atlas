"""X-Request-ID propagation for the Flask dashboard (T4.5).

Mirrors BOT050's ``RequestIDMiddleware`` contract: honour an inbound
``X-Request-ID`` header when present, otherwise mint a new id, echo it
on every response, and expose it on ``flask.g`` for route logging.
"""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flask import Flask

HEADER_NAME = "X-Request-ID"


def _normalize_inbound(raw: str | None) -> str | None:
    if not raw:
        return None
    trimmed = raw.strip()
    if not trimmed or len(trimmed) > 128:
        return None
    return trimmed


def mint_request_id() -> str:
    """32-char hex id (matches BOT050 ``new_id()`` style for log grep)."""
    return secrets.token_hex(16)


def register_request_id_hooks(app: Flask) -> None:
    """Attach before/after_request hooks. Safe to call once per app."""

    @app.before_request
    def _assign_request_id() -> None:
        from flask import g, request

        inbound = _normalize_inbound(request.headers.get(HEADER_NAME))
        g.request_id = inbound or mint_request_id()

    @app.after_request
    def _echo_request_id(response):  # noqa: ANN001 — Flask response type varies
        from flask import g

        rid = getattr(g, "request_id", None)
        if rid:
            response.headers[HEADER_NAME] = rid
        return response
