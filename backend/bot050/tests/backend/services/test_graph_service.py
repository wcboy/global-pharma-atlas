"""Tests for GraphService.get_scene_view (read-side aggregation)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from bot050.api.errors import NotFoundError
from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity, Group, Relation, Scene
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import (
    ActorType,
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
)
from bot050.services.graph_service import GraphService

if TYPE_CHECKING:
    import duckdb


def _now() -> datetime:
    return datetime.now(tz=UTC)


@pytest.fixture
def seeded(conn: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Seed: 1 scene + 3 entities + 2 relations (1 in scene, 1 not) + 1 group."""
    scenes = ScenesRepo(conn)
    entities = EntitiesRepo(conn)
    relations = RelationsRepo(conn)
    groups = GroupsRepo(conn)

    scene_id = new_id()
    scenes.insert(
        Scene(id=scene_id, name="商保支付", description=None, created_at=_now(), updated_at=_now())
    )
    a, b, c = new_id(), new_id(), new_id()
    for eid, label in [(a, "患者"), (b, "商保"), (c, "医院")]:
        entities.insert(
            Entity(
                id=eid,
                label=label,
                actor_type=ActorType.PATIENT if label == "患者" else ActorType.OTHER,
                created_via=CreatedVia.MANUAL,
                created_at=_now(),
                updated_at=_now(),
            )
        )

    in_scene = new_id()
    out_of_scene = new_id()
    relations.insert(
        Relation(
            id=in_scene,
            src_id=a,
            dst_id=b,
            scene_ids=[scene_id],
            label="缴费",
            interaction_type=EdgeType.MONEY_FLOW,
            direction=Direction.DIRECTED,
            created_via=CreatedVia.MANUAL,
            created_at=_now(),
            updated_at=_now(),
        )
    )
    relations.insert(
        Relation(
            id=out_of_scene,
            src_id=b,
            dst_id=c,
            scene_ids=[],  # not in any scene
            label="不在场景",
            interaction_type=EdgeType.SERVICE_FLOW,
            direction=Direction.DIRECTED,
            created_via=CreatedVia.MANUAL,
            created_at=_now(),
            updated_at=_now(),
        )
    )

    group_id = new_id()
    groups.insert(
        Group(
            id=group_id,
            label="支付侧",
            member_node_ids=[a, b],
            scene_ids=[scene_id],
            semantic_type=GroupSemanticType.PROCESS,
            created_via=CreatedVia.MANUAL,
            created_at=_now(),
            updated_at=_now(),
        )
    )

    return {
        "scene_id": scene_id,
        "entity_a": a,
        "entity_b": b,
        "entity_c": c,
        "rel_in": in_scene,
        "rel_out": out_of_scene,
        "group_id": group_id,
    }


def test_get_scene_view_returns_scene_with_visible_entities_only(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    view = svc.get_scene_view(seeded["scene_id"])
    visible_ids = {e.id for e in view.entities}
    assert visible_ids == {seeded["entity_a"], seeded["entity_b"]}
    assert seeded["entity_c"] not in visible_ids


def test_get_scene_view_returns_only_in_scene_relations(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    view = svc.get_scene_view(seeded["scene_id"])
    rids = {r.id for r in view.relations}
    assert rids == {seeded["rel_in"]}


def test_get_scene_view_returns_groups_for_scene(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    view = svc.get_scene_view(seeded["scene_id"])
    assert {g.id for g in view.groups} == {seeded["group_id"]}


def test_get_scene_view_raises_when_scene_missing(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    svc = GraphService(conn)
    with pytest.raises(NotFoundError) as exc:
        svc.get_scene_view("nope")
    assert exc.value.error_code == "SCENE_NOT_FOUND"


def test_delete_entity_cascades_to_relations(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    svc.delete_entity_cascading(seeded["entity_b"])

    deleted_entity = svc.entities.get(seeded["entity_b"])
    assert deleted_entity.deleted_at is not None

    rel_in = svc.relations.get(seeded["rel_in"])
    rel_out = svc.relations.get(seeded["rel_out"])
    assert rel_in.deleted_at is not None
    assert rel_out.deleted_at is not None


def test_delete_entity_raises_when_missing(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    svc = GraphService(conn)
    with pytest.raises(NotFoundError) as exc:
        svc.delete_entity_cascading("ghost")
    assert exc.value.error_code == "ENTITY_NOT_FOUND"


def test_delete_agent_messages_drops_secondary_index_before_row_deletes() -> None:
    """The live DB can hit a DuckDB fatal error when deleting old chat rows
    while idx_agent_messages_session is present. Scene deletion must drop that
    secondary index before touching agent_messages, then restore it.
    """

    class _Result:
        def __init__(self, rows: list[tuple[str]]) -> None:
            self._rows = rows

        def fetchall(self) -> list[tuple[str]]:
            return self._rows

    class _Conn:
        def __init__(self) -> None:
            self.index_dropped = False
            self.deleted = False
            self.recreated = False

        def execute(self, sql: str, params: list[Any] | None = None) -> _Result:  # noqa: ARG002
            normalized = " ".join(sql.split())
            if normalized == "DROP INDEX IF EXISTS idx_agent_messages_session":
                self.index_dropped = True
                return _Result([])
            if normalized == "SELECT id FROM agent_sessions WHERE scene_id = ?":
                return _Result([("sess-1",)])
            if normalized == "SELECT id FROM agent_messages WHERE session_id = ?":
                return _Result([("msg-1",)])
            if normalized == "DELETE FROM agent_messages WHERE id = ?":
                assert self.index_dropped, "message delete happened before dropping secondary index"
                assert not self.recreated, "message delete happened after recreating secondary index"
                self.deleted = True
                return _Result([])
            if normalized == (
                "CREATE INDEX IF NOT EXISTS idx_agent_messages_session "
                "ON agent_messages(session_id, ts)"
            ):
                assert self.deleted, "secondary index was recreated before message rows were purged"
                self.recreated = True
                return _Result([])
            raise AssertionError(f"unexpected SQL: {normalized}")

    conn = _Conn()

    GraphService(conn)._delete_agent_messages_for_scene("scene-1")  # type: ignore[arg-type]

    assert conn.index_dropped is True
    assert conn.deleted is True
    assert conn.recreated is True


def test_delete_rows_by_id_drops_table_secondary_indexes_before_deletes() -> None:
    """The DuckDB index-delete failure is table-general, not limited to
    agent_messages. Any per-row hard purge should temporarily remove that
    table's secondary indexes.
    """

    class _Result:
        def __init__(self, rows: list[tuple[str, str]] | list[tuple[int]]) -> None:
            self._rows = rows

        def fetchall(self) -> list[tuple[str, str]] | list[tuple[int]]:
            return self._rows

    class _Conn:
        def __init__(self) -> None:
            self.index_dropped = False
            self.deleted = False
            self.recreated = False

        def execute(self, sql: str, params: list[Any] | None = None) -> _Result:  # noqa: ARG002
            normalized = " ".join(sql.split())
            if "FROM duckdb_indexes()" in normalized:
                return _Result(
                    [
                        (
                            "idx_attachments_scene",
                            "CREATE INDEX idx_attachments_scene ON attachments(scene_id);",
                        )
                    ]
                )
            if normalized == 'DROP INDEX IF EXISTS "idx_attachments_scene"':
                self.index_dropped = True
                return _Result([])
            if normalized == "DELETE FROM attachments WHERE id = ?":
                assert self.index_dropped, "row delete happened before dropping table index"
                assert not self.recreated, "row delete happened after recreating table index"
                self.deleted = True
                return _Result([])
            if normalized == "CREATE INDEX idx_attachments_scene ON attachments(scene_id);":
                assert self.deleted, "table index was recreated before row delete"
                self.recreated = True
                return _Result([])
            raise AssertionError(f"unexpected SQL: {normalized}")

    conn = _Conn()

    GraphService(conn)._delete_rows_by_id("attachments", ["att-1"])  # type: ignore[arg-type]

    assert conn.index_dropped is True
    assert conn.deleted is True
    assert conn.recreated is True


from bot050.api.errors import BOT050Error  # noqa: E402  (deferred for clarity)


def test_batch_create_entities_returns_ids_in_order(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    svc = GraphService(conn)
    items = [
        {
            "label": "甲",
            "actor_type": ActorType.PAYER,
            "created_via": CreatedVia.MANUAL,
        },
        {
            "label": "乙",
            "actor_type": ActorType.PROVIDER,
            "created_via": CreatedVia.MANUAL,
        },
    ]
    ids = svc.batch_create_entities(items)
    assert len(ids) == 2
    assert svc.entities.get(ids[0]).label == "甲"
    assert svc.entities.get(ids[1]).label == "乙"


def test_batch_create_entities_atomic_on_failure(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    """If row 2 violates a constraint, row 1 must not be persisted."""
    svc = GraphService(conn)
    items = [
        {
            "label": "ok",
            "actor_type": ActorType.OTHER,
            "created_via": CreatedVia.MANUAL,
        },
        {
            "label": "broken",
            "actor_type": "not-a-real-type",  # FK violation against actor_types
            "created_via": CreatedVia.MANUAL,
        },
    ]
    with pytest.raises(BOT050Error):
        svc.batch_create_entities(items)
    rows = conn.execute("SELECT count(*) FROM entities WHERE label IN ('ok', 'broken')").fetchone()
    assert rows is not None
    assert rows[0] == 0


def test_batch_create_relations_succeeds_with_existing_endpoints(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    items = [
        {
            "src_id": seeded["entity_a"],
            "dst_id": seeded["entity_b"],
            "scene_ids": [seeded["scene_id"]],
            "label": "新增缴费",
            "interaction_type": EdgeType.MONEY_FLOW,
            "direction": Direction.DIRECTED,
            "created_via": CreatedVia.MANUAL,
        },
    ]
    ids = svc.batch_create_relations(items)
    assert len(ids) == 1
    assert svc.relations.get(ids[0]).label == "新增缴费"


def test_batch_create_relations_rejects_unknown_src(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    items = [
        {
            "src_id": "ghost-src",
            "dst_id": seeded["entity_b"],
            "scene_ids": [seeded["scene_id"]],
            "label": "x",
            "interaction_type": EdgeType.OTHER,
            "direction": Direction.DIRECTED,
            "created_via": CreatedVia.MANUAL,
        },
    ]
    with pytest.raises(NotFoundError) as exc:
        svc.batch_create_relations(items)
    assert exc.value.error_code == "ENTITY_NOT_FOUND"


def test_batch_create_relations_atomic_when_any_fails(
    conn: duckdb.DuckDBPyConnection, seeded: dict[str, str]
) -> None:
    svc = GraphService(conn)
    items = [
        {
            "src_id": seeded["entity_a"],
            "dst_id": seeded["entity_b"],
            "scene_ids": [seeded["scene_id"]],
            "label": "ok",
            "interaction_type": EdgeType.MONEY_FLOW,
            "direction": Direction.DIRECTED,
            "created_via": CreatedVia.MANUAL,
        },
        {
            "src_id": seeded["entity_b"],
            "dst_id": "ghost-dst",
            "scene_ids": [seeded["scene_id"]],
            "label": "broken",
            "interaction_type": EdgeType.SERVICE_FLOW,
            "direction": Direction.DIRECTED,
            "created_via": CreatedVia.MANUAL,
        },
    ]
    with pytest.raises(NotFoundError):
        svc.batch_create_relations(items)
    row = conn.execute("SELECT count(*) FROM relations WHERE label IN ('ok', 'broken')").fetchone()
    assert row is not None
    assert row[0] == 0
