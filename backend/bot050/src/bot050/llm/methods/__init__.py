"""Extraction-method registry — Settings → ExtractionMethod wiring.

`get_extraction_method` mirrors `get_llm_provider` but for the
"how to coax" axis. Default is SinglePassMethod (existing behaviour);
two_stage will land in Phase 3b.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.llm.errors import LLMProviderDownError
from bot050.llm.methods.base import ExtractionMethod
from bot050.llm.methods.single_pass import SinglePassMethod
from bot050.llm.methods.two_stage import TwoStageMethod

if TYPE_CHECKING:
    from bot050.config import Settings


def get_extraction_method(settings: Settings) -> ExtractionMethod:
    name = getattr(settings, "extraction_method", "single_pass")
    if name == "single_pass":
        return SinglePassMethod()
    if name == "two_stage":
        return TwoStageMethod()
    raise LLMProviderDownError(
        f"unknown extraction_method {name!r}; supported: 'single_pass', 'two_stage'"
    )


__all__ = [
    "ExtractionMethod",
    "SinglePassMethod",
    "TwoStageMethod",
    "get_extraction_method",
]
