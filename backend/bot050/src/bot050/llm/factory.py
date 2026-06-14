"""Settings → LLMProvider wiring."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.llm.errors import LLMProviderDownError
from bot050.llm.providers.glm import GLMProvider

if TYPE_CHECKING:
    from bot050.config import Settings
    from bot050.llm.provider import LLMProvider


_GLM_DEFAULT_MODEL = "GLM-5.1"
_CLAUDE_DEFAULT_MODEL = "claude-opus-4-7"


def get_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "glm":
        if not settings.llm_base_url:
            raise LLMProviderDownError(
                "BOT050_LLM_BASE_URL is required for the GLM provider; set it in .env"
            )
        if not settings.llm_api_key:
            raise LLMProviderDownError(
                "BOT050_LLM_API_KEY is required for the GLM provider; set it in .env"
            )
        return GLMProvider(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model or _GLM_DEFAULT_MODEL,
            timeout_seconds=settings.llm_timeout_seconds,
            supports_tool_use=True,
            disable_thinking=settings.glm_disable_thinking,
            max_thinking_chars=settings.glm_max_thinking_chars,
        )
    if settings.llm_provider in {"claude", "anthropic"}:
        base_url = settings.anthropic_base_url or settings.llm_base_url
        api_key = settings.anthropic_auth_token or settings.llm_api_key
        if not base_url:
            raise LLMProviderDownError(
                "ANTHROPIC_BASE_URL or BOT050_LLM_BASE_URL is required for the Claude provider"
            )
        if not api_key:
            raise LLMProviderDownError(
                "ANTHROPIC_AUTH_TOKEN or BOT050_LLM_API_KEY is required for the Claude provider"
            )
        return GLMProvider(
            base_url=base_url,
            api_key=api_key,
            model=settings.llm_model or _CLAUDE_DEFAULT_MODEL,
            timeout_seconds=settings.llm_timeout_seconds,
            supports_tool_use=True,
            disable_thinking=False,
            max_thinking_chars=0,
        )
    raise LLMProviderDownError(
        f"unknown LLM provider {settings.llm_provider!r}; supported: 'glm', 'claude'"
    )
