"""Tests for bot002.etl.warehouse_builder.

Use a tmp warehouse built from the baseline snapshot so the production DB
is never touched. The baseline is read-only — we copy it for each test.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from bot002.config import BOT002_DATA_ROOT
from bot002.etl import warehouse_builder as wb

BASELINE = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"


@pytest.fixture
def tmp_warehouse(tmp_path, monkeypatch):
    """Clone baseline into a scratch location; redirect PRIMARY_DB to it."""
    if not BASELINE.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE}")
    dst_dir = tmp_path / "04_warehouse"
    dst_dir.mkdir(parents=True)
    dst = dst_dir / "master_database_v3.duckdb"
    shutil.copy2(BASELINE, dst)
    monkeypatch.setattr(wb, "PRIMARY_DB", dst)
    monkeypatch.setattr(wb, "WAREHOUSE_DIR", dst_dir)
    monkeypatch.setattr(wb, "ARCHIVE_DIR", dst_dir / "archive")
    return dst


@pytest.fixture
def fresh_warehouse_slot(tmp_path, monkeypatch):
    """No warehouse at PRIMARY_DB yet; BASELINE_DB points at a tmp copy."""
    src_copy = tmp_path / "baseline.duckdb"
    shutil.copy2(BASELINE, src_copy)
    warehouse_dir = tmp_path / "04_warehouse"
    warehouse_dir.mkdir(parents=True)
    primary = warehouse_dir / "master_database_v3.duckdb"
    monkeypatch.setattr(wb, "PRIMARY_DB", primary)
    monkeypatch.setattr(wb, "BASELINE_DB", src_copy)
    monkeypatch.setattr(wb, "WAREHOUSE_DIR", warehouse_dir)
    monkeypatch.setattr(wb, "ARCHIVE_DIR", warehouse_dir / "archive")
    return primary, src_copy


# ── bootstrap ────────────────────────────────────────────────────────────────


def test_bootstrap_clones_baseline_into_empty_slot(fresh_warehouse_slot):
    primary, src = fresh_warehouse_slot
    assert not primary.exists()
    result = wb.bootstrap()
    assert primary.exists()
    assert result["warehouse_path"] == str(primary)
    assert result["source"] == str(src)
    assert result["archived_to"] is None
    # All 14 core tables + Audit_Log present with >0 rows for Fact/Detail
    stats = result["table_stats"]
    for t in ("Dim_Drug", "Dim_ATC", "Fact_Pricing", "Audit_Log"):
        assert stats[t] > 0, f"{t} empty after bootstrap"
    for c in ("AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US"):
        assert stats[f"Detail_{c}"] > 0, f"Detail_{c} empty after bootstrap"


def test_bootstrap_archives_existing(tmp_warehouse):
    """Re-bootstrapping an already-present warehouse copies it to archive/."""
    # BASELINE_DB still points at production baseline
    result = wb.bootstrap()
    assert result["archived_to"] is not None
    archive_path = Path(result["archived_to"])
    assert archive_path.exists()
    assert archive_path.parent.name == "archive"
    assert archive_path.name.startswith("master_database_v3_")
    assert archive_path.name.endswith(".duckdb")


def test_bootstrap_raises_if_source_missing(tmp_path, monkeypatch):
    bogus = tmp_path / "does_not_exist.duckdb"
    monkeypatch.setattr(wb, "BASELINE_DB", bogus)
    monkeypatch.setattr(wb, "PRIMARY_DB", tmp_path / "primary.duckdb")
    monkeypatch.setattr(wb, "WAREHOUSE_DIR", tmp_path)
    monkeypatch.setattr(wb, "ARCHIVE_DIR", tmp_path / "archive")
    with pytest.raises(FileNotFoundError):
        wb.bootstrap()


# ── merge_country ───────────────────────────────────────────────────────────


def _snapshot_country(db: Path, country: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    con = duckdb.connect(str(db), read_only=True)
    try:
        fact = con.execute(f"SELECT * FROM Fact_Pricing WHERE Country='{country}'").fetch_df()
        detail = con.execute(f'SELECT * FROM "Detail_{country}"').fetch_df()
    finally:
        con.close()
    return fact, detail


def test_merge_country_roundtrip_preserves_other_countries(tmp_warehouse):
    fact_au, detail_au = _snapshot_country(tmp_warehouse, "AU")
    con = duckdb.connect(str(tmp_warehouse), read_only=True)
    cn_before = con.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='CN'").fetchone()[0]
    us_before = con.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='US'").fetchone()[0]
    audit_before = con.execute("SELECT MAX(log_id) FROM Audit_Log").fetchone()[0]
    con.close()

    out = wb.merge_country("AU", fact_au, detail_au, source_file="unit_test")
    assert out["country"] == "AU"
    assert out["fact_rows_replaced"] == len(fact_au)
    assert out["detail_rows_replaced"] == len(detail_au)
    assert out["audit_log_id"] == audit_before + 1

    con2 = duckdb.connect(str(tmp_warehouse), read_only=True)
    try:
        cn_after = con2.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='CN'").fetchone()[
            0
        ]
        us_after = con2.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='US'").fetchone()[
            0
        ]
        au_after = con2.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='AU'").fetchone()[
            0
        ]
        det_au_after = con2.execute('SELECT COUNT(*) FROM "Detail_AU"').fetchone()[0]
        audit_row = con2.execute(
            "SELECT action, country, affected_rows, source_file FROM Audit_Log WHERE log_id=?",
            [out["audit_log_id"]],
        ).fetchone()
    finally:
        con2.close()

    assert cn_after == cn_before, "CN must not change"
    assert us_after == us_before, "US must not change"
    assert au_after == len(fact_au)
    assert det_au_after == len(detail_au)
    assert audit_row == (
        "MERGE_COUNTRY",
        "AU",
        len(fact_au),
        "unit_test",
    )


def test_merge_country_rejects_unknown(tmp_warehouse):
    with pytest.raises(ValueError, match="Unknown country"):
        wb.merge_country("ZZ", pd.DataFrame(), pd.DataFrame())


def test_merge_country_requires_existing_warehouse(tmp_path, monkeypatch):
    missing = tmp_path / "nope.duckdb"
    monkeypatch.setattr(wb, "PRIMARY_DB", missing)
    with pytest.raises(FileNotFoundError):
        wb.merge_country("AU", pd.DataFrame(), pd.DataFrame())


def test_merge_country_rolls_back_on_insert_error(tmp_warehouse):
    """Garbage detail frame → INSERT fails → original AU rows must survive."""
    fact_au, detail_au = _snapshot_country(tmp_warehouse, "AU")

    # detail_df missing the required columns → INSERT will fail
    bad_detail = pd.DataFrame({"totally": ["wrong"], "columns": ["here"]})

    with pytest.raises(Exception):
        wb.merge_country("AU", fact_au, bad_detail)

    # Verify AU rows are still there at original count (rollback worked)
    con = duckdb.connect(str(tmp_warehouse), read_only=True)
    try:
        au_after = con.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='AU'").fetchone()[0]
        det_after = con.execute('SELECT COUNT(*) FROM "Detail_AU"').fetchone()[0]
    finally:
        con.close()
    assert au_after == len(fact_au), "Fact rollback failed"
    assert det_after == len(detail_au), "Detail rollback failed"
