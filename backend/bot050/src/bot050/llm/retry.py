"""Transient-failure retry helper for LLM client network calls (T3.5).

Targets the BOT050 LLM clients (``glm_client``, ``mimo_client``,
``openai_responses_client``). The bot100 codebase has a similar helper at
``harness/resilience/retry.py``; this module is intentionally narrower —
single-purpose, sync + async, no provider-fallback baggage.

Semantics:
  - Retries up to ``max_attempts`` (default 3) total tries.
  - Backoff schedule: 1s, 2s, 4s (i.e. ``base_delay * exponential_base ** n``
    with a small jitter to avoid thundering-herd alignment across multi-
    user agent sessions). Mirrors the policy bot100 uses for non-stream.
  - Retryable errors:
      * :class:`bot050.llm.errors.LLMTimeoutError` — gateway timeout
      * :class:`bot050.llm.errors.LLMProviderDownError` — gateway 5xx /
        unreachable. We don't differentiate inside this class because the
        message already encodes the status code; if you need finer
        control, raise something the policy doesn't list.
      * ``httpx.ConnectError`` / ``httpx.ReadError`` / ``httpx.RemoteProtocolError``
        — transport-level interruption before/after handshake.
  - Non-retryable errors (auth, 4xx, runaway thinking, validator
    rejections) propagate immediately. Retrying those just wastes budget
    and amplifies the failure for the user.

The helpers do NOT wrap async generators — that would re-yield events on
retry and double-count tokens for downstream consumers. Clients that
need to retry an entire streaming exchange must instead split "setup
HTTP call" from "iterate stream" and only retry the setup phase.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import TypeVar

import httpx

from bot050.llm.errors import LLMProviderDownError, LLMTimeoutError

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_RETRYABLE: tuple[type[Exception], ...] = (
    LLMTimeoutError,
    LLMProviderDownError,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.RemoteProtocolError,
)


def _delay_for(attempt: int, *, base: float = 1.0, exponential: float = 2.0, cap: float = 30.0) -> float:
    """Backoff with light jitter. attempt is 0-indexed."""
    raw = base * (exponential ** attempt)
    raw = min(raw, cap)
    # 0-25% jitter so concurrent retries spread out.
    return raw + raw * random.uniform(0.0, 0.25)


def with_transient_retry(
    func: Callable[..., T],
    *,
    max_attempts: int = 3,
    retryable: tuple[type[Exception], ...] = _DEFAULT_RETRYABLE,
) -> Callable[..., T]:
    """Decorate a synchronous LLM-call coroutine with transient retries.

    Example:
        @with_transient_retry
        def post_to_gateway(...):
            ...

    Or imperatively:
        wrapped = with_transient_retry(post_to_gateway, max_attempts=5)
        result = wrapped(...)
    """

    def wrapped(*args: object, **kwargs: object) -> T:
        last: Exception | None = None
        for attempt in range(max_attempts):
            try:
                return func(*args, **kwargs)
            except retryable as exc:
                last = exc
                if attempt == max_attempts - 1:
                    logger.warning(
                        "llm retry exhausted: %s after %d attempts (%s)",
                        func.__name__,
                        max_attempts,
                        exc,
                    )
                    raise
                delay = _delay_for(attempt)
                logger.info(
                    "llm retry %d/%d for %s in %.2fs (%s)",
                    attempt + 1,
                    max_attempts,
                    func.__name__,
                    delay,
                    exc,
                )
                time.sleep(delay)
        # Unreachable; the `raise` in the loop covers the final attempt.
        raise last or RuntimeError("with_transient_retry: no attempts ran")

    return wrapped


def with_transient_retry_async(
    func: Callable[..., Awaitable[T]],
    *,
    max_attempts: int = 3,
    retryable: tuple[type[Exception], ...] = _DEFAULT_RETRYABLE,
) -> Callable[..., Awaitable[T]]:
    """Async variant. Wraps a coroutine that performs a single LLM call.

    Do NOT use on async generators — see the module docstring. If you
    need to retry an entire streaming exchange, refactor the client into
    a "setup" coroutine that opens the HTTP stream and a separate
    consumer that iterates it, then wrap only the setup.
    """

    async def wrapped(*args: object, **kwargs: object) -> T:
        last: Exception | None = None
        for attempt in range(max_attempts):
            try:
                return await func(*args, **kwargs)
            except retryable as exc:
                last = exc
                if attempt == max_attempts - 1:
                    logger.warning(
                        "llm retry exhausted (async): %s after %d attempts (%s)",
                        func.__name__,
                        max_attempts,
                        exc,
                    )
                    raise
                delay = _delay_for(attempt)
                logger.info(
                    "llm retry %d/%d for %s in %.2fs (%s)",
                    attempt + 1,
                    max_attempts,
                    func.__name__,
                    delay,
                    exc,
                )
                await asyncio.sleep(delay)
        raise last or RuntimeError("with_transient_retry_async: no attempts ran")

    return wrapped


E = TypeVar("E")


async def async_iter_with_transient_retry(
    factory: Callable[[], AsyncIterator[E]],
    *,
    max_attempts: int = 3,
    retryable: tuple[type[Exception], ...] = _DEFAULT_RETRYABLE,
    label: str = "stream",
) -> AsyncIterator[E]:
    """Retry an async generator factory only before the first yield (T4.9).

    Streaming LLM clients (GLM, MiMo) open an SSE connection and yield
    deltas. If the gateway fails during handshake or before any chunk
    arrives, we can safely restart. After the first event is yielded,
    retry would duplicate partial output — so mid-stream failures
    propagate immediately.
    """
    last: Exception | None = None
    for attempt in range(max_attempts):
        yielded_any = False
        try:
            async for item in factory():
                yielded_any = True
                yield item
            return
        except retryable as exc:
            last = exc
            if yielded_any or attempt == max_attempts - 1:
                logger.warning(
                    "llm stream retry exhausted: %s after %d attempts (%s)",
                    label,
                    max_attempts,
                    exc,
                )
                raise
            delay = _delay_for(attempt)
            logger.info(
                "llm stream retry %d/%d for %s in %.2fs (%s)",
                attempt + 1,
                max_attempts,
                label,
                delay,
                exc,
            )
            await asyncio.sleep(delay)
    raise last or RuntimeError("async_iter_with_transient_retry: no attempts ran")


__all__ = [
    "async_iter_with_transient_retry",
    "with_transient_retry",
    "with_transient_retry_async",
]
