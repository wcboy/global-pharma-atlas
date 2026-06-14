"""TwoStageMethod — KG-Gen-style two-stage extraction.

Stage 1: extract entities only (no relations / groups / issues).
Stage 2: extract relations + groups + issues, constrained to the
entities from stage 1 (passed as `known_entities`).

The cross-reference invariant — every relation src/dst, group member,
issue anchor MUST be present in stage-1's entity label set — is enforced
inside the provider's `extract_relations_given_entities` so it can drive
the existing dual-track retry/correction loop. TwoStageMethod just
orchestrates the two calls and merges the result.

Spec §6.2 / §6.4. Companion research:
docs/specs/2026-05-10-kg-gen-twostage-research.md.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.llm.schemas import ExtractionResult

if TYPE_CHECKING:
    from bot050.llm.provider import DocumentMeta, LLMProvider, ProgressCallback
    from bot050.persistence.models import Entity, Scene


class TwoStageMethod:
    async def extract(
        self,
        *,
        provider: LLMProvider,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        scene: Scene,
        document_meta: DocumentMeta,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult:
        # Stage 1: entities only. The provider validates that the model
        # output is entities-only (no leaked relations) and runs the
        # standard dual-track retry on schema violations.
        stage1: ExtractionResult = await provider.extract_entities_only(  # type: ignore[attr-defined]
            chunk_text=chunk_text,
            chunk_index=chunk_index,
            chunk_offset=chunk_offset,
            existing_entities=existing_entities,
            scene=scene,
            document_meta=document_meta,
            progress_cb=progress_cb,
        )

        # Stage 2: relations / groups / issues constrained to stage-1
        # entity labels. The provider rejects any output whose label
        # references escape that set.
        stage2: ExtractionResult = await provider.extract_relations_given_entities(  # type: ignore[attr-defined]
            chunk_text=chunk_text,
            chunk_index=chunk_index,
            chunk_offset=chunk_offset,
            existing_entities=existing_entities,
            known_entities=list(stage1.entities),
            scene=scene,
            document_meta=document_meta,
            progress_cb=progress_cb,
        )

        return ExtractionResult(
            entities=list(stage1.entities),
            relations=list(stage2.relations),
            groups=list(stage2.groups),
            issues=list(stage2.issues),
            chunk_meta=list(stage1.chunk_meta) + list(stage2.chunk_meta),
            raw_llm_responses=list(stage1.raw_llm_responses)
            + list(stage2.raw_llm_responses),
        )
