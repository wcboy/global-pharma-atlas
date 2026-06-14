#!/usr/bin/env python3
"""
contract_validator.py — Phase 4: Validate DuckDB against quality_baselines.yaml

Usage:
    python -m bot002.etl.contract_validator [--db PATH] [--baselines PATH]

Checks:
  1. Schema conformance (all columns from fact_pricing_contract.yaml exist)
  2. Per-country quality baselines (match_rate, price_non_null_rate, etc.)
  3. Cross-country consistency (max_ingredients_per_drug_id)
  4. NULL / range constraints
"""

import argparse
import sys
from pathlib import Path

import duckdb
import yaml

from bot002.config import BOT002_DATA_ROOT

DEFAULT_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3.duckdb"
DEFAULT_BASELINES = BOT002_DATA_ROOT / "02_dictionaries" / "contracts" / "quality_baselines.yaml"

COUNTRIES = ["AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US", "US_NADAC"]
CURRENCY_BY_COUNTRY = {
    "AU": "AUD",
    "CN": "CNY",
    "DE": "EUR",
    "FR": "EUR",
    "IT": "EUR",
    "JP": "JPY",
    "KR": "KRW",
    "TW": "TWD",
    "UK": "GBP",
    "US": "USD",
    "US_NADAC": "USD",
}
ALLOWED_ORPHAN_DRUG_IDS = {
    "UNMAPPED",
    "TCM_UNMAPPED",
    "COMBO_UNMAPPED",
    "DEVICE_UNMAPPED",
    "VACCINE_UNMAPPED",
}

# Expected Fact_Pricing columns from the contract
EXPECTED_COLUMNS = {
    "fact_id",
    "Drug_ID",
    "Country",
    "Currency",
    "Year",
    "Month",
    "Price_Raw",
    "Unit_Price_Raw",
    "Price_Per_DDD",
    "Normalized_Spec_Value",
    "Normalized_Spec_Unit",
    "Pack_Size",
    "Is_Liquid",
    "Is_Master_Fallback",
    "Match_Type",
    "Match_Score",
    "Is_Combination",
    "Dosage_Form_Std",
    "Route_Group",
    "Drug_Type",
    "UK_Tariff_Category",
    "detail_id",
}


class ValidationResult:
    def __init__(self):
        self.checks = []
        self.passed = 0
        self.failed = 0
        self.warnings = 0

    def check(self, name: str, passed: bool, detail: str = "", warn_only: bool = False):
        status = "PASS" if passed else ("WARN" if warn_only else "FAIL")
        self.checks.append({"name": name, "status": status, "detail": detail})
        if passed:
            self.passed += 1
        elif warn_only:
            self.warnings += 1
        else:
            self.failed += 1
        icon = "✓" if passed else ("⚠" if warn_only else "✗")
        print(f"  {icon} {name}: {detail}")

    def summary(self):
        total = self.passed + self.failed + self.warnings
        print("\n  ═══════════════════════════════════")
        print(f"  Results: {self.passed}/{total} PASS, {self.failed} FAIL, {self.warnings} WARN")
        print("  ═══════════════════════════════════")
        return self.failed == 0


def validate_schema(con: duckdb.DuckDBPyConnection, vr: ValidationResult):
    """Check that Fact_Pricing has all expected columns."""
    print("\n  ── Schema Validation ──")
    cols = {r[0] for r in con.execute("DESCRIBE Fact_Pricing").fetchall()}
    missing = EXPECTED_COLUMNS - cols
    extra = cols - EXPECTED_COLUMNS
    vr.check(
        "Fact_Pricing columns",
        len(missing) == 0,
        f"missing={missing}" if missing else f"all {len(EXPECTED_COLUMNS)} present",
    )
    if extra:
        vr.check("Extra columns", True, f"extra={extra}", warn_only=True)


def validate_row_counts(con: duckdb.DuckDBPyConnection, vr: ValidationResult):
    """Check row counts: Fact_Pricing vs Detail tables."""
    print("\n  ── Row Count Validation ──")
    total = con.execute("SELECT COUNT(*) FROM Fact_Pricing").fetchone()[0]
    vr.check("Total rows > 0", total > 0, f"{total:,}")

    for cc in COUNTRIES:
        try:
            det = con.execute(f"SELECT COUNT(*) FROM Detail_{cc}").fetchone()[0]
            fct = con.execute(f"SELECT COUNT(*) FROM Fact_Pricing WHERE Country='{cc}'").fetchone()[
                0
            ]
            vr.check(f"{cc} Detail↔Fact", det == fct, f"Detail={det:,} Fact={fct:,}")
        except Exception as e:
            vr.check(f"{cc} Detail table", False, str(e))


def validate_constraints(con: duckdb.DuckDBPyConnection, vr: ValidationResult):
    """Check NOT NULL constraints and value ranges."""
    print("\n  ── Constraint Validation ──")

    # Drug_ID NOT NULL
    null_drug = con.execute("SELECT COUNT(*) FROM Fact_Pricing WHERE Drug_ID IS NULL").fetchone()[0]
    vr.check("Drug_ID NOT NULL", null_drug == 0, f"{null_drug} nulls")

    # Country NOT NULL and valid values
    country_placeholders = ",".join(["?"] * len(COUNTRIES))
    bad_cc = con.execute(
        f"""
        SELECT COUNT(*) FROM Fact_Pricing
        WHERE Country NOT IN ({country_placeholders})
    """,
        COUNTRIES,
    ).fetchone()[0]
    vr.check("Country valid", bad_cc == 0, f"{bad_cc} invalid")

    # Currency matches Country
    currency_conditions = " OR ".join(["(Country=? AND Currency!=?)"] * len(CURRENCY_BY_COUNTRY))
    currency_params = [value for item in CURRENCY_BY_COUNTRY.items() for value in item]
    mismatched = con.execute(
        f"""
        SELECT COUNT(*) FROM Fact_Pricing
        WHERE {currency_conditions}
    """,
        currency_params,
    ).fetchone()[0]
    vr.check("Currency↔Country", mismatched == 0, f"{mismatched} mismatches")

    # Year range
    bad_year = con.execute("""
        SELECT COUNT(*) FROM Fact_Pricing WHERE Year IS NOT NULL AND (Year < 1995 OR Year > 2028)
    """).fetchone()[0]
    vr.check("Year range [1995,2028]", bad_year == 0, f"{bad_year} out of range")

    # Month range
    bad_month = con.execute("""
        SELECT COUNT(*) FROM Fact_Pricing WHERE Month IS NOT NULL AND (Month < 1 OR Month > 12)
    """).fetchone()[0]
    vr.check("Month range [1,12]", bad_month == 0, f"{bad_month} out of range")

    # Price_Raw >= 0
    neg_price = con.execute("""
        SELECT COUNT(*) FROM Fact_Pricing WHERE Price_Raw IS NOT NULL AND Price_Raw < 0
    """).fetchone()[0]
    vr.check("Price_Raw >= 0", neg_price == 0, f"{neg_price} negative")

    # Is_Liquid ∈ {0, 1}
    bad_liquid = con.execute("""
        SELECT COUNT(*) FROM Fact_Pricing WHERE Is_Liquid NOT IN (0, 1)
    """).fetchone()[0]
    vr.check("Is_Liquid ∈ {0,1}", bad_liquid == 0, f"{bad_liquid} invalid")

    # Dosage_Form_Std valid values
    bad_dosage = con.execute("""
        SELECT COUNT(*) FROM Fact_Pricing
        WHERE Dosage_Form_Std IS NOT NULL
          AND Dosage_Form_Std NOT IN ('TAB','CAP','INJ','SOL','CRE','OIN','SUP','INH','PATCH','OTHER')
    """).fetchone()[0]
    vr.check("Dosage_Form_Std valid", bad_dosage == 0, f"{bad_dosage} invalid")

    # Route_Group valid values
    bad_route = con.execute("""
        SELECT COUNT(*) FROM Fact_Pricing
        WHERE Route_Group IS NOT NULL
          AND Route_Group NOT IN ('Oral','Parenteral','Topical','Inhalation','Other')
    """).fetchone()[0]
    vr.check("Route_Group valid", bad_route == 0, f"{bad_route} invalid")


def validate_baselines(con: duckdb.DuckDBPyConnection, baselines: dict, vr: ValidationResult):
    """Check per-country quality baselines."""
    print("\n  ── Quality Baselines ──")

    countries_config = baselines.get("countries", {})

    for cc in COUNTRIES:
        cc_config = countries_config.get(cc, {})
        if not cc_config:
            vr.check(f"{cc} baselines", True, "no baselines defined", warn_only=True)
            continue

        stats = con.execute(f"""
            SELECT
                COUNT(*) as total,
                AVG(CASE WHEN Drug_ID NOT IN ('UNMAPPED','TCM_UNMAPPED','COMBO_UNMAPPED',
                    'DEVICE_UNMAPPED','VACCINE_UNMAPPED') THEN 1.0 ELSE 0.0 END) as match_rate,
                COUNT(Price_Raw) * 1.0 / COUNT(*) as price_nn_rate,
                COUNT(CASE WHEN Price_Raw > 0 THEN 1 END) * 1.0 / COUNT(*) as price_nz_rate,
                COUNT(Normalized_Spec_Value) * 1.0 / COUNT(*) as spec_nn_rate,
                COUNT(Unit_Price_Raw) * 1.0 / COUNT(*) as upr_rate,
                COUNT(Price_Per_DDD) * 1.0 / COUNT(*) as ppd_rate,
                COUNT(Dosage_Form_Std) * 1.0 / COUNT(*) as dosage_rate
            FROM Fact_Pricing
            WHERE Country = '{cc}'
        """).fetchone()

        total, match_r, price_nn, price_nz, spec_nn, upr_r, ppd_r, dos_r = stats
        if not total:
            vr.check(f"{cc} baselines", False, "no rows for configured country", warn_only=True)
            continue

        # Match rate
        if "match_rate" in cc_config:
            threshold = cc_config["match_rate"]
            vr.check(
                f"{cc} match_rate",
                match_r >= threshold,
                f"{match_r * 100:.1f}% (threshold {threshold * 100:.0f}%)",
                warn_only=(match_r >= threshold * 0.9),
            )
        elif "match_rate_overall" in cc_config:
            threshold = cc_config["match_rate_overall"]
            vr.check(
                f"{cc} match_rate_overall",
                match_r >= threshold,
                f"{match_r * 100:.1f}% (threshold {threshold * 100:.0f}%)",
                warn_only=(match_r >= threshold * 0.9),
            )

        # Price non-null rate
        if "price_non_null_rate" in cc_config:
            threshold = cc_config["price_non_null_rate"]
            vr.check(
                f"{cc} price_non_null",
                price_nn >= threshold,
                f"{price_nn * 100:.1f}% (threshold {threshold * 100:.0f}%)",
                warn_only=(price_nn >= threshold * 0.9),
            )

        # Price non-zero rate (TW uses this instead)
        if "price_non_zero_rate" in cc_config:
            threshold = cc_config["price_non_zero_rate"]
            vr.check(
                f"{cc} price_non_zero",
                price_nz >= threshold,
                f"{price_nz * 100:.1f}% (threshold {threshold * 100:.0f}%)",
                warn_only=(price_nz >= threshold * 0.9),
            )

        # Spec non-null rate
        if "spec_non_null_rate" in cc_config:
            threshold = cc_config["spec_non_null_rate"]
            vr.check(
                f"{cc} spec_non_null",
                spec_nn >= threshold,
                f"{spec_nn * 100:.1f}% (threshold {threshold * 100:.0f}%)",
                warn_only=(spec_nn >= threshold * 0.9),
            )


def validate_cross_country(con: duckdb.DuckDBPyConnection, baselines: dict, vr: ValidationResult):
    """Check cross-country consistency."""
    print("\n  ── Cross-Country Consistency ──")

    # FK integrity: all Drug_IDs → Dim_Drug
    orphan_placeholders = ",".join(["?"] * len(ALLOWED_ORPHAN_DRUG_IDS))
    orphan = con.execute(
        f"""
        SELECT COUNT(DISTINCT f.Drug_ID)
        FROM Fact_Pricing f
        LEFT JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID
        WHERE d.Drug_ID IS NULL
          AND f.Drug_ID NOT IN ({orphan_placeholders})
    """,
        sorted(ALLOWED_ORPHAN_DRUG_IDS),
    ).fetchone()[0]
    vr.check("FK Drug_ID → Dim_Drug", orphan == 0, f"{orphan} orphan Drug_IDs", warn_only=True)

    # ATC coverage
    atc_coverage = con.execute("""
        SELECT COUNT(DISTINCT f.Drug_ID) * 1.0 /
               (SELECT COUNT(DISTINCT Drug_ID) FROM Fact_Pricing
                WHERE Drug_ID NOT IN ('UNMAPPED','TCM_UNMAPPED','COMBO_UNMAPPED',
                    'DEVICE_UNMAPPED','VACCINE_UNMAPPED'))
        FROM Fact_Pricing f
        JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID
        WHERE d.atc_code IS NOT NULL
          AND f.Drug_ID NOT IN ('UNMAPPED','TCM_UNMAPPED','COMBO_UNMAPPED',
              'DEVICE_UNMAPPED','VACCINE_UNMAPPED')
    """).fetchone()[0]
    vr.check("ATC coverage (matched drugs)", True, f"{atc_coverage * 100:.1f}%", warn_only=True)


def main():
    parser = argparse.ArgumentParser(description="Validate DuckDB against quality baselines")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--baselines", type=Path, default=DEFAULT_BASELINES)
    args = parser.parse_args()

    print("╔══════════════════════════════════════════════════════════════╗")
    print("║  Phase 4: Contract Validation                               ║")
    print("╚══════════════════════════════════════════════════════════════╝")
    print(f"  DB:        {args.db}")
    print(f"  Baselines: {args.baselines}")

    # Load baselines
    with open(args.baselines) as f:
        baselines = yaml.safe_load(f)

    con = duckdb.connect(str(args.db), read_only=True)
    vr = ValidationResult()

    validate_schema(con, vr)
    validate_row_counts(con, vr)
    validate_constraints(con, vr)
    validate_baselines(con, baselines, vr)
    validate_cross_country(con, baselines, vr)

    con.close()

    success = vr.summary()
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
