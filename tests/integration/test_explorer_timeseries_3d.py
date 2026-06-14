"""Integration tests for /api/explorer/timeseries_3d.

Fixture (tiny_warehouse.duckdb) holds only 2017 AU data, so the
"x-axis adaptive time" surface degenerates to a single year — that
still exercises the sort-by-initial-price contract and the response
shape, which are what the front-end depends on.
"""

from __future__ import annotations

import importlib

import pytest


@pytest.fixture
def client(monkeypatch, tmp_path, tiny_db_path):
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    monkeypatch.setenv("BOT003_CORS_ORIGINS", "http://localhost:5173")
    sandbox = tmp_path / "no_bot001"
    sandbox.mkdir()
    monkeypatch.setenv("BOT001_ROOT", str(sandbox))
    monkeypatch.setenv("BOT003_DATA_ROOT", str(sandbox))
    monkeypatch.setenv("BOT003_PIPELINE_ENABLED", "false")
    import bot003.config

    importlib.reload(bot003.config)
    import bot003.db.connection

    importlib.reload(bot003.db.connection)
    from bot003.dashboard.app import create_app

    return create_app().test_client()


def test_timeseries_3d_smoke_au(client):
    r = client.get("/api/explorer/timeseries_3d?country=AU")
    assert r.status_code == 200
    body = r.get_json()
    # Top-level contract
    for key in (
        "country",
        "country_label",
        "currency",
        "metric",
        "metric_label",
        "year_min",
        "year_max",
        "total_drugs",
        "drugs",
    ):
        assert key in body, f"missing key: {key}"
    assert body["country"] == "AU"
    assert body["currency"] == "AUD"
    assert body["total_drugs"] > 0


def test_timeseries_3d_sort_desc_by_initial_price(client):
    """Drugs must come back in DESC initial_price order so the front-end
    y-axis lays out the visible "stair-step descending" surface."""
    r = client.get("/api/explorer/timeseries_3d?country=AU")
    drugs = r.get_json()["drugs"]
    init_prices = [d["initial_price"] for d in drugs]
    assert init_prices == sorted(init_prices, reverse=True), init_prices
    # rank should be 1-indexed and contiguous
    assert [d["rank"] for d in drugs] == list(range(1, len(drugs) + 1))


def test_timeseries_3d_limit_truncates(client):
    r = client.get("/api/explorer/timeseries_3d?country=AU&limit=3")
    drugs = r.get_json()["drugs"]
    assert len(drugs) == 3
    # Truncated list still keeps the top-N by initial_price, not a random slice
    init_prices = [d["initial_price"] for d in drugs]
    assert init_prices == sorted(init_prices, reverse=True)


def test_timeseries_3d_unknown_country_422(client):
    r = client.get("/api/explorer/timeseries_3d?country=ZZ")
    assert r.status_code == 422


def test_timeseries_3d_invalid_limit_422(client):
    r = client.get("/api/explorer/timeseries_3d?country=AU&limit=99999")
    assert r.status_code == 422


def test_timeseries_3d_search_no_match_empty(client):
    r = client.get("/api/explorer/timeseries_3d?country=AU&search=__no_such_drug__")
    assert r.status_code == 200
    body = r.get_json()
    assert body["total_drugs"] == 0
    assert body["drugs"] == []
    # Year range collapses to null when result set is empty
    assert body["year_min"] is None
    assert body["year_max"] is None


def test_timeseries_3d_metric_label_ddd_when_available(client):
    """AU fixture has Price_Per_DDD populated → metric should report DDD,
    not the Unit_Price_Raw fallback."""
    body = client.get("/api/explorer/timeseries_3d?country=AU").get_json()
    assert body["metric"] == "Price_Per_DDD"
    assert "DDD" in body["metric_label"]


def test_timeseries_3d_point_shape(client):
    """Each point in drugs[*].points must be (year, price, record_count)."""
    body = client.get("/api/explorer/timeseries_3d?country=AU&limit=1").get_json()
    drug = body["drugs"][0]
    assert drug["points"], "top drug should have at least one point"
    pt = drug["points"][0]
    assert set(pt) == {"year", "price", "record_count"}
    assert isinstance(pt["year"], int)
    assert isinstance(pt["price"], (int, float))
    assert isinstance(pt["record_count"], int) and pt["record_count"] >= 1
    # Drug-level metadata exposed for tooltip / axis labels
    for k in ("drug_id", "label", "initial_year", "initial_price", "rank"):
        assert k in drug
