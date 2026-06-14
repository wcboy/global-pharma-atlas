"""Tests for bot050.config.Settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest


def test_settings_default_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings applies sensible defaults when env vars are absent."""
    # Clear any pre-existing env to test pure defaults
    for key in [
        "BOT050_DB_PATH",
        "BOT050_LLM_PROVIDER",
        "BOT050_LLM_MODEL",
        "BOT050_LLM_BASE_URL",
        "BOT050_LLM_API_KEY",
        "BOT050_AGENT_PROVIDER",
        "BOT050_AGENT_MODEL",
        "BOT050_OPENAI_BASE_URL",
        "BOT050_OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_API_KEY",
        "BOT050_ANTHROPIC_BASE_URL",
        "BOT050_ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_AUTH_TOKEN",
        "BOT050_HTTP_PORT",
    ]:
        monkeypatch.delenv(key, raising=False)

    from bot050.config import Settings  # imported inside test so monkeypatch wins

    s = Settings(_env_file=None)
    assert s.db_path == "./data/graph.duckdb"
    assert s.llm_provider == "glm"
    assert s.http_port == 8050


def test_settings_overrides_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings reads BOT050_-prefixed env vars."""
    monkeypatch.setenv("BOT050_DB_PATH", "/tmp/test.duckdb")
    monkeypatch.setenv("BOT050_LLM_PROVIDER", "claude")
    monkeypatch.setenv("BOT050_HTTP_PORT", "9000")

    from bot050.config import Settings

    s = Settings(_env_file=None)
    assert s.db_path == "/tmp/test.duckdb"
    assert s.llm_provider == "claude"
    assert s.http_port == 9000


def test_settings_reads_anthropic_aliases(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings accepts the env names used by Anthropic-compatible tooling."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://anthropic.example")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "sk-test")
    monkeypatch.setenv("BOT050_LLM_MODEL", "claude-opus-4-7")

    from bot050.config import Settings

    s = Settings(_env_file=None)
    assert s.anthropic_base_url == "https://anthropic.example"
    assert s.anthropic_auth_token == "sk-test"
    assert s.llm_model == "claude-opus-4-7"


def test_settings_reads_openai_agent_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT050_AGENT_PROVIDER", "openai")
    monkeypatch.setenv("BOT050_AGENT_MODEL", "gpt-5.5")
    monkeypatch.setenv("BOT050_OPENAI_BASE_URL", "https://openai.example/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("BOT050_OPENAI_REASONING_EFFORT", "xhigh")

    from bot050.config import Settings

    s = Settings(_env_file=None)
    assert s.agent_provider == "openai"
    assert s.agent_model == "gpt-5.5"
    assert s.openai_base_url == "https://openai.example/v1"
    assert s.openai_api_key == "sk-test"
    assert s.openai_reasoning_effort == "xhigh"
    assert s.openai_disable_response_storage is True


def test_settings_llm_max_concurrency_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings defaults llm_max_concurrency to 5 (per spec §3.3)."""
    monkeypatch.delenv("BOT050_LLM_MAX_CONCURRENCY", raising=False)

    from bot050.config import Settings

    s = Settings(_env_file=None)
    assert s.llm_max_concurrency == 5
