from . import queries, schema
from .connection import WarehouseUnavailable, get_db

# Note: the read-only context manager lives at ``bot003.db.connection.connection``
# (a function), not at module level — because the submodule itself is named
# ``connection`` and tests rely on ``from bot003.db import connection`` resolving
# to the submodule (for importlib.reload during fixture setup). Callers that
# want the ctx mgr should ``from bot003.db.connection import connection as
# db_ctx`` (or similar alias).

__all__ = ["WarehouseUnavailable", "get_db", "schema", "queries"]
