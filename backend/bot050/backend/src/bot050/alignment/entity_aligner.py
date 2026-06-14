"""Three-stage entity aligner. Stage S1 = exact + alias (case-insensitive)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from rapidfuzz import fuzz

from bot050.alignment.types import AlignmentDecision, MatchKind

if TYPE_CHECKING:
    from bot050.llm.schemas import ExtractedEntity
    from bot050.persistence.models import Entity


_S2_FUZZY_THRESHOLD = 92  # spec §3.4 — rapidfuzz token_sort_ratio ≥ 92
_S3_LLM_CONFIDENCE_THRESHOLD = 0.75  # spec §3.4


@dataclass(frozen=True)
class EntityAligner:
    """Pure-function aligner over an in-memory entity pool.

    Caller passes `existing` (typically `EntitiesRepo.list_alive()`); aligner
    does NOT touch the DB itself. This keeps the aligner trivial to unit-test
    and lets the orchestrator decide whether to scope to a scene or use the
    global pool.
    """

    existing: list[Entity]

    def align(self, extracted: ExtractedEntity) -> AlignmentDecision:
        s1 = self._stage_1_exact_or_alias(extracted)
        if s1 is not None:
            return s1
        s2 = self._stage_2_fuzzy(extracted)
        s3 = self._stage_3_llm_hint(extracted)
        # Conflict: S2 and S3 both fire on different ids — forces user review
        if s2 is not None and s3 is not None and s2.matched_id != s3.matched_id:
            return AlignmentDecision(
                match_kind=MatchKind.CONFLICT,
                matched_id=None,
                confidence=0.0,
                reason=(
                    f"S2 fuzzy → {s2.matched_id!r} but S3 LLM hint → {s3.matched_id!r} "
                    f"(LLM conf {extracted.alignment.confidence:.2f}). "
                    "Auto-accept disabled; user must choose."
                ),
            )
        if s2 is not None:
            return s2
        if s3 is not None:
            return s3
        return AlignmentDecision(
            match_kind=MatchKind.NEW,
            matched_id=None,
            confidence=0.0,
            reason="no S1/S2/S3 match",
        )

    def _stage_1_exact_or_alias(self, extracted: ExtractedEntity) -> AlignmentDecision | None:
        target = extracted.label.casefold()
        for ent in self.existing:
            if ent.label.casefold() == target:
                return AlignmentDecision(
                    match_kind=MatchKind.EXACT,
                    matched_id=ent.id,
                    confidence=1.0,
                    reason=f"label exact match: {ent.label!r}",
                )
        for ent in self.existing:
            for alias in ent.aliases:
                if alias.casefold() == target:
                    return AlignmentDecision(
                        match_kind=MatchKind.ALIAS,
                        matched_id=ent.id,
                        confidence=1.0,
                        reason=f"alias match on {ent.label!r}: alias={alias!r}",
                    )
        return None

    def _stage_2_fuzzy(self, extracted: ExtractedEntity) -> AlignmentDecision | None:
        target = extracted.label
        target_actor_type = extracted.actor_type.value
        best_ratio = 0.0
        best_id: str | None = None
        best_label: str | None = None
        for ent in self.existing:
            if ent.actor_type != target_actor_type:
                continue
            ratio = fuzz.token_sort_ratio(target, ent.label)
            if ratio > best_ratio:
                best_ratio = ratio
                best_id = ent.id
                best_label = ent.label
        if best_id is not None and best_ratio >= _S2_FUZZY_THRESHOLD:
            return AlignmentDecision(
                match_kind=MatchKind.FUZZY,
                matched_id=best_id,
                confidence=best_ratio / 100.0,
                reason=f"fuzzy ratio {best_ratio:.0f} ≥ {_S2_FUZZY_THRESHOLD} on {best_label!r}",
            )
        return None

    def _stage_3_llm_hint(self, extracted: ExtractedEntity) -> AlignmentDecision | None:
        hint = extracted.alignment
        if hint.suggested_match_id is None:
            return None
        if hint.confidence < _S3_LLM_CONFIDENCE_THRESHOLD:
            return None
        # Hallucination guard
        if not any(ent.id == hint.suggested_match_id for ent in self.existing):
            return None
        return AlignmentDecision(
            match_kind=MatchKind.LLM_SUGGESTED,
            matched_id=hint.suggested_match_id,
            confidence=hint.confidence,
            reason=f"LLM suggested {hint.suggested_match_id!r} (conf {hint.confidence:.2f}); reasoning: {hint.reasoning!r}",
        )
