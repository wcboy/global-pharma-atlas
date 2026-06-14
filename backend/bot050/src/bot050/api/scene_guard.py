"""Shared guard: list/mutate endpoints that take a ``scene_id`` must reject
missing or soft-deleted scenes with ``SCENE_NOT_FOUND`` instead of returning
empty payloads (which made clients treat deleted scenes as “alive but empty”).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.api.errors import NotFoundError
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.scenes import ScenesRepo

if TYPE_CHECKING:
    import duckdb


def assert_scene_alive(conn: duckdb.DuckDBPyConnection, scene_id: str) -> None:
    repo = ScenesRepo(conn)
    try:
        scene = repo.get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
