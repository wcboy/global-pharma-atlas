"""Tests for bot002.etl.snapshot — capture/diff semantics.

We test diff() with hand-crafted baseline/current dicts (no DB required) and
smoke-test capture() against the baseline warehouse if present.
"""

from __future__ import annotations

import copy

import pytest

from bot002.config import BOT002_DATA_ROOT
from bot002.etl import snapshot as sn

BASELINE_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"


def _sample_capture() -> dict:
    return {
        "captured_at": "2026-04-17T00:00:00Z",
        "db_path": "x.duckdb",
        "tables": {
            t: {"row_count": 10, "column_hash": {"a": "hash_a", "b": "hash_b"}} for t in sn.TABLES
        },
        "per_country": {
            c: {"total": 100, "unmapped": 5, "unmapped_pct": 5.0, "match_type_histogram": {}}
            for c in sn.COUNTRIES
        },
        "fact_price_stats": [],
    }


def test_diff_passes_on_identical():
    base = _sample_capture()
    cur = copy.deepcopy(base)
    cur["captured_at"] = "2026-04-18T00:00:00Z"  # timestamp differs, should be ignored
    result = sn.diff(cur, base)
    assert result["passed"] is True
    assert result["diffs"] == []
    assert result["baseline_ts"] == base["captured_at"]
    assert result["current_ts"] == cur["captured_at"]


def test_diff_flags_row_count_change():
    base = _sample_capture()
    cur = copy.deepcopy(base)
    cur["tables"]["Fact_Pricing"]["row_count"] = 11
    result = sn.diff(cur, base)
    assert result["passed"] is False
    assert any("[row_count] Fact_Pricing" in d for d in result["diffs"])


def test_diff_flags_column_hash_change():
    base = _sample_capture()
    cur = copy.deepcopy(base)
    cur["tables"]["Dim_Drug"]["column_hash"]["a"] = "different"
    result = sn.diff(cur, base)
    assert result["passed"] is False
    assert any("[column_hash] Dim_Drug.a changed" in d for d in result["diffs"])


def test_diff_flags_unmapped_pct_change():
    base = _sample_capture()
    cur = copy.deepcopy(base)
    cur["per_country"]["AU"]["unmapped_pct"] = 6.0
    result = sn.diff(cur, base)
    assert result["passed"] is False
    assert any("[unmapped_pct] AU" in d for d in result["diffs"])


def test_diff_flags_missing_table():
    base = _sample_capture()
    cur = copy.deepcopy(base)
    del cur["tables"]["Audit_Log"]
    result = sn.diff(cur, base)
    assert result["passed"] is False
    assert any("[missing_table] Audit_Log" in d for d in result["diffs"])


def test_capture_against_baseline_db(tmp_path):
    if not BASELINE_DB.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE_DB}")
    report = sn.capture(BASELINE_DB)
    # Structural invariants only — exact counts live in baseline JSON.
    assert "captured_at" in report and report["captured_at"].endswith("Z")
    assert set(report["tables"].keys()) == set(sn.TABLES)
    for t in sn.TABLES:
        entry = report["tables"][t]
        assert entry["row_count"] >= 0
        assert isinstance(entry["column_hash"], dict)
    assert set(report["per_country"].keys()) == set(sn.COUNTRIES)
    for c in sn.COUNTRIES:
        assert report["per_country"][c]["total"] >= 0
