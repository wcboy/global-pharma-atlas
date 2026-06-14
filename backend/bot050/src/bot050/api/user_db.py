"""LRU-cached DuckDB connections for per-user graph databases."""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING

from bot050.config import get_settings
from bot050.persistence.db import connect, ensure_parent_dir
from bot050.persistence.migrations import migrate

if TYPE_CHECKING:
    import duckdb
    from fastapi import FastAPI

_MAX_OPEN = 32


def _cache(app: FastAPI) -> OrderedDict[str, duckdb.DuckDBPyConnection]:
    if not hasattr(app.state, "user_db_conns"):
        # Plain OrderedDict — avoid subscripting with duckdb.* at runtime
        # before duckdb is imported (NameError under some call paths).
        app.state.user_db_conns = OrderedDict()
    if not hasattr(app.state, "user_db_lock"):
        app.state.user_db_lock = threading.Lock()
    return app.state.user_db_conns


def acquire_user_connection(app: FastAPI, user_id: str) -> duckdb.DuckDBPyConnection:
    settings = get_settings()
    root = Path(settings.user_data_dir)
    ensure_parent_dir(root / f"{user_id}.duckdb")
    path = root / f"{user_id}.duckdb"
    migrate(path)
    cache = _cache(app)
    lock: threading.Lock = app.state.user_db_lock
    with lock:
        if user_id in cache:
            cache.move_to_end(user_id)
            return cache[user_id]
        conn = connect(str(path))
        cache[user_id] = conn
        while len(cache) > _MAX_OPEN:
            _uid, old = cache.popitem(last=False)
            old.close()
        return conn


def close_all_user_connections(app: FastAPI) -> None:
    if not hasattr(app.state, "user_db_conns"):
        return
    lock: threading.Lock = getattr(app.state, "user_db_lock", threading.Lock())
    with lock:
        for c in app.state.user_db_conns.values():
            c.close()
        app.state.user_db_conns.clear()
