"""Test EntitiesRepo: CRUD, alias lookup, alive filter, actor_type filter."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Citation, Entity
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.types import ActorType, CreatedVia

if TYPE_CHECKING:
    import duckdb


def _make_entity(label: str, actor_type: ActorType | str = ActorType.PAYER, **kwargs) -> Entity:
    ts = now()
    return Entity(
        id=new_id(),
        label=label,
        actor_type=actor_type,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        **kwargs,
    )


def test_insert_and_get(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    # actor_type FK requires migration 0011 having seeded "payer".
    repo = EntitiesRepo(migrated_conn)
    e = _make_entity("商保公司")
    repo.insert(e)
    fetched = repo.get(e.id)
    assert fetched.label == "商保公司"
    assert fetched.actor_type == "payer"


def test_aliases_round_trip_through_db(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _make_entity("商保公司", aliases=["商业保险", "商保"])
    repo.insert(e)
    fetched = repo.get(e.id)
    assert sorted(fetched.aliases) == ["商业保险", "商保"]


def test_find_by_label_case_insensitive(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    repo.insert(_make_entity("NHSA", actor_type=ActorType.GOVERNMENT))
    found = repo.find_by_label_or_alias("nhsa")
    assert len(found) == 1
    assert found[0].label == "NHSA"


def test_find_by_alias_case_insensitive(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _make_entity("国家医保局", actor_type=ActorType.GOVERNMENT, aliases=["医保局", "NHSA"])
    repo.insert(e)
    found = repo.find_by_label_or_alias("医保局")
    assert len(found) == 1
    assert found[0].id == e.id


def test_list_alive_excludes_soft_deleted(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    e1 = _make_entity("a")
    e2 = _make_entity("b")
    repo.insert(e1)
    repo.insert(e2)
    repo.soft_delete(e2.id)
    alive_ids = {e.id for e in repo.list_alive()}
    assert alive_ids == {e1.id}


def test_list_by_actor_type(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    repo.insert(_make_entity("a", actor_type=ActorType.PAYER))
    repo.insert(_make_entity("b", actor_type=ActorType.PROVIDER))
    payers = repo.list_alive(actor_type=ActorType.PAYER)
    assert len(payers) == 1
    assert payers[0].label == "a"


def test_update_label_and_aliases(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _make_entity("商保")
    repo.insert(e)
    repo.update(e.id, label="商业保险公司", aliases=["商保", "商业保险"])
    back = repo.get(e.id)
    assert back.label == "商业保险公司"
    assert sorted(back.aliases) == ["商业保险", "商保"]


def test_insert_entity_with_custom_actor_type_via_string(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """The DDL FK accepts any actor_types row; loosening Entity.actor_type
    to str unlocks custom types in the storage layer."""
    from bot050.persistence.repositories.actor_types import ActorTypesRepo

    ActorTypesRepo(migrated_conn).insert_custom(
        type_key="custom:tpa",
        display_name="TPA",
    )
    repo = EntitiesRepo(migrated_conn)
    e = _make_entity("某TPA公司", actor_type="custom:tpa")
    repo.insert(e)
    back = repo.get(e.id)
    assert back.actor_type == "custom:tpa"


def test_citations_round_trip_through_db(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Cite-1: an entity persists its citations list verbatim, including
    optional offset_start/offset_end + note fields, so the future
    ``📑 引用原文`` button has the source text to render."""
    repo = EntitiesRepo(migrated_conn)
    cites = [
        Citation(
            doc_id="doc_a",
            snippet="政策原文片段甲",
            offset_start=12,
            offset_end=24,
            note="第三段开头",
        ),
        Citation(doc_id="doc_b", snippet="补充材料片段乙"),
    ]
    e = _make_entity("引用测试", citations=cites)
    repo.insert(e)
    back = repo.get(e.id)
    assert [c.model_dump() for c in back.citations] == [c.model_dump() for c in cites]
