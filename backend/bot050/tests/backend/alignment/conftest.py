"""Fixtures for alignment e2e tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.fixture
def happy_glm_provider():  # noqa: ANN201
    """Build a GLMProvider whose AsyncClient replays the recorded GLM-5.1 envelope.

    The fixture file was recorded in Plan 05 B-calibration — a real
    Anthropic-format response to a 商保支付 scene-init request.
    """
    import httpx

    from bot050.llm.providers.glm import GLMProvider

    fixture = (
        Path(__file__).parent.parent / "llm" / "fixtures" / "glm_scene_init_tool_use_happy.json"
    )
    payloads = json.loads(fixture.read_text(encoding="utf-8"))

    iterator = iter(payloads)

    def handler(request: httpx.Request) -> httpx.Response:
        next_payload = next(iterator)
        return httpx.Response(
            status_code=next_payload["_status"],
            json=next_payload["body"],
        )

    transport = httpx.MockTransport(handler)
    return GLMProvider(
        base_url="https://example.test",
        api_key="test-key",
        timeout_seconds=60,
        _transport=transport,
    )


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """An empty initialized DuckDB."""
    from bot050.persistence.migrations import migrate

    p = tmp_path / "alignment-e2e.duckdb"
    migrate(p)
    return p
