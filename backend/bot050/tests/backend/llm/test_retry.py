"""Tests for the BOT050 LLM transient-retry helper (T3.5)."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from bot050.llm.errors import LLMOutputError, LLMProviderDownError, LLMTimeoutError
from bot050.llm.retry import (
    async_iter_with_transient_retry,
    with_transient_retry,
    with_transient_retry_async,
)


# ── synchronous variant ──────────────────────────────────────────────────────


def test_sync_returns_first_success():
    calls = {"n": 0}

    def f():
        calls["n"] += 1
        return "ok"

    wrapped = with_transient_retry(f, max_attempts=5)
    assert wrapped() == "ok"
    assert calls["n"] == 1


def test_sync_retries_until_success(monkeypatch):
    # No-op sleep so the test doesn't actually wait on backoff.
    monkeypatch.setattr("bot050.llm.retry.time.sleep", lambda _s: None)
    attempts = {"n": 0}

    def f():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise LLMProviderDownError(f"gateway 503 (attempt {attempts['n']})")
        return "recovered"

    wrapped = with_transient_retry(f, max_attempts=5)
    assert wrapped() == "recovered"
    assert attempts["n"] == 3


def test_sync_exhausts_then_propagates(monkeypatch):
    monkeypatch.setattr("bot050.llm.retry.time.sleep", lambda _s: None)

    def f():
        raise LLMTimeoutError("gateway timed out", seconds=10)

    wrapped = with_transient_retry(f, max_attempts=3)
    with pytest.raises(LLMTimeoutError):
        wrapped()


def test_sync_non_retryable_propagates_immediately():
    attempts = {"n": 0}

    def f():
        attempts["n"] += 1
        # Auth errors are LLMOutputError-style — not in the retryable list.
        raise LLMOutputError("bad output", attempts=1, last_raw="x")

    wrapped = with_transient_retry(f, max_attempts=5)
    with pytest.raises(LLMOutputError):
        wrapped()
    # Critical contract: exactly ONE attempt was made.
    assert attempts["n"] == 1


# ── async variant ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_async_returns_first_success():
    async def f():
        return "ok"

    wrapped = with_transient_retry_async(f, max_attempts=5)
    assert await wrapped() == "ok"


@pytest.mark.asyncio
async def test_async_retries_then_succeeds(monkeypatch):
    # Patch asyncio.sleep so the test is fast and deterministic.
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    monkeypatch.setattr("bot050.llm.retry.asyncio.sleep", fake_sleep)
    state = {"n": 0}

    async def f():
        state["n"] += 1
        if state["n"] < 2:
            raise httpx.ConnectError("dial tcp: connection refused")
        return "recovered"

    wrapped = with_transient_retry_async(f, max_attempts=3)
    assert await wrapped() == "recovered"
    assert state["n"] == 2
    # One sleep happened between attempt 1 and 2 (no sleep before the
    # first attempt, no sleep after the last successful attempt).
    assert len(sleeps) == 1
    assert sleeps[0] > 0  # delay is positive (1s base * jitter)


@pytest.mark.asyncio
async def test_async_exhausts_and_raises_last(monkeypatch):
    async def fake_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr("bot050.llm.retry.asyncio.sleep", fake_sleep)

    async def f():
        raise httpx.ReadError("server hung up")

    wrapped = with_transient_retry_async(f, max_attempts=3)
    with pytest.raises(httpx.ReadError):
        await wrapped()


@pytest.mark.asyncio
async def test_async_does_not_retry_4xx_disguised_as_provider_down(monkeypatch):
    """Auth errors that surface as LLMOutputError must not be retried.

    Operators occasionally raise output-validator failures from the same
    code path that raises gateway 5xx; we use exception class to draw
    the line, not error message contents. Verify the helper doesn't
    cross the line.
    """
    monkeypatch.setattr("bot050.llm.retry.asyncio.sleep", lambda _s: None)
    attempts = {"n": 0}

    async def f():
        attempts["n"] += 1
        raise LLMOutputError("not retryable", attempts=1, last_raw="")

    wrapped = with_transient_retry_async(f, max_attempts=3)
    with pytest.raises(LLMOutputError):
        await wrapped()
    assert attempts["n"] == 1


def test_default_delay_grows_with_attempt():
    """Sanity check: the backoff schedule is monotonically increasing
    (modulo jitter) so the retry loop doesn't hammer the gateway.
    """
    from bot050.llm.retry import _delay_for

    # We can't assert exact values (jitter), but the floor of each
    # successive attempt should be >= the floor of the previous.
    d0 = _delay_for(0, base=1.0, exponential=2.0, cap=30.0)
    d1 = _delay_for(1, base=1.0, exponential=2.0, cap=30.0)
    d2 = _delay_for(2, base=1.0, exponential=2.0, cap=30.0)
    assert 1.0 <= d0 <= 1.25
    assert 2.0 <= d1 <= 2.5
    assert 4.0 <= d2 <= 5.0
    # And the cap kicks in:
    big = _delay_for(20, base=1.0, exponential=2.0, cap=30.0)
    assert 30.0 <= big <= 37.5


# ── async stream variant (T4.9) ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_stream_retries_before_first_yield(monkeypatch):
    async def fake_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr("bot050.llm.retry.asyncio.sleep", fake_sleep)
    attempts = {"n": 0}

    async def factory():
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise LLMProviderDownError("gateway 503")
            yield  # pragma: no cover
        yield "event-a"
        yield "event-b"

    out: list[str] = []
    async for item in async_iter_with_transient_retry(factory, max_attempts=3):
        out.append(item)
    assert out == ["event-a", "event-b"]
    assert attempts["n"] == 2


@pytest.mark.asyncio
async def test_stream_does_not_retry_after_first_yield(monkeypatch):
    async def fake_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr("bot050.llm.retry.asyncio.sleep", fake_sleep)
    attempts = {"n": 0}

    async def factory():
        attempts["n"] += 1
        yield "partial"
        raise LLMProviderDownError("mid-stream 503")

    out: list[str] = []
    with pytest.raises(LLMProviderDownError):
        async for item in async_iter_with_transient_retry(factory, max_attempts=5):
            out.append(item)
    assert out == ["partial"]
    assert attempts["n"] == 1
