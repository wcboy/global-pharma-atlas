"""Tests for NarrativeService.add_narrative — dedup by content_hash."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.api.errors import NotFoundError
from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity, Scene
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import ActorType, CreatedVia, ParentType
from bot050.services.narrative_service import NarrativeService

if TYPE_CHECKING:
    import duckdb


def _now() -> datetime:
    return datetime.now(tz=UTC)


@pytest.fixture
def parent_entity(conn: duckdb.DuckDBPyConnection) -> str:
    eid = new_id()
    EntitiesRepo(conn).insert(
        Entity(
            id=eid,
            label="A",
            actor_type=ActorType.OTHER,
            created_via=CreatedVia.MANUAL,
            created_at=_now(),
            updated_at=_now(),
        )
    )
    return eid


@pytest.fixture
def scene(conn: duckdb.DuckDBPyConnection) -> str:
    sid = new_id()
    ScenesRepo(conn).insert(Scene(id=sid, name="s", created_at=_now(), updated_at=_now()))
    return sid


def test_add_narrative_inserts_new(
    conn: duckdb.DuckDBPyConnection, parent_entity: str, scene: str
) -> None:
    svc = NarrativeService(conn)
    n = svc.add_narrative(
        parent_type=ParentType.ENTITY,
        parent_id=parent_entity,
        scene_id=scene,
        text="一段叙述",
    )
    assert n.id != ""
    assert n.parent_id == parent_entity
    assert n.content_hash is not None and len(n.content_hash) == 64


def test_add_narrative_dedups_by_content_hash(
    conn: duckdb.DuckDBPyConnection, parent_entity: str, scene: str
) -> None:
    svc = NarrativeService(conn)
    n1 = svc.add_narrative(
        parent_type=ParentType.ENTITY,
        parent_id=parent_entity,
        scene_id=scene,
        text="同一内容",
    )
    n2 = svc.add_narrative(
        parent_type=ParentType.ENTITY,
        parent_id=parent_entity,
        scene_id=scene,
        text="同一内容",
    )
    assert n1.id == n2.id
    rows = conn.execute(
        "SELECT count(*) FROM narratives WHERE parent_id = ?",
        [parent_entity],
    ).fetchone()
    assert rows is not None and rows[0] == 1


def test_add_narrative_treats_normalized_text_as_same(
    conn: duckdb.DuckDBPyConnection, parent_entity: str, scene: str
) -> None:
    """Trailing/leading whitespace and punctuation differences should
    collide via the M1 `normalize_text` helper."""
    svc = NarrativeService(conn)
    n1 = svc.add_narrative(
        parent_type=ParentType.ENTITY,
        parent_id=parent_entity,
        scene_id=scene,
        text="  内容。  ",
    )
    n2 = svc.add_narrative(
        parent_type=ParentType.ENTITY,
        parent_id=parent_entity,
        scene_id=scene,
        text="内容",
    )
    assert n1.id == n2.id


def test_add_narrative_rejects_unknown_parent(conn: duckdb.DuckDBPyConnection, scene: str) -> None:
    svc = NarrativeService(conn)
    with pytest.raises(NotFoundError) as exc:
        svc.add_narrative(
            parent_type=ParentType.ENTITY,
            parent_id="ghost",
            scene_id=scene,
            text="x",
        )
    assert exc.value.error_code == "PARENT_NOT_FOUND"
