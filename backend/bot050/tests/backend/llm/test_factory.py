from __future__ import annotations

import pytest

from bot050.config import Settings
from bot050.llm.errors import LLMProviderDownError
from bot050.llm.factory import get_llm_provider
from bot050.llm.providers.glm import GLMProvider


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "llm_provider": "glm",
        "llm_base_url": "https://gateway.example",
        "llm_api_key": "sk-test",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_factory_returns_glm_provider_when_provider_is_glm() -> None:
    p = get_llm_provider(_settings())
    assert isinstance(p, GLMProvider)
    assert p.supports_tool_use is True


def test_factory_returns_claude_provider_with_opus_model() -> None:
    p = get_llm_provider(
        _settings(
            llm_provider="claude",
            llm_model="claude-opus-4-7",
            anthropic_base_url="https://anthropic.example",
            anthropic_auth_token="sk-test",
        )
    )
    assert isinstance(p, GLMProvider)
    assert p.supports_tool_use is True
    assert p._model == "claude-opus-4-7"  # noqa: SLF001
    assert p._base_url == "https://anthropic.example"  # noqa: SLF001
    assert p._disable_thinking is False  # noqa: SLF001


def test_factory_raises_when_base_url_missing() -> None:
    with pytest.raises(LLMProviderDownError, match="BOT050_LLM_BASE_URL"):
        get_llm_provider(_settings(llm_base_url=None))


def test_factory_raises_when_api_key_missing() -> None:
    with pytest.raises(LLMProviderDownError, match="BOT050_LLM_API_KEY"):
        get_llm_provider(_settings(llm_api_key=None))


def test_factory_raises_for_unknown_provider() -> None:
    with pytest.raises(LLMProviderDownError, match="unknown LLM provider"):
        get_llm_provider(_settings(llm_provider="ghost"))


def test_public_api_exports_match_expectations() -> None:
    from bot050 import llm

    assert hasattr(llm, "LLMProvider")
    assert hasattr(llm, "ExtractionResult")
    assert hasattr(llm, "SceneGenerationConstraints")
    assert hasattr(llm, "get_llm_provider")
    assert hasattr(llm, "LLMError")
