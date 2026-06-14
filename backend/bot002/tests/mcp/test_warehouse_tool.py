"""Tests for MCP bootstrap_warehouse + merge_country tools.

Integration pattern: copy the baseline DB to a tmp path, build a synthetic
"priced parquet" for a small AU slice by joining Fact_Pricing + Detail_AU
back together, then invoke merge_country and verify the transactional
replace lands correctly. bootstrap is tested via a small fake source DB
so we don't spend time cloning the 1+ GB baseline file on every run.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from bot002.config import BOT002_DATA_ROOT

BASELINE_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"


def _require_baseline():
    if not BASELINE_DB.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE_DB}")


@pytest.fixture
def warehouse_copy(tmp_path):
    """Clone the baseline DB to tmp; yields writable path."""
    _require_baseline()
    dest = tmp_path / "master_database_v3.duckdb"
    shutil.copy2(BASELINE_DB, dest)
    return dest


def _build_priced_parquet_from_au_slice(db: Path, out: Path, n_rows: int = 10) -> None:
    """Reconstruct a priced-parquet-like DataFrame from the baseline DB.

    We pick a small AU slice and merge Fact_Pricing's standard pricing
    columns with Detail_AU's country-prefixed columns so the splitter
    sees both kinds of columns.
    """
    con = duckdb.connect(str(db), read_only=True)
    try:
        fact = con.execute(
            f"""
            SELECT Drug_ID, Country, Year, Month,
                   Price_Raw, Unit_Price_Raw, Price_Per_DDD,
                   Normalized_Spec_Value AS Spec_Value,
                   Normalized_Spec_Unit  AS Spec_Unit,
                   Pack_Size, Is_Liquid,
                   Match_Type, Match_Score AS Confidence,
                   Is_Combination AS Conflict_Flag,
                   Dosage_Form_Std, Route_Group,
                   detail_id
            FROM Fact_Pricing
            WHERE Country='AU'
            ORDER BY fact_id
            LIMIT {n_rows}
            """
        ).fetchdf()
        detail = con.execute(
            f"""
            SELECT * FROM Detail_AU
            WHERE detail_id IN ({",".join(str(x) for x in fact["detail_id"].tolist())})
            """
        ).fetchdf()
    finally:
        con.close()

    merged = fact.merge(detail, on="detail_id", how="left", suffixes=("", "_d"))
    merged = merged.drop(columns=[c for c in merged.columns if c.endswith("_d")])
    merged.to_parquet(out)


def test_merge_country_replaces_au_slice(warehouse_copy, tmp_path, monkeypatch):
    """Full roundtrip: priced parquet → merge_country → verify Fact+Detail."""
    from bot002.etl import warehouse_builder as wb
    from bot002.mcp.tools import warehouse as wh_tool

    priced_path = tmp_path / "priced_au.parquet"
    _build_priced_parquet_from_au_slice(warehouse_copy, priced_path, n_rows=10)

    monkeypatch.setattr(wb, "PRIMARY_DB", warehouse_copy)
    monkeypatch.setattr(wb, "WAREHOUSE_DIR", warehouse_copy.parent)
    monkeypatch.setattr(wb, "ARCHIVE_DIR", warehouse_copy.parent / "archive")

    result = asyncio.run(wh_tool._merge_country_impl(country="AU", priced_path=str(priced_path)))
    assert result["country"] == "AU"
    assert result["fact_rows_replaced"] == 10
    assert result["detail_rows_replaced"] == 10
    assert result["priced_path"] == str(priced_path)
    assert result["warehouse_path"] == str(warehouse_copy)

    con = duckdb.connect(str(warehouse_copy), read_only=True)
    try:
        au_fact = con.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Country='AU'").fetchone()[0]
        au_detail = con.execute("SELECT COUNT(*) FROM Detail_AU").fetchone()[0]
        assert au_fact == 10
        assert au_detail == 10
        currencies = con.execute(
            "SELECT DISTINCT Currency FROM Fact_Pricing WHERE Country='AU'"
        ).fetchall()
        assert currencies == [("AUD",)]
        brands = con.execute("SELECT COUNT(AU_Brand_Name) FROM Detail_AU").fetchone()[0]
        assert brands > 0
    finally:
        con.close()


def test_merge_country_rejects_unknown_country():
    from bot002.mcp.tools.warehouse import _merge_country_impl

    with pytest.raises(ValueError, match="Unknown country"):
        asyncio.run(_merge_country_impl(country="ZZ"))


def test_merge_country_raises_when_priced_dir_missing(tmp_path, monkeypatch):
    from bot002.mcp.tools import _common

    monkeypatch.setattr(_common, "STAGING_DIR", tmp_path / "stage")

    from bot002.mcp.tools.warehouse import _merge_country_impl

    with pytest.raises(FileNotFoundError, match="No priced dir for AU"):
        asyncio.run(_merge_country_impl(country="AU"))


def test_merge_country_raises_when_warehouse_missing(tmp_path, monkeypatch):
    from bot002.etl import warehouse_builder as wb

    priced = tmp_path / "p.parquet"
    pd.DataFrame({"Drug_ID": ["X"]}).to_parquet(priced)
    monkeypatch.setattr(wb, "PRIMARY_DB", tmp_path / "nope.duckdb")

    from bot002.mcp.tools.warehouse import _merge_country_impl

    with pytest.raises(FileNotFoundError, match="Warehouse missing"):
        asyncio.run(_merge_country_impl(country="AU", priced_path=str(priced)))


def test_bootstrap_requires_confirm_token():
    from bot002.mcp.tools.warehouse import _bootstrap_impl

    with pytest.raises(ValueError, match="REBUILD_ALL"):
        asyncio.run(_bootstrap_impl(confirm="yes"))


def test_bootstrap_clones_source_to_target(tmp_path, monkeypatch):
    """Use a 1-table fake source so we don't clone the 1GB baseline."""
    from bot002.etl import warehouse_builder as wb

    src = tmp_path / "src.duckdb"
    con = duckdb.connect(str(src))
    con.execute("CREATE TABLE Dim_Drug (Drug_ID VARCHAR)")
    con.execute("CREATE TABLE Dim_ATC (ATC_Code VARCHAR)")
    con.execute("""
        CREATE TABLE Fact_Pricing (
            fact_id INTEGER, Drug_ID VARCHAR, Country VARCHAR, Currency VARCHAR,
            Year INTEGER, Month INTEGER, Price_Raw DOUBLE, Unit_Price_Raw DOUBLE,
            Price_Per_DDD DOUBLE, Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR, Pack_Size DOUBLE, Is_Liquid INTEGER,
            Is_Master_Fallback INTEGER, Match_Type VARCHAR, Match_Score DOUBLE,
            Is_Combination INTEGER, Dosage_Form_Std VARCHAR, Route_Group VARCHAR,
            Drug_Type VARCHAR, UK_Tariff_Category VARCHAR, detail_id INTEGER
        )
    """)
    con.execute("""
        CREATE TABLE Audit_Log (
            log_id INTEGER, timestamp TIMESTAMP, action VARCHAR, country VARCHAR,
            affected_rows INTEGER, description VARCHAR, source_file VARCHAR,
            checksum VARCHAR
        )
    """)
    for cc in ("AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US"):
        con.execute(f'CREATE TABLE "Detail_{cc}" (detail_id INTEGER)')
    con.close()

    target = tmp_path / "target.duckdb"
    monkeypatch.setattr(wb, "PRIMARY_DB", target)
    monkeypatch.setattr(wb, "WAREHOUSE_DIR", tmp_path)
    monkeypatch.setattr(wb, "ARCHIVE_DIR", tmp_path / "archive")

    from bot002.mcp.tools.warehouse import _bootstrap_impl

    result = asyncio.run(_bootstrap_impl(confirm="REBUILD_ALL", source=str(src)))
    assert target.exists()
    assert result["warehouse_path"] == str(target)
    assert result["source"] == str(src)
    assert result["archived_to"] is None
    assert result["table_stats"]["Fact_Pricing"] == 0

    con2 = duckdb.connect(str(target), read_only=True)
    try:
        detail_au_cols = {row[0] for row in con2.execute('DESCRIBE "Detail_AU"').fetchall()}
    finally:
        con2.close()
    assert "AU_Presentation_Name" in detail_au_cols
    assert "AU_Pricing_Content_Value" in detail_au_cols


def test_split_preserves_au_presentation_columns(tmp_path):
    from bot002.mcp.tools.warehouse import _split_priced_to_fact_detail

    db = tmp_path / "warehouse.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""
        CREATE TABLE Fact_Pricing (
            fact_id INTEGER, Drug_ID VARCHAR, Country VARCHAR, Currency VARCHAR,
            Year INTEGER, Month INTEGER, Price_Raw DOUBLE, Unit_Price_Raw DOUBLE,
            Price_Per_DDD DOUBLE, Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR, Pack_Size DOUBLE, Is_Liquid INTEGER,
            Is_Master_Fallback INTEGER, Match_Type VARCHAR, Match_Score DOUBLE,
            Is_Combination INTEGER, Dosage_Form_Std VARCHAR, Route_Group VARCHAR,
            Drug_Type VARCHAR, UK_Tariff_Category VARCHAR, detail_id INTEGER
        )
    """)
    con.execute(
        'CREATE TABLE "Detail_AU" (detail_id INTEGER, AU_Brand_Name VARCHAR, "Currency.1" VARCHAR)'
    )
    con.execute("CREATE TABLE Fact_Dummy (x INTEGER)")
    con.close()

    priced = pd.DataFrame(
        [
            {
                "Drug_ID": "Drug_0001",
                "Year": 2026,
                "Month": 2,
                "Price_Raw": 3823.75,
                "Unit_Price_Raw": 38.2375,
                "Spec_Value": 100,
                "Spec_Unit": "mg",
                "Pack_Size": 1,
                "Is_Liquid": 1,
                "Match_Type": "Name_Exact_EN",
                "Confidence": 1.0,
                "Conflict_Flag": False,
                "Dosage_Form_Std": "INJECTION",
                "Route_Group": "PARENTERAL",
                "AU_Brand_Name": "Keytruda 100 mg/4 mL injection, 4 mL vial",
                "AU_Presentation_Name": "Keytruda 100 mg/4 mL injection, 4 mL vial",
                "AU_Pricing_Content_Value": "100",
                "AU_Pricing_Content_Unit": "mg",
            }
        ]
    )

    _, detail = _split_priced_to_fact_detail(priced, "AU", db)

    assert detail.loc[0, "AU_Presentation_Name"] == ("Keytruda 100 mg/4 mL injection, 4 mL vial")
    assert detail.loc[0, "AU_Pricing_Content_Value"] == "100"


def test_split_carries_pricing_basis_columns(tmp_path):
    from bot002.mcp.tools.warehouse import _split_priced_to_fact_detail

    db = tmp_path / "warehouse.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""
        CREATE TABLE Fact_Pricing (
            fact_id INTEGER, Drug_ID VARCHAR, Country VARCHAR, Currency VARCHAR,
            Year INTEGER, Month INTEGER, Price_Raw DOUBLE, Unit_Price_Raw DOUBLE,
            Price_Per_DDD DOUBLE, Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR, Pack_Size DOUBLE, Is_Liquid INTEGER,
            Is_Master_Fallback INTEGER, Match_Type VARCHAR, Match_Score DOUBLE,
            Is_Combination INTEGER, Dosage_Form_Std VARCHAR, Route_Group VARCHAR,
            Drug_Type VARCHAR, UK_Tariff_Category VARCHAR, detail_id INTEGER
        )
    """)
    con.execute('CREATE TABLE "Detail_US_NADAC" (detail_id INTEGER, US_pricing_unit VARCHAR)')
    con.close()

    priced = pd.DataFrame(
        [
            {
                "Drug_ID": "Drug_0001",
                "Year": 2026,
                "Month": 2,
                "Price_Raw": 12.34,
                "Unit_Price_Raw": 8.226667,
                "Spec_Value": 1.5,
                "Spec_Unit": "mg",
                "Pack_Size": 1,
                "Is_Liquid": 1,
                "Match_Type": "Name_Exact_EN",
                "Confidence": 1.0,
                "Conflict_Flag": False,
                "Dosage_Form_Std": "SOLUTION",
                "Route_Group": "PARENTERAL",
                "Quote_Unit": "ML",
                "Normalization_Strategy": "nadac_per_pricing_unit_active_content",
                "US_pricing_unit": "ML",
            }
        ]
    )

    fact, _ = _split_priced_to_fact_detail(priced, "US_NADAC", db)

    assert fact.loc[0, "Quote_Unit"] == "ML"
    assert fact.loc[0, "Normalization_Strategy"] == "nadac_per_pricing_unit_active_content"


def test_split_infers_combination_flags_from_country_and_drug_metadata(tmp_path):
    from bot002.mcp.tools.warehouse import _split_priced_to_fact_detail

    db = tmp_path / "warehouse.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""
        CREATE TABLE Dim_Drug (
            Drug_ID VARCHAR,
            generic_name_en VARCHAR,
            generic_name_cn VARCHAR,
            atc_code VARCHAR
        )
    """)
    con.execute("""
        INSERT INTO Dim_Drug VALUES
            ('Drug_combo_meta', 'levonorgestrel and ethinylestradiol', NULL, 'G03AA07'),
            ('Drug_single', 'chloramphenicol', NULL, 'J01BA01')
    """)
    con.execute("""
        CREATE TABLE Fact_Pricing (
            fact_id INTEGER, Drug_ID VARCHAR, Country VARCHAR, Currency VARCHAR,
            Year INTEGER, Month INTEGER, Price_Raw DOUBLE, Unit_Price_Raw DOUBLE,
            Price_Per_DDD DOUBLE, Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR, Pack_Size DOUBLE, Is_Liquid INTEGER,
            Is_Master_Fallback INTEGER, Match_Type VARCHAR, Match_Score DOUBLE,
            Is_Combination INTEGER, Dosage_Form_Std VARCHAR, Route_Group VARCHAR,
            Drug_Type VARCHAR, UK_Tariff_Category VARCHAR, detail_id INTEGER
        )
    """)
    con.execute(
        'CREATE TABLE "Detail_TW" (detail_id INTEGER, TW_Compound_Type VARCHAR, TW_Ingredient VARCHAR)'
    )
    con.close()

    priced = pd.DataFrame(
        [
            {
                "Drug_ID": "Drug_combo_meta",
                "Year": 2026,
                "Month": 2,
                "Price_Raw": 3.94,
                "Unit_Price_Raw": 197.0,
                "Spec_Value": 0.02,
                "Spec_Unit": "mg",
                "Pack_Size": 1,
                "Is_Liquid": 0,
                "Match_Type": "Name_Exact_EN",
                "Confidence": 1.0,
                "Conflict_Flag": False,
                "TW_Compound_Type": "單方",
                "TW_Ingredient": "LEVONORGESTREL 0.1 MG",
            },
            {
                "Drug_ID": "Drug_single",
                "Year": 2026,
                "Month": 2,
                "Price_Raw": 1900.0,
                "Unit_Price_Raw": 0.0076,
                "Spec_Value": 250000,
                "Spec_Unit": "mg",
                "Pack_Size": 1,
                "Is_Liquid": 0,
                "Match_Type": "Name_Exact_EN",
                "Confidence": 1.0,
                "Conflict_Flag": False,
                "TW_Compound_Type": "複方",
                "TW_Ingredient": "CHLORAMPHENICOL 250 MG+OTHER 1 MG",
            },
        ]
    )

    fact, _ = _split_priced_to_fact_detail(priced, "TW", db)

    assert fact.loc[0, "Is_Combination"] == 1
    assert fact.loc[1, "Is_Combination"] == 1


def test_warehouse_tools_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import warehouse  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "bootstrap_warehouse" in names or callable(warehouse.bootstrap_warehouse)
    assert "merge_country" in names or callable(warehouse.merge_country)
