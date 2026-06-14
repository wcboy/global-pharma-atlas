"""Tests for /api/config — vocabulary + provider snapshot."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest
    from fastapi.testclient import TestClient


def test_config_returns_actor_types_with_seven_builtins(client: TestClient) -> None:
    body = client.get("/api/config").json()
    keys = {a["type_key"] for a in body["actor_types"]}
    assert keys >= {
        "government",
        "payer",
        "provider",
        "supplier",
        "patient",
        "intermediary",
        "other",
    }


def test_config_returns_edge_types(client: TestClient) -> None:
    body = client.get("/api/config").json()
    assert set(body["edge_types"]) == {
        "money_flow",
        "information_flow",
        "service_flow",
        "policy_flow",
        "contractual",
        "other",
    }


def test_config_returns_group_semantic_types(client: TestClient) -> None:
    body = client.get("/api/config").json()
    assert set(body["group_semantic_types"]) == {
        "process",
        "institutional",
        "geographic",
        "informal",
    }


def test_config_returns_trigger_modes_and_directions(client: TestClient) -> None:
    body = client.get("/api/config").json()
    assert set(body["trigger_modes"]) == {"d1", "d2", "d3"}
    assert set(body["directions"]) == {"directed", "undirected"}


def test_config_returns_active_llm_provider_from_settings(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT050_LLM_PROVIDER", "glm")
    body = client.get("/api/config").json()
    assert body["llm_provider"] == "glm"
