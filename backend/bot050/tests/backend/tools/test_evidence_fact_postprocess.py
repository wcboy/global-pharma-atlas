"""Evidence/Fact lightweight post-processing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.db import connect
from bot050.persistence.ids import new_id
from bot050.persistence.migrations import migrate
from bot050.persistence.models import Citation, EvidenceFact, Scene
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import CreatedVia
from bot050.tools.evidence_fact_postprocess import postprocess_evidence_facts

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import duckdb


@pytest.fixture
def migrated_conn(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    db_path = tmp_path / "postprocess.duckdb"
    migrate(db_path)
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def _seed_scene(conn: duckdb.DuckDBPyConnection) -> str:
    ts = now()
    scene = Scene(id=new_id(), name="后处理场景", created_at=ts, updated_at=ts)
    ScenesRepo(conn).insert(scene)
    return scene.id


def _fact(scene_id: str, *, object_text: str, doc_id: str = "doc_1") -> EvidenceFact:
    ts = now()
    return EvidenceFact(
        id=new_id(),
        scene_id=scene_id,
        fact_type="metric_observation",
        subject_label="浙丽保",
        predicate="赔付率",
        object_text=object_text,
        source_doc_ids=[doc_id],
        linked_entity_ids=["ent_1"],
        created_via=CreatedVia.LLM_AGENT,
        citations=[Citation(doc_id=doc_id, snippet=object_text)],
        created_at=ts,
        updated_at=ts,
    )


def test_postprocess_dry_run_reports_duplicates(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    scene_id = _seed_scene(migrated_conn)
    repo = EvidenceFactsRepo(migrated_conn)
    repo.insert(_fact(scene_id, object_text="赔付率达到95.4%。", doc_id="doc_a"))
    repo.insert(_fact(scene_id, object_text="赔付率达到 95.4%", doc_id="doc_b"))

    report = postprocess_evidence_facts(migrated_conn, scene_ids=[scene_id], apply=False)

    assert report["duplicate_facts"] == 1
    assert report["scenes"][0]["duplicate_groups"] == 1
    assert len(repo.list_by_scene(scene_id)) == 2


def test_postprocess_apply_merges_and_soft_deletes_duplicates(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    scene_id = _seed_scene(migrated_conn)
    repo = EvidenceFactsRepo(migrated_conn)
    repo.insert(_fact(scene_id, object_text="赔付率达到95.4%。", doc_id="doc_a"))
    repo.insert(_fact(scene_id, object_text="赔付率达到 95.4%", doc_id="doc_b"))

    report = postprocess_evidence_facts(migrated_conn, scene_ids=[scene_id], apply=True)
    alive = repo.list_by_scene(scene_id)

    assert report["duplicate_facts"] == 1
    assert len(alive) == 1
    assert sorted(alive[0].source_doc_ids) == ["doc_a", "doc_b"]
    assert alive[0].attributes["dedupe_merged_fact_ids"]
