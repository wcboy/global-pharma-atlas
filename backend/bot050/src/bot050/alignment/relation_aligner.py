"""Relation alignment via triple-equality (src_id, dst_id, interaction_type).

Per spec §3.5 there is no fuzzy matching on relations — labels are too
free-form. The narrative trail (M5b/M9) carries the nuance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from bot050.alignment.types import AlignmentDecision, MatchKind

if TYPE_CHECKING:
    from bot050.llm.schemas import ExtractedRelation
    from bot050.persistence.repositories.relations import RelationsRepo


@dataclass
class RelationAligner:
    relations_repo: RelationsRepo

    def align(
        self,
        *,
        extracted: ExtractedRelation,
        label_to_decision: dict[str, AlignmentDecision],
    ) -> AlignmentDecision:
        src_decision = label_to_decision.get(extracted.src_label)
        dst_decision = label_to_decision.get(extracted.dst_label)

        # Defensive: missing endpoint in map → treat as NEW (caller likely passed
        # an extracted relation whose endpoint wasn't part of the entity batch).
        if src_decision is None or dst_decision is None:
            return AlignmentDecision(
                match_kind=MatchKind.NEW,
                matched_id=None,
                confidence=0.0,
                reason="endpoint label not in alignment map",
            )

        # Endpoint conflict propagates
        if (
            src_decision.match_kind == MatchKind.CONFLICT
            or dst_decision.match_kind == MatchKind.CONFLICT
        ):
            return AlignmentDecision(
                match_kind=MatchKind.CONFLICT,
                matched_id=None,
                confidence=0.0,
                reason="relation endpoint is in conflict; cannot align",
            )

        # Either endpoint NEW → relation is NEW (per spec §3.5)
        if (
            src_decision.match_kind == MatchKind.NEW
            or dst_decision.match_kind == MatchKind.NEW
            or src_decision.matched_id is None
            or dst_decision.matched_id is None
        ):
            return AlignmentDecision(
                match_kind=MatchKind.NEW,
                matched_id=None,
                confidence=0.0,
                reason="at least one endpoint is new",
            )

        # Triple lookup
        existing = self.relations_repo.find_triple_match(
            src_decision.matched_id,
            dst_decision.matched_id,
            extracted.interaction_type,
        )
        if existing is None:
            return AlignmentDecision(
                match_kind=MatchKind.NEW,
                matched_id=None,
                confidence=0.0,
                reason="no triple match",
            )

        if existing.direction != extracted.direction:
            return AlignmentDecision(
                match_kind=MatchKind.CONFLICT,
                matched_id=None,
                confidence=0.0,
                reason=(
                    f"triple matches {existing.id!r} but direction conflict "
                    f"(existing={existing.direction.value!r}, new={extracted.direction!r})"
                ),
            )

        return AlignmentDecision(
            match_kind=MatchKind.EXACT,
            matched_id=existing.id,
            confidence=1.0,
            reason=f"triple match: {existing.id!r}",
        )
