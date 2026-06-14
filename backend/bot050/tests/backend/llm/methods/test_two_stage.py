"""Phase 3b — TwoStageMethod tests.

Two-stage extraction first asks the provider for entities only, then asks
again for relations/groups/issues constrained to those entity labels.
The orchestration logic (composing into one ExtractionResult, passing
known_entities through) lives in TwoStageMethod; the prompt construction
and cross-ref validation live in the provider.

Cross-ref violations (stage-2 output references a label NOT in stage-1
output) are the provider's responsibility — these tests use a recording
provider so we can verify orchestration without spinning HTTP.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from bot050.llm.errors import LLMOutputError
from bot050.llm.methods import TwoStageMethod
from bot050.llm.provider import DocumentMeta
from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractedGroup,
    ExtractedIssue,
    ExtractedRelation,
    ExtractionResult,
)

if TYPE_CHECKING:
    pass


def _entity(label: str, actor_type: str = "government") -> ExtractedEntity:
    return ExtractedEntity(
        label=label,
        actor_type=actor_type,
        description_short=f"{label} desc",
        aliases=[],
        attributes={},
        alignment=AlignmentHint(suggested_match_id=None, confidence=1.0, reasoning="t"),
    )


def _relation(src: str, dst: str, label: str = "rel") -> ExtractedRelation:
    return ExtractedRelation(
        src_label=src,
        dst_label=dst,
        label=label,
        interaction_type="policy_flow",
        direction="directed",
        description_short=f"{src}→{dst}",
        description_detailed=f"detailed for {src}→{dst}, sufficient length to clear schema constraints.",
        attributes={},
        alignment=AlignmentHint(suggested_match_id=None, confidence=1.0, reasoning="t"),
    )


class _RecordingProvider:
    """Mock provider with both two-stage methods. Records calls so tests
    can verify the orchestration."""

    def __init__(
        self,
        *,
        entities_result: ExtractionResult,
        relations_result: ExtractionResult,
        relations_error: BaseException | None = None,
    ) -> None:
        self._entities_result = entities_result
        self._relations_result = relations_result
        self._relations_error = relations_error
        self.entities_calls: list[dict[str, Any]] = []
        self.relations_calls: list[dict[str, Any]] = []

    @property
    def supports_tool_use(self) -> bool:
        return True

    async def extract_entities_only(self, **kwargs: Any) -> ExtractionResult:
        self.entities_calls.append(kwargs)
        return self._entities_result

    async def extract_relations_given_entities(self, **kwargs: Any) -> ExtractionResult:
        self.relations_calls.append(kwargs)
        if self._relations_error is not None:
            raise self._relations_error
        return self._relations_result

    async def extract_from_chunk(self, **kwargs: Any) -> ExtractionResult:
        raise NotImplementedError("two-stage path should not invoke single-pass")

    async def generate_initial_scene(self, **kwargs: Any) -> ExtractionResult:
        raise NotImplementedError


@pytest.fixture
def scene() -> Any:
    s = MagicMock()
    s.name = "test_scene"
    s.description = "test description"
    return s


@pytest.mark.asyncio
async def test_two_stage_invokes_both_stages_in_order(scene: Any) -> None:
    stage1 = ExtractionResult(entities=[_entity("国家医保局")])
    stage2 = ExtractionResult(
        relations=[_relation("国家医保局", "国家医保局")],  # self-loop fine for mock
    )
    provider = _RecordingProvider(entities_result=stage1, relations_result=stage2)

    method = TwoStageMethod()
    result = await method.extract(
        provider=provider,  # type: ignore[arg-type]
        chunk_text="片段",
        chunk_index=0,
        chunk_offset=(0, 100),
        existing_entities=[],
        scene=scene,
        document_meta=DocumentMeta(document_id="d"),
    )

    assert len(provider.entities_calls) == 1
    assert len(provider.relations_calls) == 1
    assert isinstance(result, ExtractionResult)


@pytest.mark.asyncio
async def test_two_stage_passes_known_entities_to_stage2(scene: Any) -> None:
    """Stage 2 must receive stage 1's entities as `known_entities` kwarg."""
    e1 = _entity("国家医保局")
    e2 = _entity("省级医保部门")
    stage1 = ExtractionResult(entities=[e1, e2])
    stage2 = ExtractionResult(relations=[_relation("国家医保局", "省级医保部门")])
    provider = _RecordingProvider(entities_result=stage1, relations_result=stage2)

    method = TwoStageMethod()
    await method.extract(
        provider=provider,  # type: ignore[arg-type]
        chunk_text="片段",
        chunk_index=0,
        chunk_offset=(0, 100),
        existing_entities=[],
        scene=scene,
        document_meta=DocumentMeta(document_id="d"),
    )

    stage2_kwargs = provider.relations_calls[0]
    assert "known_entities" in stage2_kwargs
    known = stage2_kwargs["known_entities"]
    assert [e.label for e in known] == ["国家医保局", "省级医保部门"]


@pytest.mark.asyncio
async def test_two_stage_combines_outputs(scene: Any) -> None:
    """Final ExtractionResult merges stage1.entities + stage2 fields."""
    stage1 = ExtractionResult(entities=[_entity("a"), _entity("b")])
    stage2 = ExtractionResult(
        relations=[_relation("a", "b")],
        groups=[
            ExtractedGroup(
                label="g1",
                semantic_type="institutional",
                member_labels=["a", "b"],
                description="grp desc",
                alignment=AlignmentHint(
                    suggested_match_id=None, confidence=1.0, reasoning="t"
                ),
            )
        ],
        issues=[
            ExtractedIssue(
                label="i1",
                severity="medium",
                status="open",
                description="issue description, sufficient length.",
                anchored_entity_labels=["a"],
                anchored_relation_labels=[],
                resolution_notes=None,
            )
        ],
    )
    provider = _RecordingProvider(entities_result=stage1, relations_result=stage2)

    method = TwoStageMethod()
    result = await method.extract(
        provider=provider,  # type: ignore[arg-type]
        chunk_text="x",
        chunk_index=0,
        chunk_offset=(0, 1),
        existing_entities=[],
        scene=scene,
        document_meta=DocumentMeta(document_id="d"),
    )

    assert len(result.entities) == 2
    assert {e.label for e in result.entities} == {"a", "b"}
    assert len(result.relations) == 1
    assert len(result.groups) == 1
    assert len(result.issues) == 1


@pytest.mark.asyncio
async def test_two_stage_propagates_provider_errors(scene: Any) -> None:
    """If the provider raises (e.g. cross-ref validation failure on stage 2),
    the method propagates without swallowing."""
    stage1 = ExtractionResult(entities=[_entity("known")])
    boom = LLMOutputError(
        "unknown labels in stage-2 output: {'unknown_src'}",
        attempts=1,
        last_raw="",
    )
    provider = _RecordingProvider(
        entities_result=stage1,
        relations_result=ExtractionResult(),  # unused
        relations_error=boom,
    )

    method = TwoStageMethod()
    with pytest.raises(LLMOutputError, match="unknown labels"):
        await method.extract(
            provider=provider,  # type: ignore[arg-type]
            chunk_text="片段",
            chunk_index=0,
            chunk_offset=(0, 1),
            existing_entities=[],
            scene=scene,
            document_meta=DocumentMeta(document_id="d"),
        )

    # Stage 1 ran exactly once; stage 2 once before exploding
    assert len(provider.entities_calls) == 1
    assert len(provider.relations_calls) == 1
