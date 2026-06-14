"""ExtractionMethod — strategy that wraps a provider+chunk into an
ExtractionResult.

Phase 3 §6.2 (spec: docs/specs/2026-05-10-bot050-hyperextract-borrow-spec.md).
The provider abstracts "which LLM"; the method abstracts "how to coax
the result". Decoupling them lets us add KG-Gen-style two-stage
extraction without touching `get_llm_provider` or its 6 callers.

The signature here mirrors `LLMProvider.extract_from_chunk` minus
`target_schema` (methods always emit ExtractionResult). All kwargs are
forwarded straight through for SinglePassMethod; TwoStageMethod (Phase
3b) decomposes them into two LLM calls.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from bot050.llm.provider import DocumentMeta, LLMProvider, ProgressCallback
    from bot050.llm.schemas import ExtractionResult
    from bot050.persistence.models import Entity, Scene


@runtime_checkable
class ExtractionMethod(Protocol):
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
    ) -> ExtractionResult: ...
