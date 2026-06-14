from __future__ import annotations

import pytest

from bot050.llm.errors import (
    LLMError,
    LLMOutputError,
    LLMProviderDownError,
    LLMTimeoutError,
)


def test_llm_error_is_base_class() -> None:
    assert issubclass(LLMOutputError, LLMError)
    assert issubclass(LLMTimeoutError, LLMError)
    assert issubclass(LLMProviderDownError, LLMError)


def test_llm_output_error_carries_attempts_and_last_raw() -> None:
    e = LLMOutputError(
        "could not parse JSON after retries",
        attempts=3,
        last_raw="{ broken",
    )
    assert e.attempts == 3
    assert e.last_raw == "{ broken"
    assert "JSON" in str(e)


def test_llm_timeout_error_carries_seconds() -> None:
    e = LLMTimeoutError("timeout", seconds=60)
    assert e.seconds == 60


def test_llm_error_can_be_raised_and_caught() -> None:
    with pytest.raises(LLMError):
        raise LLMOutputError("bad", attempts=1, last_raw="")
