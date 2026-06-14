"""RevisionsRepo: insert + list_by_row + list_by_scene (Phase C Slice F)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Revision
from bot050.persistence.repositories.revisions import RevisionsRepo

if TYPE_CHECKING:
    import duckdb


def _rev(
    *,
    table_name: str = "entities",
    row_id: str = "ent_a",
    op: str = "update",
    before_json: dict | None = None,
    after_json: dict | None = None,
    actor: str = "user",
    scene_id: str | None = "sc_1",
    recorded_at: datetime | None = None,
) -> Revision:
    return Revision(
        id=new_id(),
        table_name=table_name,
        row_id=row_id,
        op=op,
        before_json=before_json,
        after_json=after_json,
        actor=actor,
        scene_id=scene_id,
        recorded_at=recorded_at or datetime.now(tz=UTC),
    )


def test_insert_round_trip_preserves_before_after_json(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = RevisionsRepo(migrated_conn)
    r = _rev(
        op="update",
        before_json={"label": "甲方"},
        after_json={"label": "甲方 V2", "actor_type": "payer"},
    )
    repo.insert(r)
    back = repo.list_by_row("entities", r.row_id)
    assert len(back) == 1
    assert back[0].before_json == {"label": "甲方"}
    assert back[0].after_json == {"label": "甲方 V2", "actor_type": "payer"}
    assert back[0].actor == "user"


def test_insert_handles_null_before_json_for_inserts(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Insert ops record only after_json — before_json must round-trip
    as None, not '{}' or 'null'."""
    repo = RevisionsRepo(migrated_conn)
    r = _rev(op="insert", before_json=None, after_json={"label": "新实体"})
    repo.insert(r)
    back = repo.list_by_row("entities", r.row_id)
    assert back[0].before_json is None
    assert back[0].after_json == {"label": "新实体"}


def test_insert_handles_null_after_json_for_soft_deletes(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Soft-delete ops record only before_json."""
    repo = RevisionsRepo(migrated_conn)
    r = _rev(op="soft_delete", before_json={"label": "X"}, after_json=None)
    repo.insert(r)
    back = repo.list_by_row("entities", r.row_id)
    assert back[0].before_json == {"label": "X"}
    assert back[0].after_json is None


def test_list_by_row_orders_newest_first(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = RevisionsRepo(migrated_conn)
    base = datetime.now(tz=UTC)
    r1 = _rev(row_id="ent_a", op="insert", recorded_at=base)
    r2 = _rev(row_id="ent_a", op="update", recorded_at=base + timedelta(seconds=10))
    r3 = _rev(row_id="ent_a", op="soft_delete", recorded_at=base + timedelta(seconds=20))
    # Insert out of chronological order to confirm ORDER BY at DESC.
    repo.insert(r2)
    repo.insert(r1)
    repo.insert(r3)
    out = repo.list_by_row("entities", "ent_a")
    assert [r.op for r in out] == ["soft_delete", "update", "insert"]


def test_list_by_row_filters_to_exact_row(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = RevisionsRepo(migrated_conn)
    repo.insert(_rev(row_id="ent_a", op="update"))
    repo.insert(_rev(row_id="ent_b", op="update"))
    repo.insert(_rev(table_name="relations", row_id="ent_a", op="update"))
    a_revisions = repo.list_by_row("entities", "ent_a")
    assert len(a_revisions) == 1
    assert a_revisions[0].row_id == "ent_a"
    assert a_revisions[0].table_name == "entities"


def test_list_by_scene_orders_and_limits(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = RevisionsRepo(migrated_conn)
    base = datetime.now(tz=UTC)
    for i in range(5):
        repo.insert(
            _rev(
                row_id=f"ent_{i}",
                op="update",
                scene_id="sc_1",
                recorded_at=base + timedelta(seconds=i),
            )
        )
    repo.insert(_rev(row_id="ent_other", scene_id="sc_2"))

    recent = repo.list_by_scene("sc_1", limit=3)
    assert len(recent) == 3
    # Newest first → ent_4, ent_3, ent_2.
    assert [r.row_id for r in recent] == ["ent_4", "ent_3", "ent_2"]


def test_list_by_scene_excludes_other_scenes(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = RevisionsRepo(migrated_conn)
    repo.insert(_rev(scene_id="sc_1"))
    repo.insert(_rev(scene_id="sc_2"))
    out = repo.list_by_scene("sc_1")
    assert len(out) == 1
    assert out[0].scene_id == "sc_1"


def test_actor_freeform_accepts_agent_session_format(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Documented actor convention: 'agent:<session_id>'. Repo doesn't
    enforce — but a round-trip must preserve the literal string."""
    repo = RevisionsRepo(migrated_conn)
    r = _rev(actor="agent:01HXY7Z3QK")
    repo.insert(r)
    back = repo.list_by_row("entities", r.row_id)
    assert back[0].actor == "agent:01HXY7Z3QK"
