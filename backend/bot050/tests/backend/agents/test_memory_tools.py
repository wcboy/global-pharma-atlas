"""remember_rule + forget_rule + system-prompt injection — Phase C Slice C.5."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.agents.system_prompt import build_system_prompt
from bot050.agents.tools.memory import (
    _forget_rule,
    _ForgetRuleInput,
    _remember_rule,
    _RememberRuleInput,
)
from bot050.agents.tools.registry import ToolContext
from bot050.persistence.ids import new_id
from bot050.persistence.models import Scene, SceneMemory
from bot050.persistence.repositories.scene_memory import SceneMemoryRepo
from bot050.persistence.repositories.scenes import ScenesRepo

if TYPE_CHECKING:
    import duckdb


def _ctx(conn: duckdb.DuckDBPyConnection, scene_id: str) -> ToolContext:
    return ToolContext(conn=conn, scene_id=scene_id, session_id=new_id())


def _mk_scene(conn: duckdb.DuckDBPyConnection) -> str:
    sid = new_id()
    ts = datetime.now(tz=UTC)
    ScenesRepo(conn).insert(Scene(id=sid, name=f"S-{sid}", created_at=ts, updated_at=ts))
    return sid


# -------- remember_rule --------


@pytest.mark.asyncio
async def test_remember_rule_persists_scene_scoped_row(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    result, events = await _remember_rule(
        _ctx(conn, sid),
        _RememberRuleInput(text="把具体公司归到大颗粒度", kind="rule"),
    )
    assert events == []
    assert result["text"] == "把具体公司归到大颗粒度"
    assert result["kind"] == "rule"
    rows = SceneMemoryRepo(conn).list_active_for_scene(sid)
    assert len(rows) == 1
    assert rows[0].scope == "scene"
    assert rows[0].scene_id == sid


@pytest.mark.asyncio
async def test_remember_rule_defaults_kind_to_rule(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    result, _ = await _remember_rule(_ctx(conn, sid), _RememberRuleInput(text="x"))
    assert result["kind"] == "rule"


@pytest.mark.asyncio
async def test_remember_rule_accepts_glossary_and_fact_kinds(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    await _remember_rule(_ctx(conn, sid), _RememberRuleInput(text="g", kind="glossary"))
    await _remember_rule(_ctx(conn, sid), _RememberRuleInput(text="f", kind="fact"))
    rows = SceneMemoryRepo(conn).list_active_for_scene(sid)
    assert {r.kind for r in rows} == {"glossary", "fact"}


# -------- forget_rule --------


@pytest.mark.asyncio
async def test_forget_rule_soft_deletes_scene_rule(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    create, _ = await _remember_rule(_ctx(conn, sid), _RememberRuleInput(text="rule", kind="rule"))
    out, _ = await _forget_rule(_ctx(conn, sid), _ForgetRuleInput(memory_id=create["id"]))
    assert out == {"id": create["id"], "forgotten": True}
    assert SceneMemoryRepo(conn).list_active_for_scene(sid) == []


@pytest.mark.asyncio
async def test_forget_rule_unknown_id_returns_error(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    out, _ = await _forget_rule(_ctx(conn, sid), _ForgetRuleInput(memory_id="missing"))
    assert "error" in out


@pytest.mark.asyncio
async def test_forget_rule_rejects_other_scene(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid_a = _mk_scene(conn)
    sid_b = _mk_scene(conn)
    create, _ = await _remember_rule(_ctx(conn, sid_b), _RememberRuleInput(text="b's rule"))
    out, _ = await _forget_rule(_ctx(conn, sid_a), _ForgetRuleInput(memory_id=create["id"]))
    assert "not a rule of the active scene" in out["error"]


@pytest.mark.asyncio
async def test_forget_rule_refuses_global_scope(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    """Global templates can't be soft-deleted via the per-scene tool —
    that would let any scene's agent erase a global default."""
    sid = _mk_scene(conn)
    ts = datetime.now(tz=UTC)
    g = SceneMemory(
        id=new_id(),
        scope="global",
        scene_id=None,
        kind="rule",
        text="g",
        created_at=ts,
        updated_at=ts,
    )
    SceneMemoryRepo(conn).insert(g)
    out, _ = await _forget_rule(_ctx(conn, sid), _ForgetRuleInput(memory_id=g.id))
    assert "not a rule of the active scene" in out["error"]


@pytest.mark.asyncio
async def test_forget_rule_idempotent_on_already_deleted(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    create, _ = await _remember_rule(_ctx(conn, sid), _RememberRuleInput(text="x"))
    SceneMemoryRepo(conn).soft_delete(create["id"])
    out, _ = await _forget_rule(_ctx(conn, sid), _ForgetRuleInput(memory_id=create["id"]))
    assert out["already_deleted"] is True


# -------- system_prompt injection --------


def test_system_prompt_includes_active_scene_rules(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    ts = datetime.now(tz=UTC)
    SceneMemoryRepo(conn).insert(
        SceneMemory(
            id="mem-keep",
            scope="scene",
            scene_id=sid,
            kind="rule",
            text="把具体公司归到大颗粒度",
            created_at=ts,
            updated_at=ts,
        )
    )
    SceneMemoryRepo(conn).insert(
        SceneMemory(
            id="mem-deleted",
            scope="scene",
            scene_id=sid,
            kind="rule",
            text="过期规则",
            created_at=ts,
            updated_at=ts,
            deleted_at=ts,
        )
    )

    prompt = build_system_prompt(conn=conn, scene_id=sid)
    assert "# 场景规则 (Scene Memory)" in prompt
    # NodeKind refactor — system prompt must surface the new artifact tool
    # and the two-axis model so the agent knows when not to use add_entity.
    assert "add_artifact" in prompt
    assert "node_kind" in prompt
    assert "把具体公司归到大颗粒度" in prompt
    assert "(id=mem-keep)" in prompt
    # Deleted rules and global rules of OTHER scenes never appear.
    assert "过期规则" not in prompt


def test_system_prompt_omits_section_when_no_rules(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    sid = _mk_scene(conn)
    prompt = build_system_prompt(conn=conn, scene_id=sid)
    # No rules → no header at all (avoid stray empty section).
    assert "# 场景规则" not in prompt
