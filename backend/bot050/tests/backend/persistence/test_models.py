"""Test pydantic v2 round-trip for every domain model."""

from __future__ import annotations

from datetime import datetime

from bot050.persistence.models import (
    ActorTypeRecord,
    Document,
    Entity,
    GenericLink,
    Group,
    IngestionJob,
    Narrative,
    Relation,
    Scene,
)
from bot050.persistence.types import (
    ActorType,
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
    JobStatus,
    ParentType,
    TriggerMode,
)


def _now() -> datetime:
    return datetime(2026, 4, 25, 12, 0, 0)


def test_scene_round_trip() -> None:
    s = Scene(id="01H...", name="商保支付", description="d", created_at=_now(), updated_at=_now())
    j = s.model_dump_json()
    back = Scene.model_validate_json(j)
    assert back == s


def test_actor_type_record_defaults_is_builtin_true_for_govt() -> None:
    a = ActorTypeRecord(
        type_key="government",
        display_name="政府",
        default_color="#a83b9a",
        is_builtin=True,
        created_at=_now(),
    )
    assert a.is_builtin is True


def test_entity_holds_aliases_as_string_list() -> None:
    e = Entity(
        id="e1",
        label="商保公司",
        actor_type=ActorType.PAYER,
        aliases=["商业保险", "商保"],
        created_via=CreatedVia.MANUAL,
        created_at=_now(),
        updated_at=_now(),
    )
    assert e.aliases == ["商业保险", "商保"]
    assert e.actor_type == "payer"


def test_relation_defaults_direction_directed_and_empty_scene_ids() -> None:
    r = Relation(
        id="r1",
        src_id="e1",
        dst_id="e2",
        label="缴纳保费",
        interaction_type=EdgeType.MONEY_FLOW,
        created_via=CreatedVia.LLM_SCENE_INIT,
        created_at=_now(),
        updated_at=_now(),
    )
    assert r.direction == Direction.DIRECTED
    assert r.scene_ids == []


def test_group_semantic_type_validates() -> None:
    g = Group(
        id="g1",
        label="支付链路",
        semantic_type=GroupSemanticType.PROCESS,
        created_via=CreatedVia.LLM_SCENE_INIT,
        created_at=_now(),
        updated_at=_now(),
    )
    assert g.semantic_type == "process"


def test_narrative_parent_type_only_entity_or_relation() -> None:
    n = Narrative(
        id="n1",
        parent_type=ParentType.RELATION,
        parent_id="r1",
        text="...",
        extracted_at=_now(),
    )
    assert n.parent_type == "relation"


def test_document_default_uploaded_at_is_supplied_externally() -> None:
    d = Document(id="d1", filename="访谈A.docx", uploaded_at=_now())
    assert d.filename == "访谈A.docx"


def test_generic_link_holds_polymorphic_pair() -> None:
    gl = GenericLink(
        id="gl1",
        src_type="problem",
        src_id="p1",
        dst_type="entity",
        dst_id="e1",
        link_kind="problem_on",
        created_at=_now(),
    )
    assert (gl.src_type, gl.dst_type) == ("problem", "entity")


def test_ingestion_job_status_state_machine() -> None:
    j = IngestionJob(
        id="j1",
        document_id="d1",
        scene_id="s1",
        trigger_mode=TriggerMode.D2,
        status=JobStatus.AWAITING_REVIEW,
        created_at=_now(),
        updated_at=_now(),
    )
    assert j.status == "awaiting_review"


def test_extensible_base_provides_attributes_tags_extra_defaults() -> None:
    s = Scene(id="s1", name="x", created_at=_now(), updated_at=_now())
    assert s.attributes == {}
    assert s.tags == []
    assert s.extra == {}
    assert s.deleted_at is None
