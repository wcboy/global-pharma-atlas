"""End-to-end replay: real GLM fixture -> GLMProvider -> AlignmentService -> assert.

This test does NOT touch the network; it replays the recorded HTTP envelope
from Plan 05 B-calibration through GLMProvider's MockTransport, then runs
the result through AlignmentService against an empty DB (so all entities
should be NEW), and against a preseeded DB (one entity should EXACT-match).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.alignment import AlignmentService, MatchKind
from bot050.llm import SceneGenerationConstraints

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.asyncio
async def test_e2e_glm_fixture_through_alignment(
    happy_glm_provider,  # noqa: ANN001 — fixture from conftest
    db_path: Path,
) -> None:
    """Real GLM-5.1 fixture replays into a stable AlignedExtractionResult."""
    from bot050.persistence.db import connect
    from bot050.persistence.repositories.entities import EntitiesRepo
    from bot050.persistence.repositories.relations import RelationsRepo

    extraction = await happy_glm_provider.generate_initial_scene(
        scene_name="商保支付",
        scene_description="国内商业健康保险的支付链路",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    assert len(extraction.entities) >= 4

    conn = connect(str(db_path))
    try:
        existing = EntitiesRepo(conn).list_alive()  # empty DB
        rel_repo = RelationsRepo(conn)
        aligned = AlignmentService(existing_entities=existing, relations_repo=rel_repo).align(
            extraction
        )
    finally:
        conn.close()

    # Empty DB -> every entity must be NEW
    assert all(ae.decision.match_kind == MatchKind.NEW for ae in aligned.entities), [
        ae.decision.match_kind for ae in aligned.entities
    ]
    # Every relation should be NEW (since all endpoints are NEW)
    assert all(ar.decision.match_kind == MatchKind.NEW for ar in aligned.relations)
    # Summary
    assert aligned.summary.new_entities == len(extraction.entities)
    assert aligned.summary.matched_entities == 0
    assert aligned.summary.conflict_entities == 0
    assert aligned.summary.can_auto_accept is True


@pytest.mark.asyncio
async def test_e2e_glm_fixture_with_preseeded_match(
    happy_glm_provider,  # noqa: ANN001 — fixture from conftest
    tmp_path: Path,
) -> None:
    """Preseed an entity that matches a GLM-extracted label — verify EXACT match."""
    from bot050.persistence.db import connect
    from bot050.persistence.ids import new_id
    from bot050.persistence.migrations import migrate
    from bot050.persistence.models import CreatedVia, Entity
    from bot050.persistence.repositories.entities import EntitiesRepo
    from bot050.persistence.repositories.relations import RelationsRepo

    db_path = tmp_path / "preseed.duckdb"
    migrate(db_path)

    conn = connect(str(db_path))
    try:
        # Preseed an entity matching one of the labels in the GLM fixture.
        # The fixture's first entity is "患者". Match on that.
        now = datetime.now(UTC)
        preseed = Entity(
            id=new_id(),
            label="患者",
            actor_type="patient",
            description_short=None,
            aliases=[],
            created_via=CreatedVia.MANUAL,
            embedding=None,
            attributes={},
            tags=[],
            extra={},
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        EntitiesRepo(conn).insert(preseed)

        extraction = await happy_glm_provider.generate_initial_scene(
            scene_name="商保支付",
            scene_description="x",
            existing_entities=[preseed],
            constraints=SceneGenerationConstraints(),
        )
        existing = EntitiesRepo(conn).list_alive()
        aligned = AlignmentService(
            existing_entities=existing, relations_repo=RelationsRepo(conn)
        ).align(extraction)
    finally:
        conn.close()

    # Find the aligned entity whose label is "患者"
    matched = [ae for ae in aligned.entities if ae.extracted.label == "患者"]
    assert len(matched) == 1, "GLM fixture should contain entity '患者'"
    assert matched[0].decision.match_kind == MatchKind.EXACT
    assert matched[0].decision.matched_id == preseed.id
