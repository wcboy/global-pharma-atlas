"""SinglePassMethod — the existing one-shot extraction behaviour.

This is a transparent wrapper around `provider.extract_from_chunk` so
Phase 3c can swap `provider.extract_from_chunk(...)` for
`method.extract(provider=..., ...)` at the IngestionService call site
without changing observable behaviour. Default for the
`extraction_method` setting.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.llm.schemas import ExtractionResult

if TYPE_CHECKING:
    from bot050.llm.provider import DocumentMeta, LLMProvider, ProgressCallback
    from bot050.persistence.models import Entity, Scene


class SinglePassMethod:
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
        result = await provider.extract_from_chunk(
            chunk_text=chunk_text,
            chunk_index=chunk_index,
            chunk_offset=chunk_offset,
            existing_entities=existing_entities,
            scene=scene,
            document_meta=document_meta,
            target_schema=ExtractionResult,
            progress_cb=progress_cb,
        )
        assert isinstance(result, ExtractionResult)
        return result
