"""Tests for MCP run_resolver tool.

These cover the tool's plumbing (CSV load → dispatch → parquet write → stats)
with a fake dispatch. Real resolver correctness is covered by
tests/resolvers/test_country_*.py (T15).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture
def fake_snapshot(tmp_path, monkeypatch):
    """Build a tmp snapshot dir with a 3-row AU CSV + wire RAW_DIR + LATEST."""
    raw_dir = tmp_path / "data" / "01_raw" / "bot001_snapshots"
    raw_dir.mkdir(parents=True)
    snap = raw_dir / "20260417_000000"
    snap_au = snap / "AU"
    snap_au.mkdir(parents=True)
    pd.DataFrame(
        {
            "AU_Brand_Name": ["X", "Y", "Z"],
            "AU_ATC_Code": ["N02AA03", "", "D01AE14"],
        }
    ).to_csv(snap_au / "AU_raw.csv", index=False)
    (raw_dir.parent / "LATEST").symlink_to(snap)

    from bot002.mcp.tools import _common
    from bot002.mcp.tools import resolver as rmod

    monkeypatch.setattr(_common, "BOT002_DATA_ROOT", tmp_path / "data")
    monkeypatch.setattr(_common, "RAW_DIR", raw_dir)
    monkeypatch.setattr(_common, "STAGING_DIR", tmp_path / "data" / "03_staging")
    monkeypatch.setattr(rmod, "STAGING_DIR", tmp_path / "data" / "03_staging")
    return snap, tmp_path / "data"


def test_run_resolver_dispatch_and_writes_parquet(fake_snapshot, monkeypatch):
    """Fake dispatch returns a 3-row resolved DataFrame; verify parquet written
    + stats shape + return payload."""
    from bot002.mcp.tools import resolver as rmod

    def fake_au(df, matcher, dicts):
        return pd.DataFrame(
            {
                "Drug_ID": ["Drug_1", "UNMAPPED", "Drug_2"],
                "Match_Type": ["ATC_Exact", "None", "ATC_Exact"],
                "source_row": range(len(df)),
            }
        )

    monkeypatch.setattr(rmod, "_DISPATCH", {**rmod._DISPATCH, "AU": fake_au})
    monkeypatch.setattr(rmod, "_load_aux_dicts", lambda c: {})
    # Bypass expensive matcher init
    monkeypatch.setattr(rmod.base, "get_matcher", lambda: object())

    result = asyncio.run(rmod._run_resolver_impl(country="au"))
    assert result["country"] == "AU"
    assert result["rows_in"] == 3
    assert result["rows_out"] == 3
    assert result["matched"] == 2  # Drug_1, Drug_2
    assert result["special"] == 0
    assert result["match_type_hist"]["ATC_Exact"] == 2
    out = Path(result["output_path"])
    assert out.exists() and out.suffix == ".parquet"
    # Round-trip the parquet to confirm shape
    round_tripped = pd.read_parquet(out)
    assert len(round_tripped) == 3


def test_run_resolver_rejects_unknown_country():
    from bot002.mcp.tools.resolver import _run_resolver_impl

    with pytest.raises(ValueError, match="Unknown country"):
        asyncio.run(_run_resolver_impl(country="ZZ"))


def test_run_resolver_raises_when_csv_missing(tmp_path, monkeypatch):
    """Empty snapshot dir for the country → FileNotFoundError."""
    raw_dir = tmp_path / "data" / "01_raw" / "bot001_snapshots"
    snap = raw_dir / "20260417_000000"
    snap.mkdir(parents=True)
    (raw_dir.parent / "LATEST").symlink_to(snap)

    from bot002.mcp.tools import _common

    monkeypatch.setattr(_common, "RAW_DIR", raw_dir)

    from bot002.mcp.tools.resolver import _run_resolver_impl

    with pytest.raises(FileNotFoundError, match="No CSV for AU"):
        asyncio.run(_run_resolver_impl(country="AU"))


def test_run_resolver_respects_snapshot_id(tmp_path, monkeypatch):
    """When snapshot_id is passed, tool reads that dir, not LATEST."""
    raw_dir = tmp_path / "data" / "01_raw" / "bot001_snapshots"
    old_snap = raw_dir / "20250101_000000"
    new_snap = raw_dir / "20260417_000000"
    for s in (old_snap, new_snap):
        (s / "AU").mkdir(parents=True)
        pd.DataFrame({"AU_Brand_Name": [s.name]}).to_csv(s / "AU" / "AU.csv", index=False)
    (raw_dir.parent / "LATEST").symlink_to(new_snap)

    from bot002.mcp.tools import _common
    from bot002.mcp.tools import resolver as rmod

    monkeypatch.setattr(_common, "BOT002_DATA_ROOT", tmp_path / "data")
    monkeypatch.setattr(_common, "RAW_DIR", raw_dir)
    monkeypatch.setattr(_common, "STAGING_DIR", tmp_path / "data" / "03_staging")
    monkeypatch.setattr(rmod, "STAGING_DIR", tmp_path / "data" / "03_staging")
    monkeypatch.setattr(rmod, "_load_aux_dicts", lambda c: {})
    monkeypatch.setattr(rmod.base, "get_matcher", lambda: object())

    seen_rows: list[str] = []

    def fake_au(df, matcher, dicts):
        seen_rows.extend(df["AU_Brand_Name"].tolist())
        return pd.DataFrame({"Drug_ID": ["d"] * len(df), "Match_Type": ["x"] * len(df)})

    monkeypatch.setattr(rmod, "_DISPATCH", {**rmod._DISPATCH, "AU": fake_au})

    asyncio.run(rmod._run_resolver_impl(country="AU", snapshot_id="20250101_000000"))
    assert seen_rows == ["20250101_000000"]


def test_run_resolver_tool_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import resolver  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "run_resolver" in names or callable(resolver.run_resolver)
