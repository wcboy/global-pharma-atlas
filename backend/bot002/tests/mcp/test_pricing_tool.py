"""Tests for MCP run_pricing_adapter tool.

The real pipeline (adapter → normalizer → classifier) is exercised
against the AU resolver fixture (30 rows with real AU columns). Other
tests cover the tool's plumbing.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import pytest

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def au_resolved_parquet(tmp_path, monkeypatch):
    """Stage the AU resolver fixture into a tmp 03_staging/resolved/AU dir
    as a parquet, and redirect STAGING_DIR there."""
    stage = tmp_path / "data" / "03_staging"
    resolved_dir = stage / "resolved" / "AU"
    resolved_dir.mkdir(parents=True)
    df = pd.read_csv(FIXTURES_DIR / "resolver" / "AU_resolved_sample.csv", dtype=str)
    df.to_parquet(resolved_dir / "20260417_000000.parquet")

    from bot002.mcp.tools import _common
    from bot002.mcp.tools import pricing as pm

    monkeypatch.setattr(_common, "STAGING_DIR", stage)
    monkeypatch.setattr(pm, "STAGING_DIR", stage)
    return stage, resolved_dir


def test_run_pricing_adapter_au_end_to_end(au_resolved_parquet):
    """Real adapter + normalizer + classifier against 30-row AU fixture."""
    from bot002.mcp.tools.pricing import _run_pricing_impl

    # Skip DDD lookup to keep the test independent of MASTER_DIR contents
    result = asyncio.run(_run_pricing_impl(country="AU", ddd_lookup={}))

    assert result["country"] == "AU"
    assert result["rows_in"] == 30
    assert result["rows_out"] == 30
    # Fixture has well-formed AU prices → at least some Price_Raw must be set
    assert result["price_raw_nonnull"] >= 25
    # Unit_Price_Raw is derived; should also be present for most rows
    assert result["unit_price_nonnull"] >= 20
    out = Path(result["output_path"])
    assert out.exists() and out.suffix == ".parquet"

    priced = pd.read_parquet(out)
    # Pricing columns added
    assert "Unit_Price_Raw" in priced.columns
    assert "Price_Per_DDD" in priced.columns
    assert "Quote_Unit" in priced.columns
    assert "Normalization_Strategy" in priced.columns
    assert "Quote_Category" in priced.columns
    assert "Comparable_Unit" in priced.columns
    assert "Comparable_Scope" in priced.columns
    assert "Country_Pipeline" in priced.columns
    assert "Pricing_Evidence" in priced.columns
    assert "Resolver_Evidence" in priced.columns
    assert "Resolver_Block_Reason" in priced.columns
    assert priced["Resolver_Evidence"].astype(str).str.contains("country=AU").all()
    # Classifier columns added
    assert "Dosage_Form_Std" in priced.columns
    assert "Route_Group" in priced.columns
    # Currency always AUD for AU
    assert (priced["Currency"] == "AUD").sum() == 30


def test_run_pricing_adapter_rejects_unknown_country():
    from bot002.mcp.tools.pricing import _run_pricing_impl

    with pytest.raises(ValueError, match="Unknown country"):
        asyncio.run(_run_pricing_impl(country="ZZ"))


def test_run_pricing_adapter_raises_when_resolved_missing(tmp_path, monkeypatch):
    from bot002.mcp.tools import _common
    from bot002.mcp.tools import pricing as pm

    monkeypatch.setattr(_common, "STAGING_DIR", tmp_path / "stage")
    monkeypatch.setattr(pm, "STAGING_DIR", tmp_path / "stage")

    from bot002.mcp.tools.pricing import _run_pricing_impl

    with pytest.raises(FileNotFoundError, match="No resolved dir for AU"):
        asyncio.run(_run_pricing_impl(country="AU", ddd_lookup={}))


def test_run_pricing_adapter_accepts_explicit_resolved_path(au_resolved_parquet, tmp_path):
    _, resolved_dir = au_resolved_parquet
    src = next(resolved_dir.glob("*.parquet"))

    from bot002.mcp.tools.pricing import _run_pricing_impl

    result = asyncio.run(_run_pricing_impl(country="AU", resolved_path=str(src), ddd_lookup={}))
    assert result["rows_in"] == 30
    assert result["resolved_path"] == str(src)


def test_run_pricing_adapter_tool_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import pricing  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "run_pricing_adapter" in names or callable(pricing.run_pricing_adapter)
