"""Contract tests for the LLMProvider ABC.

We verify the abstract surface exists and that concrete subclasses must
implement all required methods. Concrete provider behavior is tested in
test_glm_provider.py.
"""

from __future__ import annotations

import inspect

import pytest

from bot050.llm.provider import LLMProvider
from bot050.llm.schemas import ExtractionResult, SceneGenerationConstraints


def test_provider_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        LLMProvider()  # type: ignore[abstract]


def test_provider_declares_async_methods() -> None:
    assert inspect.iscoroutinefunction(LLMProvider.generate_initial_scene)
    assert inspect.iscoroutinefunction(LLMProvider.extract_from_chunk)
    # Phase 3 — two-stage extraction
    assert inspect.iscoroutinefunction(LLMProvider.extract_entities_only)
    assert inspect.iscoroutinefunction(LLMProvider.extract_relations_given_entities)


def test_provider_declares_supports_tool_use_property() -> None:
    assert isinstance(LLMProvider.supports_tool_use, property)


def test_partial_implementation_still_abstract() -> None:
    class HalfBaked(LLMProvider):
        @property
        def supports_tool_use(self) -> bool:
            return True

        async def generate_initial_scene(  # type: ignore[override]
            self, *, scene_name, scene_description, existing_entities, constraints
        ) -> ExtractionResult:
            return ExtractionResult()

    with pytest.raises(TypeError):
        HalfBaked()  # type: ignore[abstract]


def test_full_implementation_can_be_instantiated() -> None:
    class Full(LLMProvider):
        @property
        def supports_tool_use(self) -> bool:
            return True

        async def generate_initial_scene(
            self,
            *,
            scene_name: str,
            scene_description: str,
            existing_entities,
            constraints: SceneGenerationConstraints,
        ) -> ExtractionResult:
            return ExtractionResult()

        async def extract_from_chunk(
            self,
            *,
            chunk_text,
            chunk_index,
            chunk_offset,
            existing_entities,
            scene,
            document_meta,
            target_schema=ExtractionResult,
        ):
            return ExtractionResult()

        async def extract_entities_only(
            self,
            *,
            chunk_text,
            chunk_index,
            chunk_offset,
            existing_entities,
            scene,
            document_meta,
            progress_cb=None,
        ) -> ExtractionResult:
            return ExtractionResult()

        async def extract_relations_given_entities(
            self,
            *,
            chunk_text,
            chunk_index,
            chunk_offset,
            existing_entities,
            known_entities,
            scene,
            document_meta,
            progress_cb=None,
        ) -> ExtractionResult:
            return ExtractionResult()

    Full()
