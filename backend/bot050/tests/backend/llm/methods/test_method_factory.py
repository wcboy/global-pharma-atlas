"""Phase 3a — extraction method factory tests.

`get_extraction_method(settings)` returns the strategy that wraps a
provider's chunk-level call. SinglePassMethod is the existing one-shot
behaviour and the default. TwoStageMethod is added in Phase 3b.

Settings.extraction_method is a new field (default "single_pass"); the
factory dispatches on it. Unknown values raise LLMProviderDownError.
"""

from __future__ import annotations

import pytest

from bot050.config import Settings
from bot050.llm.errors import LLMProviderDownError
from bot050.llm.methods import (
    ExtractionMethod,
    SinglePassMethod,
    TwoStageMethod,
    get_extraction_method,
)


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "llm_provider": "glm",
        "llm_base_url": "https://gateway.example",
        "llm_api_key": "sk-test",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_factory_default_returns_single_pass() -> None:
    method = get_extraction_method(_settings())
    assert isinstance(method, SinglePassMethod)


def test_factory_single_pass_explicit() -> None:
    method = get_extraction_method(_settings(extraction_method="single_pass"))
    assert isinstance(method, SinglePassMethod)


def test_factory_two_stage_loadable() -> None:
    method = get_extraction_method(_settings(extraction_method="two_stage"))
    assert isinstance(method, TwoStageMethod)


def test_factory_unknown_method_raises() -> None:
    with pytest.raises(LLMProviderDownError, match="unknown extraction_method"):
        get_extraction_method(_settings(extraction_method="bogus"))


def test_methods_module_public_api() -> None:
    from bot050.llm import methods

    assert hasattr(methods, "ExtractionMethod")
    assert hasattr(methods, "SinglePassMethod")
    assert hasattr(methods, "TwoStageMethod")
    assert hasattr(methods, "get_extraction_method")


def test_extraction_method_protocol_runtime_checkable() -> None:
    method: ExtractionMethod = SinglePassMethod()
    assert callable(method.extract)
