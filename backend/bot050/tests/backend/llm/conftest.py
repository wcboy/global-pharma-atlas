"""Golden-fixture harness for LLM provider tests.

Each fixture file is a JSON array of Anthropic Messages API responses,
returned in order — one per HTTP call. This lets tests scripted as
"call -> fail validation -> retry -> succeed" use a single fixture file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

_FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> list[dict[str, Any]]:
    p = _FIXTURES / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture
def golden_transport() -> Callable[[str], httpx.MockTransport]:
    """Return a factory that, given a fixture name, yields a MockTransport
    replaying the recorded responses in order."""

    def _factory(name: str) -> httpx.MockTransport:
        responses: Iterable[dict[str, Any]] = _load(name)
        it = iter(responses)

        def handler(req: httpx.Request) -> httpx.Response:
            try:
                next_resp = next(it)
            except StopIteration as e:
                raise AssertionError(
                    f"golden fixture {name!r} exhausted; "
                    "provider made more HTTP calls than recorded"
                ) from e
            status = next_resp.get("_status", 200)
            body = next_resp.get("body")
            return httpx.Response(status, json=body)

        return httpx.MockTransport(handler)

    return _factory
