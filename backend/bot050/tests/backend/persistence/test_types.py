"""Test the controlled vocabularies and enum invariants."""

from __future__ import annotations

from bot050.persistence.types import (
    ACTOR_KIND_ACTOR_TYPES,
    ActorType,
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
    JobStatus,
    NodeKind,
    ParentType,
    TriggerMode,
)


def test_actor_type_has_twelve_canonical_values() -> None:
    """Slice J (2026-04-28) added platform/association/charity/instrument;
    Slice O added media. Total: 7 originals + 4 J + 1 O = 12."""
    expected = {
        "government",
        "payer",
        "provider",
        "supplier",
        "patient",
        "intermediary",
        "platform",
        "association",
        "charity",
        "instrument",
        "media",
        "other",
    }
    assert {m.value for m in ActorType} == expected


def test_node_kind_has_three_values() -> None:
    """NodeKind refactor (P.x) introduces the kind axis. Three kinds is
    enough for current data; event/concept defer until needed."""
    assert {m.value for m in NodeKind} == {"actor", "instrument", "platform"}


def test_actor_kind_actor_types_excludes_legacy_placeholders() -> None:
    """`instrument` and `platform` actor_type values are legacy — when
    `node_kind = actor`, only the 10 real-actor categories are valid."""
    expected = {
        ActorType.GOVERNMENT,
        ActorType.PAYER,
        ActorType.PROVIDER,
        ActorType.SUPPLIER,
        ActorType.PATIENT,
        ActorType.INTERMEDIARY,
        ActorType.ASSOCIATION,
        ActorType.CHARITY,
        ActorType.MEDIA,
        ActorType.OTHER,
    }
    assert expected == ACTOR_KIND_ACTOR_TYPES
    assert ActorType.INSTRUMENT not in ACTOR_KIND_ACTOR_TYPES
    assert ActorType.PLATFORM not in ACTOR_KIND_ACTOR_TYPES


def test_edge_type_has_six_canonical_values() -> None:
    expected = {
        "money_flow",
        "information_flow",
        "service_flow",
        "policy_flow",
        "contractual",
        "other",
    }
    assert {m.value for m in EdgeType} == expected


def test_group_semantic_type_has_four_values() -> None:
    expected = {"process", "institutional", "geographic", "informal"}
    assert {m.value for m in GroupSemanticType} == expected


def test_created_via_has_four_values() -> None:
    expected = {"manual", "llm_scene", "llm_doc", "llm_agent"}
    assert {m.value for m in CreatedVia} == expected


def test_job_status_covers_full_state_machine() -> None:
    expected = {
        "pending",
        "extracting",
        "awaiting_review",
        "merging",
        "done",
        "failed",
        "cancelled",
    }
    assert {m.value for m in JobStatus} == expected


def test_parent_type_only_entity_or_relation() -> None:
    assert {m.value for m in ParentType} == {"entity", "relation"}


def test_trigger_mode_d1_d2_d3() -> None:
    assert {m.value for m in TriggerMode} == {"d1", "d2", "d3"}


def test_direction_only_directed_or_undirected() -> None:
    assert {m.value for m in Direction} == {"directed", "undirected"}


def test_enum_values_are_strings_for_storage_compatibility() -> None:
    """All enums must inherit from str so DuckDB stores them as VARCHAR."""
    for enum_cls in [
        ActorType,
        EdgeType,
        GroupSemanticType,
        CreatedVia,
        JobStatus,
        ParentType,
        TriggerMode,
        Direction,
    ]:
        member = next(iter(enum_cls))
        assert isinstance(member.value, str)
        assert isinstance(member, str)
