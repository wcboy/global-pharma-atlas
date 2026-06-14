"""Test GroupsRepo: CRUD, scene-scoped listing, member updates."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Group
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.types import CreatedVia, GroupSemanticType

if TYPE_CHECKING:
    import duckdb


def _make_group(label: str, scene_ids: list[str], members: list[str]) -> Group:
    ts = now()
    return Group(
        id=new_id(),
        label=label,
        member_node_ids=members,
        scene_ids=scene_ids,
        semantic_type=GroupSemanticType.PROCESS,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def test_insert_and_get(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GroupsRepo(migrated_conn)
    g = _make_group("支付链路", ["s1"], ["e1", "e2", "e3"])
    repo.insert(g)
    back = repo.get(g.id)
    assert back.label == "支付链路"
    assert back.member_node_ids == ["e1", "e2", "e3"]


def test_list_by_scene(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GroupsRepo(migrated_conn)
    repo.insert(_make_group("a", ["s1"], []))
    repo.insert(_make_group("b", ["s2"], []))
    s1_groups = repo.list_by_scene("s1")
    assert len(s1_groups) == 1
    assert s1_groups[0].label == "a"


def test_update_member_node_ids(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GroupsRepo(migrated_conn)
    g = _make_group("g", ["s1"], ["e1"])
    repo.insert(g)
    repo.update(g.id, member_node_ids=["e1", "e2"])
    back = repo.get(g.id)
    assert sorted(back.member_node_ids) == ["e1", "e2"]


def test_soft_delete_excluded_from_list_by_scene(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = GroupsRepo(migrated_conn)
    g = _make_group("g", ["s1"], [])
    repo.insert(g)
    repo.soft_delete(g.id)
    assert repo.list_by_scene("s1") == []


def test_semantic_type_round_trip(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = GroupsRepo(migrated_conn)
    ts = now()
    g = Group(
        id=new_id(),
        label="东部沿海",
        semantic_type=GroupSemanticType.GEOGRAPHIC,
        member_node_ids=[],
        scene_ids=["s1"],
        created_via=CreatedVia.LLM_SCENE_INIT,
        created_at=ts,
        updated_at=ts,
    )
    repo.insert(g)
    assert repo.get(g.id).semantic_type == "geographic"


def test_update_widened_fields_round_trip(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = GroupsRepo(migrated_conn)
    g = _make_group("g", ["s1"], ["e1"])
    repo.insert(g)
    repo.update(
        g.id,
        semantic_type=GroupSemanticType.GEOGRAPHIC,
        attributes={"region": "east"},
        tags=["coastal", "tier1"],
    )
    back = repo.get(g.id)
    assert back.semantic_type is GroupSemanticType.GEOGRAPHIC
    assert back.attributes == {"region": "east"}
    assert sorted(back.tags) == ["coastal", "tier1"]
