"""FastAPI dependency callables.

`get_conn` yields a per-request DuckDB cursor derived from the shared
connection on `app.state.db`. DuckDB Python's `Connection` itself is
not thread-safe, but `Connection.cursor()` returns an isolated handle
that shares schema/data with the parent — this is the documented way
to handle concurrent requests. FastAPI sync routes run on a threadpool,
so without per-request cursors `cursor.description` can come back as
None mid-flight (race seen in production).

`get_request_id` reads the id stashed by `RequestIDMiddleware`. If the
middleware is missing (e.g., in a unit-test app), it returns the
literal string ``"unknown"`` so error envelopes still build.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from starlette.requests import (
    Request,  # noqa: TC002 - FastAPI resolves this at runtime via get_type_hints; moving into TYPE_CHECKING breaks dependency injection
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    import duckdb

_log = logging.getLogger(__name__)


def _db_lock(request: Request) -> threading.Lock:
    if not hasattr(request.app.state, "db_lock"):
        request.app.state.db_lock = threading.Lock()
    return request.app.state.db_lock


def _close_quietly(conn: duckdb.DuckDBPyConnection | None) -> None:
    if conn is None:
        return
    try:
        conn.close()
    except Exception:
        pass


def _ping(conn: duckdb.DuckDBPyConnection) -> None:
    cur = conn.cursor()
    try:
        cur.execute("SELECT 1")
    finally:
        cur.close()


def _recover_shared_connection(request: Request) -> duckdb.DuckDBPyConnection:
    from bot050.config import get_settings
    from bot050.persistence.db import connect

    settings = get_settings()
    lock = _db_lock(request)
    with lock:
        current = getattr(request.app.state, "db", None)
        try:
            if current is not None:
                _ping(current)
                return current
        except Exception:
            _log.warning("shared DuckDB connection is unhealthy; reopening", exc_info=True)
            _close_quietly(current)
        request.app.state.db = connect(settings.db_path)
        return request.app.state.db


def get_conn(request: Request) -> Iterator[duckdb.DuckDBPyConnection]:
    from bot050.api.user_db import acquire_user_connection
    from bot050.config import get_settings

    settings = get_settings()
    uid = getattr(request.state, "user_id", None)
    if uid and settings.jwt_secret:
        conn = acquire_user_connection(request.app, uid)
        cur = conn.cursor()
        try:
            yield cur
        finally:
            cur.close()
        return

    conn = _recover_shared_connection(request)
    cur = conn.cursor()
    try:
        yield cur
    finally:
        cur.close()


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")
