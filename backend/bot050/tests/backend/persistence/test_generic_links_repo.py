"""Test GenericLinksRepo: minimal CRUD for D/E phase reservation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import GenericLink
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.generic_links import GenericLinksRepo

if TYPE_CHECKING:
    import duckdb


def _link(
    kind: str = "problem_on", src_type: str = "problem", dst_type: str = "entity"
) -> GenericLink:
    return GenericLink(
        id=new_id(),
        src_type=src_type,
        src_id="x1",
        dst_type=dst_type,
        dst_id="y1",
        link_kind=kind,
        created_at=now(),
    )


def test_insert_and_list_by_kind(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GenericLinksRepo(migrated_conn)
    repo.insert(_link(kind="problem_on"))
    repo.insert(_link(kind="solves"))
    problems = repo.list_by_kind("problem_on")
    assert len(problems) == 1
    assert problems[0].link_kind == "problem_on"


def test_list_by_endpoint(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GenericLinksRepo(migrated_conn)
    repo.insert(_link())
    found = repo.list_by_endpoint(src_type="problem", src_id="x1")
    assert len(found) == 1


def test_soft_delete_excludes_from_list(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GenericLinksRepo(migrated_conn)
    link = _link()
    repo.insert(link)
    repo.soft_delete(link.id)
    assert repo.list_by_kind("problem_on") == []
