"""Pre-validation cleanup of LLM JSON.

Order of application (in providers/glm.py):
  1. rewrite_pbm_to_tpa
  2. normalize_actor_types
  3. fill_orphan_src_dst_stubs
THEN ExtractionResult.model_validate(...).
"""

from __future__ import annotations

from typing import Any

from bot050.persistence.types import ActorType

_KNOWN_ACTOR_TYPES = {a.value for a in ActorType}


def _replace_pbm(text: str) -> str:
    return text.replace("PBM", "TPA").replace("pbm", "TPA") if isinstance(text, str) else text


def rewrite_pbm_to_tpa(payload: dict[str, Any]) -> dict[str, Any]:
    """Rewrite PBM → TPA in entity labels/aliases and relation labels."""
    for e in payload.get("entities", []):
        if "label" in e:
            e["label"] = _replace_pbm(e["label"])
        if "aliases" in e:
            e["aliases"] = [_replace_pbm(a) for a in e["aliases"]]
    for r in payload.get("relations", []):
        if "label" in r:
            r["label"] = _replace_pbm(r["label"])
    return payload


def normalize_actor_types(payload: dict[str, Any]) -> dict[str, Any]:
    """Coerce unknown actor_type to 'other' and stash the raw value."""
    for e in payload.get("entities", []):
        raw = e.get("actor_type")
        if isinstance(raw, str) and raw not in _KNOWN_ACTOR_TYPES:
            e.setdefault("attributes", {})
            e["attributes"]["actor_type_raw"] = raw
            e["actor_type"] = ActorType.OTHER.value
    return payload


def fill_orphan_src_dst_stubs(payload: dict[str, Any]) -> dict[str, Any]:
    """For any relation referencing a label not in entities, insert a stub."""
    entities: list[dict[str, Any]] = payload.get("entities", [])
    known = {e.get("label") for e in entities if e.get("label")}
    relations: list[dict[str, Any]] = payload.get("relations", [])
    for r in relations:
        for side in ("src_label", "dst_label"):
            label = r.get(side)
            if not label or label in known:
                continue
            entities.append(
                {
                    "label": label,
                    "actor_type": ActorType.OTHER.value,
                    "description_short": "(自动补全的占位实体)",
                    "aliases": [],
                    "attributes": {"inserted_as_orphan_stub": True},
                    "alignment": {
                        "suggested_match_id": None,
                        "confidence": 0.0,
                        "reasoning": "post-process: orphan stub for missing src/dst label",
                    },
                }
            )
            known.add(label)
    payload["entities"] = entities
    return payload
