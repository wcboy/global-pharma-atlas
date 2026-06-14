"""Resolves issue anchor labels to db ids.

Per spec, GLM emits `anchored_entity_labels` and `anchored_relation_labels`
as label-strings (not ids — the LLM has no idea what db ids are). This
aligner walks each label, tries:
  1. Exact match against newly-extracted entities (mapped via label_to_id)
  2. Exact match against existing entities in scope (case-insensitive)
  3. Drop the anchor (record under unmatched_*_labels for telemetry)

Relation labels can come in two forms:
  - bare label, e.g. "缴纳保费" — match if unique
  - disambiguated, e.g. "投保用户 → 商业保险公司 | 缴纳保费"
The disambiguated form lets GLM target a specific edge when the same
label is reused on multiple relations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bot050.alignment.types import AlignedIssue

if TYPE_CHECKING:
    from bot050.llm.schemas import ExtractedIssue, ExtractedRelation
    from bot050.persistence.models import Entity, Relation


_DISAMBIG_RE = re.compile(r"^\s*(?P<src>.+?)\s*[→\->]+\s*(?P<dst>.+?)\s*\|\s*(?P<lbl>.+?)\s*$")


@dataclass(frozen=True)
class IssueAligner:
    """Resolves ExtractedIssue label-anchors to actual db ids.

    Inputs come from the orchestrator after entity/relation alignment:
      - `entity_label_to_id`: maps every newly-aligned-or-existing entity
        label (case-insensitive) to its final db id
      - `existing_entities`: pool to widen entity matching when an anchor
        label was not in this extraction's entities (e.g. issue mentions
        an entity that was already in db)
      - `existing_relations`: same for relations
      - `extracted_relations` + `relation_label_to_id`: lets us match a
        relation label to one of THIS extraction's relations
    """

    entity_label_to_id: dict[str, str]
    existing_entities: list[Entity]
    existing_relations: list[Relation]
    extracted_relations: list[ExtractedRelation]
    extracted_relation_label_to_id: dict[int, str]

    def align(self, issue: ExtractedIssue) -> AlignedIssue:
        anchored_entity_ids: list[str] = []
        unmatched_entities: list[str] = []
        seen_entity_ids: set[str] = set()
        for raw_label in issue.anchored_entity_labels:
            eid = self._resolve_entity_label(raw_label)
            if eid is None:
                unmatched_entities.append(raw_label)
                continue
            if eid in seen_entity_ids:
                continue
            anchored_entity_ids.append(eid)
            seen_entity_ids.add(eid)

        anchored_relation_ids: list[str] = []
        unmatched_relations: list[str] = []
        seen_relation_ids: set[str] = set()
        for raw_label in issue.anchored_relation_labels:
            rid = self._resolve_relation_label(raw_label)
            if rid is None:
                unmatched_relations.append(raw_label)
                continue
            if rid in seen_relation_ids:
                continue
            anchored_relation_ids.append(rid)
            seen_relation_ids.add(rid)

        return AlignedIssue(
            extracted=issue,
            anchored_entity_ids=anchored_entity_ids,
            anchored_relation_ids=anchored_relation_ids,
            unmatched_entity_labels=unmatched_entities,
            unmatched_relation_labels=unmatched_relations,
        )

    def _resolve_entity_label(self, raw_label: str) -> str | None:
        target = raw_label.strip().casefold()
        if not target:
            return None
        # 1. extracted entities (post-alignment ids)
        for label, eid in self.entity_label_to_id.items():
            if label.casefold() == target:
                return eid
        # 2. existing entities pool (label or alias)
        for ent in self.existing_entities:
            if ent.deleted_at is not None:
                continue
            if ent.label.casefold() == target:
                return ent.id
            for alias in ent.aliases:
                if alias.casefold() == target:
                    return ent.id
        return None

    def _resolve_relation_label(self, raw_label: str) -> str | None:
        # Form A: "src → dst | label" — disambiguated against this extraction.
        m = _DISAMBIG_RE.match(raw_label)
        if m:
            src = m.group("src").strip()
            dst = m.group("dst").strip()
            lbl = m.group("lbl").strip()
            for idx, er in enumerate(self.extracted_relations):
                if (
                    er.src_label.strip() == src
                    and er.dst_label.strip() == dst
                    and er.label.strip() == lbl
                ):
                    return self.extracted_relation_label_to_id.get(idx)
            # disambig form did not match this extraction; try existing pool
            return self._existing_relation_by_endpoints_label(src, dst, lbl)

        # Form B: bare label — only resolves if unique among extracted relations.
        target = raw_label.strip()
        if not target:
            return None
        matches: list[str] = []
        for idx, er in enumerate(self.extracted_relations):
            if er.label.strip() == target:
                rid = self.extracted_relation_label_to_id.get(idx)
                if rid is not None:
                    matches.append(rid)
        if len(matches) == 1:
            return matches[0]
        # try existing pool by bare label
        existing_matches = [
            r.id for r in self.existing_relations if r.deleted_at is None and r.label == target
        ]
        if len(existing_matches) == 1:
            return existing_matches[0]
        return None

    def _existing_relation_by_endpoints_label(
        self, src_label: str, dst_label: str, rel_label: str
    ) -> str | None:
        src_id = self.entity_label_to_id.get(src_label) or self._existing_entity_id(src_label)
        dst_id = self.entity_label_to_id.get(dst_label) or self._existing_entity_id(dst_label)
        if src_id is None or dst_id is None:
            return None
        for r in self.existing_relations:
            if r.deleted_at is not None:
                continue
            if r.src_id == src_id and r.dst_id == dst_id and r.label == rel_label:
                return r.id
        return None

    def _existing_entity_id(self, label: str) -> str | None:
        target = label.strip().casefold()
        for ent in self.existing_entities:
            if ent.deleted_at is not None:
                continue
            if ent.label.casefold() == target:
                return ent.id
        return None
