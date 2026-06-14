"""Shared fixtures for agent tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.persistence.db import connect
from bot050.persistence.ids import new_id
from bot050.persistence.migrations import migrate
from bot050.persistence.models import (
    AgentSession,
    Entity,
    Relation,
    Scene,
)
from bot050.persistence.repositories.agent_sessions import AgentSessionsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import (
    CreatedVia,
    Direction,
    EdgeType,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import duckdb


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A fresh migrated DuckDB per test."""
    db = tmp_path / "agent-test.duckdb"
    migrate(db)
    c = connect(db)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def populated_scene(conn: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Scene with 3 entities + 2 relations + 1 agent session.

    Mirrors the kind of mid-conversation state the runner sees: a
    scene that already has content the agent must reason over.
    """
    ts = datetime.now(tz=UTC)
    scene_id = new_id()
    ScenesRepo(conn).insert(
        Scene(id=scene_id, name="商保支付", description="测试", created_at=ts, updated_at=ts)
    )

    e_repo = EntitiesRepo(conn)
    patient_id = new_id()
    payer_id = new_id()
    provider_id = new_id()
    e_repo.insert(
        Entity(
            id=patient_id,
            label="投保用户",
            actor_type="patient",
            description_short="购买商业健康险",
            aliases=["参保人"],
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    e_repo.insert(
        Entity(
            id=payer_id,
            label="商保公司",
            actor_type="payer",
            description_short="承保健康险",
            aliases=[],
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    e_repo.insert(
        Entity(
            id=provider_id,
            label="三甲医院",
            actor_type="provider",
            description_short="医保定点机构",
            aliases=[],
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )

    r_repo = RelationsRepo(conn)
    rel1_id = new_id()
    rel2_id = new_id()
    r_repo.insert(
        Relation(
            id=rel1_id,
            src_id=patient_id,
            dst_id=payer_id,
            scene_ids=[scene_id],
            label="缴纳保费",
            interaction_type=EdgeType.MONEY_FLOW,
            direction=Direction.DIRECTED,
            description_short="按月缴费",
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )
    r_repo.insert(
        Relation(
            id=rel2_id,
            src_id=payer_id,
            dst_id=provider_id,
            scene_ids=[scene_id],
            label="理赔结算",
            interaction_type=EdgeType.MONEY_FLOW,
            direction=Direction.DIRECTED,
            description_short="结算赔付",
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )

    session_id = new_id()
    AgentSessionsRepo(conn).insert(
        AgentSession(
            id=session_id,
            scene_id=scene_id,
            title="测试会话",
            created_at=ts,
            updated_at=ts,
        )
    )

    return {
        "scene_id": scene_id,
        "session_id": session_id,
        "patient_id": patient_id,
        "payer_id": payer_id,
        "provider_id": provider_id,
        "rel1_id": rel1_id,
        "rel2_id": rel2_id,
    }
