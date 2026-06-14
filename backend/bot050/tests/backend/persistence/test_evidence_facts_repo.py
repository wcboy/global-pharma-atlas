"""EvidenceFact persistence: traceable facts stay separate from graph topology."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Citation, EvidenceFact, Scene
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.types import CreatedVia

if TYPE_CHECKING:
    import duckdb


SESSION_A = "sess-facts-A"


def _seed_scene(conn: duckdb.DuckDBPyConnection) -> str:
    ts = now()
    scene = Scene(id=new_id(), name="事实层场景", created_at=ts, updated_at=ts)
    ScenesRepo(conn).insert(scene)
    return scene.id


def _fact(scene_id: str, **kwargs) -> EvidenceFact:
    ts = now()
    return EvidenceFact(
        id=new_id(),
        scene_id=scene_id,
        fact_type="metric_observation",
        subject_label="浙丽保",
        predicate="赔付率",
        object_text="三年累计赔付率 95.4%",
        metric_key="claim_ratio",
        value=95.4,
        value_text="95.4%",
        unit="%",
        time_period="三年累计",
        geography="丽水",
        source_doc_ids=["att_1"],
        linked_entity_ids=["ent_1"],
        material_type="interview",
        confidence="direct",
        created_via=CreatedVia.LLM_AGENT,
        citations=[
            Citation(
                doc_id="att_1",
                snippet="三年累计惠及221万人次，赔付6.2亿元，赔付率95.4%。",
            )
        ],
        created_at=ts,
        updated_at=ts,
        **kwargs,
    )


def test_insert_get_and_list_by_scene(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    repo = EvidenceFactsRepo(migrated_conn)
    fact = _fact(scene_id, attributes={"source_path": "访谈/0724.docx"}, tags=["惠民保"])

    repo.insert(fact)

    fetched = repo.get(fact.id)
    assert fetched.subject_label == "浙丽保"
    assert fetched.value == 95.4
    assert fetched.source_refs == ["att_1"]
    assert fetched.attributes["source_path"] == "访谈/0724.docx"

    listed = repo.list_by_scene(scene_id)
    assert [item.id for item in listed] == [fact.id]


def test_fact_draft_lifecycle(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    repo = EvidenceFactsRepo(migrated_conn)
    draft = _fact(scene_id, draft_session_id=SESSION_A)
    repo.insert(draft)

    assert repo.list_by_scene(scene_id) == []
    assert [item.id for item in repo.list_drafts(SESSION_A)] == [draft.id]

    summary = repo.commit_drafts(SESSION_A)

    assert summary == {"added": 1, "replaced": 0, "deleted": 0}
    committed = repo.list_by_scene(scene_id)
    assert [item.id for item in committed] == [draft.id]
    assert committed[0].draft_session_id is None
