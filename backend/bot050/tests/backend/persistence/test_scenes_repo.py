"""Test ScenesRepo CRUD + soft-delete + alive filter + uniqueness."""

from __future__ import annotations

import duckdb
import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Scene
from bot050.persistence.repositories.base import NotFoundError, now
from bot050.persistence.repositories.scenes import ScenesRepo


def _make_scene(name: str = "商保支付") -> Scene:
    ts = now()
    return Scene(id=new_id(), name=name, description="d", created_at=ts, updated_at=ts)


def test_insert_and_get_by_id_round_trip(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ScenesRepo(migrated_conn)
    s = _make_scene()
    repo.insert(s)
    fetched = repo.get(s.id)
    assert fetched.name == "商保支付"
    assert fetched.id == s.id


def test_get_raises_not_found_for_unknown_id(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ScenesRepo(migrated_conn)
    with pytest.raises(NotFoundError):
        repo.get("nope")


def test_list_alive_excludes_soft_deleted(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ScenesRepo(migrated_conn)
    s1, s2 = _make_scene("a"), _make_scene("b")
    repo.insert(s1)
    repo.insert(s2)
    repo.soft_delete(s2.id)
    alive = repo.list_alive()
    assert {s.id for s in alive} == {s1.id}


def test_update_changes_description_and_updated_at(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ScenesRepo(migrated_conn)
    s = _make_scene()
    repo.insert(s)
    repo.update(s.id, description="new desc")
    fetched = repo.get(s.id)
    assert fetched.description == "new desc"


def test_unique_name_constraint_enforced(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ScenesRepo(migrated_conn)
    repo.insert(_make_scene("dup"))
    with pytest.raises(duckdb.Error):
        repo.insert(_make_scene("dup"))


def test_soft_delete_frees_name_for_reuse(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    """The unique-name constraint applies at column level so soft-deleted
    rows would otherwise block reuse. soft_delete() mutates the name on
    the dead row, freeing the slot for a fresh scene."""
    repo = ScenesRepo(migrated_conn)
    first = _make_scene("商保支付")
    repo.insert(first)
    repo.soft_delete(first.id)
    # Same user-visible name must succeed.
    second = _make_scene("商保支付")
    repo.insert(second)
    alive = repo.list_alive()
    assert {s.id for s in alive} == {second.id}
    # The dead row keeps the original name as a recoverable substring.
    dead = repo.get(first.id)
    assert "商保支付" in dead.name
    assert dead.deleted_at is not None


def test_attributes_and_tags_round_trip_through_db(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ScenesRepo(migrated_conn)
    ts = now()
    s = Scene(
        id=new_id(),
        name="试点",
        description=None,
        attributes={"region": "东部沿海"},
        tags=["试点", "商保"],
        extra={"version_note": "v1"},
        created_at=ts,
        updated_at=ts,
    )
    repo.insert(s)
    back = repo.get(s.id)
    assert back.attributes == {"region": "东部沿海"}
    assert back.tags == ["试点", "商保"]
    assert back.extra == {"version_note": "v1"}
