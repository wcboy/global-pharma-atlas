"""Test RelationsRepo: scene_ids list_contains, triple-equality match, soft-delete."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity, Relation
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.types import ActorType, CreatedVia, Direction, EdgeType

if TYPE_CHECKING:
    import duckdb


@pytest.fixture
def two_entities(migrated_conn: duckdb.DuckDBPyConnection) -> tuple[str, str]:
    er = EntitiesRepo(migrated_conn)
    ts = now()
    a = Entity(
        id=new_id(),
        label="投保用户",
        actor_type=ActorType.PATIENT,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )
    b = Entity(
        id=new_id(),
        label="商保公司",
        actor_type=ActorType.PAYER,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )
    er.insert(a)
    er.insert(b)
    return a.id, b.id


def _make_relation(src: str, dst: str, scene_ids: list[str], **kwargs) -> Relation:
    ts = now()
    return Relation(
        id=new_id(),
        src_id=src,
        dst_id=dst,
        scene_ids=scene_ids,
        label=kwargs.get("label", "缴纳保费"),
        interaction_type=kwargs.get("interaction_type", EdgeType.MONEY_FLOW),
        direction=kwargs.get("direction", Direction.DIRECTED),
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def test_insert_and_get(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r = _make_relation(a, b, ["scene1"])
    repo.insert(r)
    back = repo.get(r.id)
    assert back.src_id == a and back.dst_id == b
    assert back.scene_ids == ["scene1"]


def test_list_by_scene_uses_list_contains(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r1 = _make_relation(a, b, ["s1"])
    r2 = _make_relation(a, b, ["s2"], label="服务", interaction_type=EdgeType.SERVICE_FLOW)
    r12 = _make_relation(a, b, ["s1", "s2"], label="政策", interaction_type=EdgeType.POLICY_FLOW)
    repo.insert(r1)
    repo.insert(r2)
    repo.insert(r12)
    s1_relations = repo.list_by_scene("s1")
    assert {r.id for r in s1_relations} == {r1.id, r12.id}


def test_find_triple_match(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r = _make_relation(a, b, ["s1"], interaction_type=EdgeType.MONEY_FLOW)
    repo.insert(r)
    found = repo.find_triple_match(a, b, EdgeType.MONEY_FLOW)
    assert found is not None and found.id == r.id


def test_find_triple_match_returns_none_when_interaction_type_differs(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    repo.insert(_make_relation(a, b, ["s1"], interaction_type=EdgeType.MONEY_FLOW))
    found = repo.find_triple_match(a, b, EdgeType.SERVICE_FLOW)
    assert found is None


def test_find_triple_match_excludes_soft_deleted(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r = _make_relation(a, b, ["s1"], interaction_type=EdgeType.MONEY_FLOW)
    repo.insert(r)
    repo.soft_delete(r.id)
    assert repo.find_triple_match(a, b, EdgeType.MONEY_FLOW) is None


def test_add_scene_id_appends_when_missing(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r = _make_relation(a, b, ["s1"])
    repo.insert(r)
    repo.add_scene(r.id, "s2")
    back = repo.get(r.id)
    assert sorted(back.scene_ids) == ["s1", "s2"]


def test_add_scene_id_idempotent(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r = _make_relation(a, b, ["s1"])
    repo.insert(r)
    repo.add_scene(r.id, "s1")  # already present
    back = repo.get(r.id)
    assert back.scene_ids == ["s1"]


def test_list_by_endpoint_returns_relations_touching_entity(
    migrated_conn: duckdb.DuckDBPyConnection, two_entities: tuple[str, str]
) -> None:
    a, b = two_entities
    repo = RelationsRepo(migrated_conn)
    r1 = _make_relation(a, b, ["s1"])
    r2 = _make_relation(b, a, ["s1"], label="退款", interaction_type=EdgeType.MONEY_FLOW)
    repo.insert(r1)
    repo.insert(r2)
    touching_a = repo.list_by_endpoint(a)
    assert {r.id for r in touching_a} == {r1.id, r2.id}
