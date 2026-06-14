"""Integration test: soft-deleting an entity cascades to its relations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity, Relation
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.types import ActorType, CreatedVia, EdgeType

if TYPE_CHECKING:
    import duckdb


def _entity(label: str, actor_type: ActorType = ActorType.PAYER) -> Entity:
    ts = now()
    return Entity(
        id=new_id(),
        label=label,
        actor_type=actor_type,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _relation(src: str, dst: str, scene_ids: list[str]) -> Relation:
    ts = now()
    return Relation(
        id=new_id(),
        src_id=src,
        dst_id=dst,
        scene_ids=scene_ids,
        label="x",
        interaction_type=EdgeType.MONEY_FLOW,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def test_soft_deleting_entity_cascades_to_relations_in_listings(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    er = EntitiesRepo(migrated_conn)
    rr = RelationsRepo(migrated_conn)
    a = _entity("a")
    b = _entity("b")
    c = _entity("c")
    er.insert(a)
    er.insert(b)
    er.insert(c)
    r_ab = _relation(a.id, b.id, ["s1"])
    r_bc = _relation(b.id, c.id, ["s1"])
    rr.insert(r_ab)
    rr.insert(r_bc)

    er.soft_delete_with_cascade(b.id, relations_repo=rr)

    s1_relations = rr.list_by_scene("s1")
    assert s1_relations == [], "all relations touching b must be soft-deleted"
    # entity b itself is soft-deleted
    assert b.id not in {e.id for e in er.list_alive()}
    # entities a and c are still alive
    assert {e.id for e in er.list_alive()} == {a.id, c.id}


def test_cascade_does_not_delete_unrelated_relations(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    er = EntitiesRepo(migrated_conn)
    rr = RelationsRepo(migrated_conn)
    a = _entity("a")
    b = _entity("b")
    c = _entity("c")
    d = _entity("d")
    for e in (a, b, c, d):
        er.insert(e)
    r_ab = _relation(a.id, b.id, ["s1"])
    r_cd = _relation(c.id, d.id, ["s1"])  # unrelated to b
    rr.insert(r_ab)
    rr.insert(r_cd)

    er.soft_delete_with_cascade(b.id, relations_repo=rr)

    survivors = {r.id for r in rr.list_by_scene("s1")}
    assert survivors == {r_cd.id}
