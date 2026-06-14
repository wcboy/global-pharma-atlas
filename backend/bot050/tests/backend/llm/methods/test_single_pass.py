"""Phase 3a — SinglePassMethod must be a transparent wrapper around
`provider.extract_from_chunk`.

This test pins the existing one-shot behaviour: the method must pass
every kwarg straight through and return the provider's ExtractionResult
unchanged. This is what makes Phase 3a a no-op refactor for the default
path — Phase 3c can then swap in `method.extract(...)` at the call site
without changing observable behaviour.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from bot050.llm.methods import SinglePassMethod
from bot050.llm.provider import DocumentMeta
from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractionResult,
)

if TYPE_CHECKING:
    pass


class _RecordingProvider:
    """Captures kwargs to extract_from_chunk + returns a canned result."""

    def __init__(self, result: ExtractionResult) -> None:
        self._result = result
        self.calls: list[dict[str, Any]] = []

    @property
    def supports_tool_use(self) -> bool:
        return True

    async def extract_from_chunk(self, **kwargs: Any) -> ExtractionResult:
        self.calls.append(kwargs)
        return self._result

    async def generate_initial_scene(self, **kwargs: Any) -> ExtractionResult:
        raise NotImplementedError


def _canned_result() -> ExtractionResult:
    return ExtractionResult(
        entities=[
            ExtractedEntity(
                label="国家医保局",
                actor_type="government",
                description_short="国家级医保监管部门",
                aliases=["医保局"],
                attributes={},
                alignment=AlignmentHint(
                    suggested_match_id=None, confidence=1.0, reasoning="test"
                ),
            )
        ]
    )


@pytest.mark.asyncio
async def test_single_pass_delegates_to_provider() -> None:
    canned = _canned_result()
    provider = _RecordingProvider(canned)
    method = SinglePassMethod()

    scene = MagicMock()
    scene.name = "test_scene"
    scene.description = "test scene description"

    result = await method.extract(
        provider=provider,  # type: ignore[arg-type]
        chunk_text="某段政策文本",
        chunk_index=2,
        chunk_offset=(100, 200),
        existing_entities=[],
        scene=scene,
        document_meta=DocumentMeta(document_id="doc1", title="政策汇编"),
        progress_cb=None,
    )

    # Result is the provider's output, unwrapped to ExtractionResult
    assert isinstance(result, ExtractionResult)
    assert len(result.entities) == 1
    assert result.entities[0].label == "国家医保局"

    # Exactly one underlying provider call, with all kwargs forwarded
    assert len(provider.calls) == 1
    call = provider.calls[0]
    assert call["chunk_text"] == "某段政策文本"
    assert call["chunk_index"] == 2
    assert call["chunk_offset"] == (100, 200)
    assert call["existing_entities"] == []
    assert call["scene"] is scene
    assert call["document_meta"].document_id == "doc1"
    assert call["target_schema"] is ExtractionResult
    assert call["progress_cb"] is None


@pytest.mark.asyncio
async def test_single_pass_returns_extraction_result() -> None:
    """Method contract: always returns an ExtractionResult, even if
    provider returns a BaseModel subclass."""
    method = SinglePassMethod()
    provider = _RecordingProvider(ExtractionResult())  # empty result

    scene = MagicMock()
    scene.name = "s"
    scene.description = ""
    result = await method.extract(
        provider=provider,  # type: ignore[arg-type]
        chunk_text="",
        chunk_index=0,
        chunk_offset=(0, 0),
        existing_entities=[],
        scene=scene,
        document_meta=DocumentMeta(document_id="d"),
    )
    assert isinstance(result, ExtractionResult)
