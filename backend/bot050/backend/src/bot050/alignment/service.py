"""Alignment orchestrator — runs entity aligner first, builds label→decision map,
then runs relation aligner using that map, then computes summary.

Stays in-memory; no DB writes. Caller decides whether to persist (M5b/M9 will).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from bot050.alignment.entity_aligner import EntityAligner
from bot050.alignment.relation_aligner import RelationAligner
from bot050.alignment.summary import compute_summary
from bot050.alignment.types import (
    AlignedEntity,
    AlignedExtractionResult,
    AlignedRelation,
)

if TYPE_CHECKING:
    from bot050.llm.schemas import ExtractionResult
    from bot050.persistence.models import Entity
    from bot050.persistence.repositories.relations import RelationsRepo


@dataclass
class AlignmentService:
    existing_entities: list[Entity]
    relations_repo: RelationsRepo

    def align(self, extraction: ExtractionResult) -> AlignedExtractionResult:
        entity_aligner = EntityAligner(existing=self.existing_entities)
        relation_aligner = RelationAligner(relations_repo=self.relations_repo)

        aligned_entities: list[AlignedEntity] = []
        label_to_decision = {}
        for ee in extraction.entities:
            decision = entity_aligner.align(ee)
            aligned_entities.append(AlignedEntity(extracted=ee, decision=decision))
            label_to_decision[ee.label] = decision

        aligned_relations: list[AlignedRelation] = [
            AlignedRelation(
                extracted=er,
                decision=relation_aligner.align(extracted=er, label_to_decision=label_to_decision),
            )
            for er in extraction.relations
        ]

        summary = compute_summary(aligned_entities, aligned_relations)

        return AlignedExtractionResult(
            entities=aligned_entities,
            relations=aligned_relations,
            summary=summary,
            raw=extraction,
        )
