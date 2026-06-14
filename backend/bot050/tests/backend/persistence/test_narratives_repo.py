"""Test NarrativesRepo: insert/list, content_hash dedup, parent + scene filters."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Narrative, Scene
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.narratives import (
    NarrativesRepo,
    compute_content_hash,
    normalize_text,
)
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import ParentType

if TYPE_CHECKING:
    import duckdb


@pytest.fixture(autouse=True)
def _seed_scenes(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    """Pre-insert scenes s1, s2 so FK on narratives.scene_id resolves."""
    repo = ScenesRepo(migrated_conn)
    ts = now()
    for sid in ("s1", "s2"):
        repo.insert(Scene(id=sid, name=sid, description=None, created_at=ts, updated_at=ts))


def _n(parent_id: str, text: str, scene_id: str | None = "s1") -> Narrative:
    return Narrative(
        id=new_id(),
        parent_type=ParentType.RELATION,
        parent_id=parent_id,
        scene_id=scene_id,
        text=text,
        content_hash=compute_content_hash(text),
        extracted_at=now(),
    )


def test_normalize_lowercases_strips_whitespace_and_punct() -> None:
    a = normalize_text("  Hello, World!\t")
    b = normalize_text("hello world")
    assert a == b


def test_compute_content_hash_is_stable_across_whitespace() -> None:
    h1 = compute_content_hash("商保公司 与 医院 直接结算。")
    h2 = compute_content_hash("商保公司与医院直接结算")
    assert h1 == h2


def test_insert_and_list_by_parent(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = NarrativesRepo(migrated_conn)
    repo.insert(_n("r1", "first narrative"))
    repo.insert(_n("r1", "second narrative"))
    items = repo.list_by_parent(ParentType.RELATION, "r1")
    assert {it.text for it in items} == {"first narrative", "second narrative"}


def test_upsert_dedupes_by_content_hash(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = NarrativesRepo(migrated_conn)
    repo.upsert(_n("r1", "Same content."))
    repo.upsert(_n("r1", "same  content."))  # punctuation/whitespace differ but normalize equal
    items = repo.list_by_parent(ParentType.RELATION, "r1")
    assert len(items) == 1


def test_list_by_parent_filters_scene(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = NarrativesRepo(migrated_conn)
    repo.insert(_n("r1", "scene1 only", scene_id="s1"))
    repo.insert(_n("r1", "scene2 only", scene_id="s2"))
    repo.insert(_n("r1", "all scenes", scene_id=None))
    s1 = repo.list_by_parent(ParentType.RELATION, "r1", scene_id="s1")
    assert {n.text for n in s1} == {"scene1 only", "all scenes"}
