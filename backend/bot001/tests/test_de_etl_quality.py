# -*- coding: utf-8 -*-
"""
DE ETL output quality checks against data/WASHED_DATA/002_DE.csv.

These tests validate the end-to-end pipeline (PDF parse → dedup → CSV) by
asserting properties that should hold on the final artifact regardless of the
specific PDFs present:

  - schema / critical-column fill rates
  - primary key uniqueness (PZN, Year, Month)
  - PZN format
  - Stufe in the known level code set
  - group label quality (no footer bleed, no "Gruppe N M" trailing-digit)
  - price parseability distribution
  - time coverage (≥ one full year present)

The tests only assert ratios / bounds, not absolute counts, so they stay valid
as new monthly PDFs land.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import pytest

BOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT / "etl"))

from price_policy_fact_de import (  # noqa: E402
    OUTPUT_COLUMNS,
    LEVEL_CODES,
    DOSAGE_FORMS,
    RE_PZN,
)

CSV_PATH = BOT / "data" / "WASHED_DATA" / "002_DE.csv"


# ─── Fixtures ────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def de_df() -> pd.DataFrame:
    """Load the full DE washed CSV once per test module."""
    if not CSV_PATH.exists():
        pytest.skip(f"{CSV_PATH} not found; run `python3 etl/price_policy_fact_de.py` first")
    # dtype=str keeps PZN leading zeros and lets us decide numeric parsing per column
    df = pd.read_csv(CSV_PATH, dtype=str, encoding="utf-8-sig", low_memory=False)
    return df


# ─── 1. Schema & volume ──────────────────────────────────────────────────────
def test_schema_matches_declared_columns(de_df: pd.DataFrame):
    """CSV header must equal OUTPUT_COLUMNS exactly (same names, same order)."""
    assert list(de_df.columns) == OUTPUT_COLUMNS


def test_row_volume_is_plausible(de_df: pd.DataFrame):
    """Post-dedup the corpus should be ~1M rows (100+ monthlies, half
    collapsed by day-aware dedup). A drop below 800k signals regression."""
    assert len(de_df) >= 800_000, f"only {len(de_df):,} rows — suspicious"


# ─── 2. Critical column fill rates ───────────────────────────────────────────
@pytest.mark.parametrize("col", ["Country", "Currency", "Source", "Year", "Month", "DE_PZN"])
def test_required_column_100_percent_filled(de_df: pd.DataFrame, col: str):
    """These columns must be populated on every row."""
    null_count = de_df[col].isna().sum() + (de_df[col] == "").sum()
    assert null_count == 0, f"{col} has {null_count:,} empty rows"


def test_country_currency_source_are_constant(de_df: pd.DataFrame):
    assert de_df["Country"].unique().tolist() == ["DE"]
    assert de_df["Currency"].unique().tolist() == ["EUR"]
    sources = de_df["Source"].unique().tolist()
    assert len(sources) == 1 and "festbetraege" in sources[0].lower()


# ─── 3. PZN format & primary key uniqueness ──────────────────────────────────
def test_pzn_format(de_df: pd.DataFrame):
    """Every DE_PZN should match RE_PZN (7-8 digits)."""
    bad = de_df[~de_df["DE_PZN"].astype(str).str.match(RE_PZN)]
    assert len(bad) == 0, (
        f"{len(bad):,} rows have malformed PZN. samples:\n"
        f"{bad['DE_PZN'].head(5).tolist()}"
    )


def test_primary_key_unique(de_df: pd.DataFrame):
    """(DE_PZN, Year, Month) must be unique after dedup."""
    dup_mask = de_df.duplicated(subset=["DE_PZN", "Year", "Month"], keep=False)
    dup_count = dup_mask.sum()
    assert dup_count == 0, (
        f"{dup_count:,} duplicate (PZN, Year, Month) rows survived dedup. "
        f"First 3:\n{de_df[dup_mask].head(3)[['DE_PZN','Year','Month']]}"
    )


# ─── 4. Time coverage ────────────────────────────────────────────────────────
def test_year_coverage(de_df: pd.DataFrame):
    """Expect at least 2 distinct years in the corpus (we have 2023-2026)."""
    years = sorted(de_df["Year"].unique())
    assert len(years) >= 2, f"only years {years} present"


def test_month_values_valid(de_df: pd.DataFrame):
    """Month must be in 01..12 (zero-padded or integer)."""
    months = de_df["Month"].astype(str).str.zfill(2).unique()
    valid = {f"{m:02d}" for m in range(1, 13)}
    invalid = set(months) - valid
    assert not invalid, f"invalid months: {invalid}"


# ─── 5. Stufe (DE_level) value domain ────────────────────────────────────────
def test_stufe_in_known_codes(de_df: pd.DataFrame):
    """DE_level should be empty or one of LEVEL_CODES."""
    non_null = de_df["DE_level"].dropna()
    non_null = non_null[non_null != ""]
    if non_null.empty:
        pytest.skip("no DE_level values filled")
    unknown = set(non_null.unique()) - set(LEVEL_CODES)
    assert not unknown, f"unknown Stufe codes: {sorted(unknown)}"


def test_stufe_fill_rate(de_df: pd.DataFrame):
    """At least 95% of rows should have a Stufe value — the Festbeträge PDFs
    always carry one per drug."""
    fill = (de_df["DE_level"].fillna("").astype(str) != "").mean()
    assert fill >= 0.95, f"DE_level fill rate {fill:.1%} too low"


# ─── 6. Group label (DE_fixed_amount_group) quality ──────────────────────────
_RE_FOOTER_BLEED = re.compile(r"\d{2}\.\d{2}\.\d{4}|Stand:")
_RE_TRAILING_DIGIT = re.compile(r"Gruppe \d+\s+\d")


def test_group_label_no_footer_bleed(de_df: pd.DataFrame):
    """Fixed-envelope caps should block 'Stand: 01.01.YYYY' from the label."""
    groups = de_df["DE_fixed_amount_group"].fillna("")
    bad = groups[groups.str.contains(_RE_FOOTER_BLEED, regex=True)]
    assert len(bad) == 0, (
        f"{len(bad):,} rows have date/footer text in group label. samples:\n"
        f"{bad.value_counts().head(3)}"
    )


def test_group_label_no_trailing_digit_pattern(de_df: pd.DataFrame):
    """Stufe-separation heuristic should prevent 'Gruppe 1 2' collisions."""
    groups = de_df["DE_fixed_amount_group"].fillna("")
    bad = groups[groups.str.contains(_RE_TRAILING_DIGIT, regex=True)]
    assert len(bad) == 0, (
        f"{len(bad):,} rows have 'Gruppe N M' trailing-digit collision. samples:\n"
        f"{bad.value_counts().head(3)}"
    )


def test_group_label_fill_rate(de_df: pd.DataFrame):
    """Every drug row should belong to a Festbetragsgruppe (≥99%)."""
    fill = (de_df["DE_fixed_amount_group"].fillna("").astype(str) != "").mean()
    assert fill >= 0.99, f"DE_fixed_amount_group fill rate {fill:.1%}"


def test_group_label_mostly_canonical(de_df: pd.DataFrame):
    """Majority of groups should carry the canonical 'Gruppe N' suffix.

    Some compact single-Wirkstoff groups render without the suffix in the
    source PDF; we accept a minority (≤10%) of such cases per BfArM rendering.
    """
    groups = de_df["DE_fixed_amount_group"].fillna("")
    with_gruppe = groups.str.contains("Gruppe", regex=False).mean()
    assert with_gruppe >= 0.90, (
        f"only {with_gruppe:.1%} of groups contain 'Gruppe N'. "
        f"Check wrap-envelope / label extraction regressions."
    )


# ─── 7. Price columns parseability ───────────────────────────────────────────
@pytest.mark.parametrize(
    "col", ["DE_fixed_amount", "DE_pharmacy_sales_price", "DE_diff_amount"]
)
def test_price_columns_mostly_numeric(de_df: pd.DataFrame, col: str):
    """≥80% of rows should parse as float. clean_price handles German notation."""
    parsed = pd.to_numeric(de_df[col], errors="coerce")
    rate = parsed.notna().mean()
    assert rate >= 0.80, f"{col} only {rate:.1%} parseable as numeric"


def test_fixed_amount_range_plausible(de_df: pd.DataFrame):
    """Fixed amount should be positive and under €10,000 (upper 99.9% percentile check)."""
    prices = pd.to_numeric(de_df["DE_fixed_amount"], errors="coerce").dropna()
    assert (prices >= 0).mean() >= 0.99, "too many negative fixed amounts"
    assert prices.quantile(0.999) < 10_000, "extreme outliers in fixed_amount"


# ─── 8. Dosage form whitelist coverage ───────────────────────────────────────
def test_dosage_form_whitelist_majority(de_df: pd.DataFrame):
    """≥80% of dosage forms should be in the DOSAGE_FORMS whitelist.

    The remainder falls through the short-uppercase heuristic; that's by design
    but a sudden drop below the threshold signals a new rendering pattern.
    """
    dosages = de_df["DE_dosage_form"].fillna("").astype(str).str.strip(",").str.strip()
    filled = dosages[dosages != ""]
    if filled.empty:
        pytest.skip("no dosage form values")
    whitelisted = filled.isin(DOSAGE_FORMS).mean()
    assert whitelisted >= 0.80, (
        f"only {whitelisted:.1%} dosage forms in whitelist; "
        f"top unknown:\n{filled[~filled.isin(DOSAGE_FORMS)].value_counts().head(5)}"
    )
