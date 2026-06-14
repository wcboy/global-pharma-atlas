"""Health check — surfaces app version and current DuckDB schema version."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends

from bot050.api.dependencies import get_conn
from bot050.persistence.migrations import applied_versions

if TYPE_CHECKING:
    import duckdb

router = APIRouter(tags=["health"])

_VERSION = "0.0.1"

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


@router.get("/api/health")
def health(conn: ConnDep) -> dict[str, object]:
    versions = applied_versions(conn)
    return {
        "status": "ok",
        "service": "bot050",
        "version": _VERSION,
        "schema_version": max(versions) if versions else 0,
    }
