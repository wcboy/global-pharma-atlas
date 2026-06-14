"""LLM-domain exception hierarchy.

Mapped to HTTP envelopes by the API layer (api/errors.py adds 503/504
classes that wrap these for FastAPI exception handlers).
"""

from __future__ import annotations


class LLMError(Exception):
    """Base for all LLM-domain failures."""


class LLMOutputError(LLMError):
    """LLM produced output that could not be parsed/validated after all retries."""

    def __init__(self, message: str, *, attempts: int, last_raw: str) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.last_raw = last_raw


class LLMTimeoutError(LLMError):
    """LLM call exceeded the configured timeout."""

    def __init__(self, message: str, *, seconds: int) -> None:
        super().__init__(message)
        self.seconds = seconds


class LLMProviderDownError(LLMError):
    """Provider gateway returned 5xx, was unreachable, or auth failed."""


class LLMThinkingRunawayError(LLMError):
    """Extended thinking exceeded the configured char budget without ever
    opening a tool_use block.

    Sibling of (not subclass of) LLMOutputError so the dual-track retry
    loop does NOT catch it — retrying with the same prompt would just
    burn another budget on the same wandering CoT. Surfaced directly to
    the route handler, which lets the user see "请缩窄 prompt" and edit.
    """

    def __init__(self, message: str, *, thinking_chars: int, limit: int) -> None:
        super().__init__(message)
        self.thinking_chars = thinking_chars
        self.limit = limit
