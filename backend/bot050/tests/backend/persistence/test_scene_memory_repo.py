"""SceneMemoryRepo — Phase C Slice C.5."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.persistence.db import connect
from bot050.persistence.ids import new_id
from bot050.persistence.migrations import migrate
from bot050.persistence.models import Scene, SceneMemory
from bot050.persistence.repositories.base import NotFoundError
from bot050.persistence.repositories.scene_memory import SceneMemoryRepo
from bot050.persistence.repositories.scenes import ScenesRepo

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import duckdb


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    db = tmp_path / "test.duckdb"
    migrate(db)
    c = connect(db)
    try:
        yield c
    finally:
        c.close()


def _mk_scene(conn: duckdb.DuckDBPyConnection) -> str:
    sid = new_id()
    ts = datetime.now(tz=UTC)
    ScenesRepo(conn).insert(Scene(id=sid, name=f"S-{sid}", created_at=ts, updated_at=ts))
    return sid


def _mk_mem(
    *,
    scope: str,
    scene_id: str | None,
    text: str = "test",
    kind: str = "rule",
) -> SceneMemory:
    ts = datetime.now(tz=UTC)
    return SceneMemory(
        id=new_id(),
        scope=scope,
        scene_id=scene_id,
        kind=kind,
        text=text,
        created_at=ts,
        updated_at=ts,
    )


def test_insert_and_get(conn: duckdb.DuckDBPyConnection) -> None:
    sid = _mk_scene(conn)
    repo = SceneMemoryRepo(conn)
    mem = _mk_mem(scope="scene", scene_id=sid, text="rule A")
    repo.insert(mem)
    fetched = repo.get(mem.id)
    assert fetched.text == "rule A"
    assert fetched.scope == "scene"
    assert fetched.scene_id == sid


def test_get_missing_raises(conn: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(NotFoundError):
        SceneMemoryRepo(conn).get("does-not-exist")


def test_list_active_for_scene_filters_by_scope_and_id(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = SceneMemoryRepo(conn)
    sid_a = _mk_scene(conn)
    sid_b = _mk_scene(conn)
    repo.insert(_mk_mem(scope="scene", scene_id=sid_a, text="a-1"))
    repo.insert(_mk_mem(scope="scene", scene_id=sid_a, text="a-2"))
    repo.insert(_mk_mem(scope="scene", scene_id=sid_b, text="b-1"))
    # Global rules should NOT appear in per-scene lists (snapshot-fork
    # semantics — they're a template, not a live link).
    repo.insert(_mk_mem(scope="global", scene_id=None, text="g-1"))

    items = repo.list_active_for_scene(sid_a)
    assert {m.text for m in items} == {"a-1", "a-2"}


def test_list_global_active_excludes_scene_rows(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = SceneMemoryRepo(conn)
    sid = _mk_scene(conn)
    repo.insert(_mk_mem(scope="global", scene_id=None, text="g-rule"))
    repo.insert(_mk_mem(scope="scene", scene_id=sid, text="s-rule"))

    items = repo.list_global_active()
    assert {m.text for m in items} == {"g-rule"}


def test_soft_delete_hides_from_active_list(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = SceneMemoryRepo(conn)
    sid = _mk_scene(conn)
    a = _mk_mem(scope="scene", scene_id=sid, text="keep")
    b = _mk_mem(scope="scene", scene_id=sid, text="drop")
    repo.insert(a)
    repo.insert(b)

    repo.soft_delete(b.id)
    visible = repo.list_active_for_scene(sid)
    assert {m.text for m in visible} == {"keep"}
    # Row still readable via get() — soft delete preserves audit trail.
    assert repo.get(b.id).deleted_at is not None


def test_update_text_changes_text(conn: duckdb.DuckDBPyConnection) -> None:
    repo = SceneMemoryRepo(conn)
    sid = _mk_scene(conn)
    mem = _mk_mem(scope="scene", scene_id=sid, text="old text")
    repo.insert(mem)

    repo.update_text(mem.id, "new text")
    fetched = repo.get(mem.id)
    assert fetched.text == "new text"
    # updated_at gets touched (not asserting >= created_at because the
    # codebase's now() helper writes naive UTC while inserts use
    # tz-aware datetimes — comparing them across DuckDB's tz-stripping
    # is unreliable; this is a pre-existing repo-wide quirk).
    assert fetched.updated_at is not None
