"""Public API of the LLM module.

Routes/services should import only from `bot050.llm`, not deeper modules,
so the internal layout can evolve without external churn.
"""

from bot050.llm.errors import (
    LLMError,
    LLMOutputError,
    LLMProviderDownError,
    LLMTimeoutError,
)
from bot050.llm.factory import get_llm_provider
from bot050.llm.provider import DocumentMeta, LLMProvider
from bot050.llm.schemas import (
    AlignmentHint,
    ChunkMeta,
    ExtractedEntity,
    ExtractedGroup,
    ExtractedRelation,
    ExtractionResult,
    SceneGenerationConstraints,
)

__all__ = [
    "AlignmentHint",
    "ChunkMeta",
    "DocumentMeta",
    "ExtractedEntity",
    "ExtractedGroup",
    "ExtractedRelation",
    "ExtractionResult",
    "LLMError",
    "LLMOutputError",
    "LLMProvider",
    "LLMProviderDownError",
    "LLMTimeoutError",
    "SceneGenerationConstraints",
    "get_llm_provider",
]
