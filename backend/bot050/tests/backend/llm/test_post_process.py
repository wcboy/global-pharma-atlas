"""Post-processing safety hooks (spec §3.10).

These run BEFORE pydantic validation, on raw LLM JSON dicts. They:
- rewrite "PBM" labels/aliases to "TPA"
- coerce unknown actor_type to "other", preserving the raw value in
  attributes.actor_type_raw
- insert stub entities (actor_type=other) when relations reference
  src/dst labels that don't exist in the entities list
"""

from __future__ import annotations

from bot050.llm.post_process import (
    fill_orphan_src_dst_stubs,
    normalize_actor_types,
    rewrite_pbm_to_tpa,
)
from bot050.persistence.types import ActorType


def _stub_alignment() -> dict[str, object]:
    return {"suggested_match_id": None, "confidence": 0.0, "reasoning": ""}


def test_pbm_in_label_rewritten_to_tpa() -> None:
    payload = {
        "entities": [
            {
                "label": "PBM 第三方",
                "actor_type": "intermediary",
                "description_short": "x",
                "aliases": [],
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "relations": [],
        "groups": [],
    }
    out = rewrite_pbm_to_tpa(payload)
    assert out["entities"][0]["label"] == "TPA 第三方"


def test_pbm_in_aliases_rewritten() -> None:
    payload = {
        "entities": [
            {
                "label": "X",
                "actor_type": "intermediary",
                "description_short": "x",
                "aliases": ["PBM"],
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "relations": [],
        "groups": [],
    }
    out = rewrite_pbm_to_tpa(payload)
    assert out["entities"][0]["aliases"] == ["TPA"]


def test_pbm_in_relation_label_rewritten() -> None:
    payload = {
        "entities": [],
        "relations": [
            {
                "src_label": "A",
                "dst_label": "B",
                "label": "PBM 协议",
                "interaction_type": "contractual",
                "description_short": "x",
                "description_detailed": "x",
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "groups": [],
    }
    out = rewrite_pbm_to_tpa(payload)
    assert out["relations"][0]["label"] == "TPA 协议"


def test_unknown_actor_type_fallback_to_other() -> None:
    payload = {
        "entities": [
            {
                "label": "X",
                "actor_type": "regulator",  # not a known type
                "description_short": "x",
                "aliases": [],
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "relations": [],
        "groups": [],
    }
    out = normalize_actor_types(payload)
    e = out["entities"][0]
    assert e["actor_type"] == ActorType.OTHER.value
    assert e["attributes"]["actor_type_raw"] == "regulator"


def test_known_actor_type_left_alone() -> None:
    payload = {
        "entities": [
            {
                "label": "X",
                "actor_type": "patient",
                "description_short": "x",
                "aliases": [],
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "relations": [],
        "groups": [],
    }
    out = normalize_actor_types(payload)
    e = out["entities"][0]
    assert e["actor_type"] == "patient"
    assert "actor_type_raw" not in e["attributes"]


def test_orphan_src_label_creates_stub_entity() -> None:
    payload = {
        "entities": [
            {
                "label": "B",
                "actor_type": "patient",
                "description_short": "x",
                "aliases": [],
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "relations": [
            {
                "src_label": "GHOST",
                "dst_label": "B",
                "label": "x",
                "interaction_type": "money_flow",
                "description_short": "x",
                "description_detailed": "x",
                "attributes": {},
                "alignment": _stub_alignment(),
            },
        ],
        "groups": [],
    }
    out = fill_orphan_src_dst_stubs(payload)
    labels = {e["label"] for e in out["entities"]}
    assert labels == {"B", "GHOST"}
    ghost = next(e for e in out["entities"] if e["label"] == "GHOST")
    assert ghost["actor_type"] == ActorType.OTHER.value
    assert ghost["attributes"].get("inserted_as_orphan_stub") is True
