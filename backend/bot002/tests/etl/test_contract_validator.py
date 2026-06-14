"""Smoke tests for bot002.etl.contract_validator.

Validator operates on a live DuckDB connection, not a DataFrame — the plan's
DataFrame-based sketch was incorrect. These tests exercise the ValidationResult
helper and run validate_schema against an in-memory DuckDB with a synthetic
Fact_Pricing table that has the full expected column set.
"""

from __future__ import annotations

import io
from contextlib import redirect_stdout

import duckdb


def test_import_contract_validator():
    from bot002.etl import contract_validator

    assert contract_validator is not None
    assert hasattr(contract_validator, "ValidationResult")
    assert hasattr(contract_validator, "validate_schema")
    assert hasattr(contract_validator, "validate_row_counts")
    assert hasattr(contract_validator, "validate_constraints")
    assert hasattr(contract_validator, "validate_baselines")
    assert hasattr(contract_validator, "validate_cross_country")


def test_expected_columns_complete():
    """Schema contract must cover the 22 Fact_Pricing columns."""
    from bot002.etl.contract_validator import EXPECTED_COLUMNS

    assert len(EXPECTED_COLUMNS) == 22
    assert "Drug_ID" in EXPECTED_COLUMNS
    assert "Country" in EXPECTED_COLUMNS
    assert "fact_id" in EXPECTED_COLUMNS
    assert "detail_id" in EXPECTED_COLUMNS


def test_countries_list():
    from bot002.etl.contract_validator import COUNTRIES

    assert COUNTRIES == ["AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US", "US_NADAC"]


def test_allowed_orphan_drug_ids_cover_special_unmapped_tags():
    from bot002.etl.contract_validator import ALLOWED_ORPHAN_DRUG_IDS

    assert {
        "UNMAPPED",
        "TCM_UNMAPPED",
        "COMBO_UNMAPPED",
        "DEVICE_UNMAPPED",
        "VACCINE_UNMAPPED",
    } <= ALLOWED_ORPHAN_DRUG_IDS


def test_validation_result_lifecycle():
    from bot002.etl.contract_validator import ValidationResult

    vr = ValidationResult()
    buf = io.StringIO()
    with redirect_stdout(buf):
        vr.check("passes", True, "ok")
        vr.check("fails", False, "bad")
        vr.check("warns", False, "soft", warn_only=True)
        success = vr.summary()
    assert vr.passed == 1
    assert vr.failed == 1
    assert vr.warnings == 1
    assert success is False
    assert len(vr.checks) == 3


def test_validate_schema_against_synthetic_table():
    """Build an in-memory Fact_Pricing with all 22 columns; validate_schema should pass."""
    from bot002.etl.contract_validator import EXPECTED_COLUMNS, ValidationResult, validate_schema

    con = duckdb.connect(":memory:")
    cols_ddl = ", ".join(f'"{c}" VARCHAR' for c in sorted(EXPECTED_COLUMNS))
    con.execute(f"CREATE TABLE Fact_Pricing ({cols_ddl})")
    vr = ValidationResult()
    buf = io.StringIO()
    with redirect_stdout(buf):
        validate_schema(con, vr)
    con.close()
    # At least the "Fact_Pricing columns" check must pass
    passed_names = [c["name"] for c in vr.checks if c["status"] == "PASS"]
    assert "Fact_Pricing columns" in passed_names


def test_validate_schema_detects_missing_columns():
    """Missing a required column must trigger FAIL on the schema check."""
    from bot002.etl.contract_validator import ValidationResult, validate_schema

    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE Fact_Pricing (Drug_ID VARCHAR, Country VARCHAR)")
    vr = ValidationResult()
    buf = io.StringIO()
    with redirect_stdout(buf):
        validate_schema(con, vr)
    con.close()
    assert vr.failed >= 1
    failed = [c for c in vr.checks if c["status"] == "FAIL"]
    assert any("Fact_Pricing columns" in c["name"] for c in failed)


def test_default_paths_point_to_new_zone():
    """DEFAULT_DB and DEFAULT_BASELINES must resolve inside BOT002_DATA_ROOT."""
    from bot002.config import BOT002_DATA_ROOT
    from bot002.etl.contract_validator import DEFAULT_BASELINES, DEFAULT_DB

    assert str(DEFAULT_DB).startswith(str(BOT002_DATA_ROOT))
    assert DEFAULT_DB.name == "master_database_v3.duckdb"
    assert str(DEFAULT_BASELINES).startswith(str(BOT002_DATA_ROOT))
    assert DEFAULT_BASELINES.name == "quality_baselines.yaml"
    # The baselines yaml was copied into the new zone; it should exist
    assert DEFAULT_BASELINES.exists(), f"{DEFAULT_BASELINES} missing"
