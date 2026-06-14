#!/usr/bin/env python3
"""
ETL: 美国 (US_NADAC) Medicaid NADAC — National Average Drug Acquisition Cost
RAW  → data/RAW_DATA/US/-NADAC/nadac-*.csv  (CMS 每周三发布的全表快照)
OUT  → data/WASHED_DATA/002_US_NADAC.csv
来源 → https://data.medicaid.gov/dataset/dfa2ab14-06c2-457a-9e36-5cb6d80f8d93

映射说明：
  - NADAC 按 NDC 一行，是 Medicaid 全国平均药品采购成本基准
  - 与 CMS Medicare Part B (002_US.csv) 是两个独立数据集，独立 schema
  - 一行的有效区间 = [US_effective_date, US_as_of_date]
    · US_effective_date = 该 NDC 价格最近一次变动日（来自 Effective Date 列）
    · US_as_of_date     = 整张表的快照发布日（来自 As of Date 列）
  - Year/Month 取 As of Date（快照口径），与 PBS/CMS Part B/MEDICAM 等其他国家
    "当期有效价" 的语义对齐
  - 后续每周新快照通过 dispatcher 增量并入：同 NDC 同 As of Date 视为同一条观测
  - US_strength 从 NDC Description 派生（保留原 description 全文）
  - US_is_generic 从 Classification for Rate Setting 派生（G→True, B→False, 其他→NA）
"""

import os
import re
import glob
import pandas as pd
import numpy as np
from typing import List, Optional

from common import (
    setup_logger,
    validate_output,
    write_output,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "US", "-NADAC")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_US_NADAC.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "US_NADAC"            # ETL/dispatcher key
COUNTRY_LABEL = "US"            # value written into the Country column
CURRENCY = "USD"
SOURCE = "https://data.medicaid.gov/dataset/dfa2ab14-06c2-457a-9e36-5cb6d80f8d93"

# Dedup keys for incremental merge.
# 同一 NDC 在同一快照日只留一条；同 NDC 不同快照日是不同观测（价格可能未变也可能变了）
DEDUP_KEYS = ["US_ndc", "US_as_of_date", "Year", "Month"]

# Output column order (21 列)
OUTPUT_COLUMNS = [
    "Country", "Currency", "Source", "Year", "Month",
    "original_drug_name", "generic_name_us", "US_strength",
    "US_ndc", "US_nadac_per_unit", "US_pricing_unit",
    "US_effective_date", "US_as_of_date",
    "US_pharmacy_type", "US_otc", "US_explanation_code",
    "US_rate_classification", "US_is_generic",
    "US_generic_nadac_per_unit", "US_generic_effective_date",
    "US_source_file",
]

# Raw header → canonical column rename
COLUMN_MAPPING = {
    "NDC Description": "original_drug_name",
    "NDC": "US_ndc",
    "NADAC Per Unit": "US_nadac_per_unit",
    "Effective Date": "US_effective_date",
    "Pricing Unit": "US_pricing_unit",
    "Pharmacy Type Indicator": "US_pharmacy_type",
    "OTC": "US_otc",
    "Explanation Code": "US_explanation_code",
    "Classification for Rate Setting": "US_rate_classification",
    "Corresponding Generic Drug NADAC Per Unit": "US_generic_nadac_per_unit",
    "Corresponding Generic Drug Effective Date": "US_generic_effective_date",
    "As of Date": "US_as_of_date",
}

# Strength regex:
#   primary unit must be a canonical pharmacy unit (MG/MCG/G/ML/UNIT/MEQ/IU/%/MMOL)
#   so junk like "12HR" / "2WK" in brand names won't match
#   optional /denom (e.g. 100 MG/5 ML, 0.5 MG/ACT)
STRENGTH_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*"
    r"(MG|MCG|G|GM|ML|UNITS?|UNT|MEQ|IU|MMOL|MOL|%)"
    r"(?:\s*/\s*"
    r"(\d+(?:\.\d+)?)?\s*"
    r"(MG|MCG|G|GM|ML|UNITS?|UNT|MEQ|IU|MMOL|MOL|%|ACT|INH|HR|PUFF|DROP|SPRAY|TAB|CAP|EA))?",
    re.IGNORECASE,
)

logger = setup_logger(COUNTRY)


# ─── Helpers ──────────────────────────────────────────────────────────────────
def extract_strength(description: object) -> str:
    """
    Pick the LAST canonical strength token in an NDC description.

    Examples:
      "12HR NASAL DECONGEST ER 120 MG"       -> "120 MG"
      "AMOX-CLAV 875-125 MG TAB"             -> "125 MG"  (last match wins)
      "INSULIN ASPART 100 UNIT/ML SOLN"      -> "100 UNIT/ML"
      "TRIAMCINOLONE 0.1% CREAM"             -> "0.1%"
      "NO STRENGTH HERE"                     -> ""
    """
    if not isinstance(description, str) or not description.strip():
        return ""
    matches = list(STRENGTH_RE.finditer(description))
    if not matches:
        return ""
    # Normalize whitespace inside the matched span
    raw = matches[-1].group(0)
    return re.sub(r"\s+", " ", raw).strip().upper()


def normalize_ndc(s: pd.Series) -> pd.Series:
    """
    Strip whitespace, drop trailing '.0', zero-pad numeric NDCs to 11 digits.
    Preserve non-numeric strings as-is (rare; e.g. test/placeholder values).
    """
    cleaned = s.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    is_numeric = cleaned.str.match(r"^\d+$")
    cleaned = cleaned.where(~is_numeric, cleaned.str.zfill(11))
    return cleaned


def parse_date_iso(s: pd.Series) -> pd.Series:
    """Parse 'mm/dd/yyyy' → 'YYYY-MM-DD' (empty string for unparsable rows)."""
    parsed = pd.to_datetime(s, format="%m/%d/%Y", errors="coerce")
    return parsed.dt.strftime("%Y-%m-%d").fillna("")


def derive_is_generic(s: pd.Series) -> pd.Series:
    """
    Map Classification for Rate Setting to a tri-state generic flag.

    Real-world data carries 4 values (CMS NADAC schema):
      G       → Generic                          → True
      B-ANDA  → Authorized Generic               → True   (ANDA-pathway product, behaves as generic)
      B       → Brand                            → False
      B-BIO   → Brand Biologic                   → False
      O / blank / other → pd.NA
    """
    upper = s.astype(str).str.strip().str.upper()
    is_true = upper.isin(["G", "B-ANDA"])
    is_false = upper.isin(["B", "B-BIO"])
    return pd.Series(
        np.where(is_true, True, np.where(is_false, False, pd.NA)),
        index=s.index,
        dtype="object",
    )


def _process_one_csv(path: str) -> Optional[pd.DataFrame]:
    """Read one NADAC weekly CSV and return the canonical-schema DataFrame."""
    fname = os.path.basename(path)
    logger.info(f"Reading: {fname}")

    try:
        df = pd.read_csv(path, dtype=str, low_memory=False)
    except Exception as e:
        logger.error(f"Failed to read {fname}: {e}")
        return None

    missing_raw = [c for c in COLUMN_MAPPING if c not in df.columns]
    if missing_raw:
        logger.error(f"{fname}: missing raw columns: {missing_raw}")
        return None

    df = df.rename(columns=COLUMN_MAPPING)

    # NDC normalization
    df["US_ndc"] = normalize_ndc(df["US_ndc"])

    # Numeric coercion
    df["US_nadac_per_unit"] = pd.to_numeric(df["US_nadac_per_unit"], errors="coerce")
    df["US_generic_nadac_per_unit"] = pd.to_numeric(
        df["US_generic_nadac_per_unit"], errors="coerce"
    )

    # Dates → ISO
    df["US_effective_date"] = parse_date_iso(df["US_effective_date"])
    df["US_generic_effective_date"] = parse_date_iso(df["US_generic_effective_date"])
    df["US_as_of_date"] = parse_date_iso(df["US_as_of_date"])

    # Year / Month from snapshot anchor (As of Date)
    as_of_dt = pd.to_datetime(df["US_as_of_date"], format="%Y-%m-%d", errors="coerce")
    df["Year"] = as_of_dt.dt.year.astype("Int64")
    df["Month"] = as_of_dt.dt.month.astype("Int64")

    # generic_name_us mirrors original description (NADAC has no separate generic-name column)
    df["generic_name_us"] = df["original_drug_name"]

    # Strength extraction
    df["US_strength"] = df["original_drug_name"].apply(extract_strength)

    # is_generic derivation; preserve raw G/B/O literal in US_rate_classification
    df["US_rate_classification"] = df["US_rate_classification"].astype(str).str.strip().str.upper()
    df["US_is_generic"] = derive_is_generic(df["US_rate_classification"])

    # Constants
    df["Country"] = COUNTRY_LABEL
    df["Currency"] = CURRENCY
    df["Source"] = SOURCE
    df["US_source_file"] = fname

    # Project to canonical schema
    for col in OUTPUT_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    df = df[OUTPUT_COLUMNS]

    # Drop rows that have no NDC or no NADAC price (uninformative)
    before = len(df)
    df = df[df["US_ndc"].astype(str).str.len() > 0]
    df = df[df["US_nadac_per_unit"].notna()]
    dropped = before - len(df)
    if dropped:
        logger.info(f"  Dropped {dropped:,} uninformative rows (no NDC or no price)")

    return df


def process_us_nadac(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process Medicaid NADAC weekly snapshots.

    Args:
        raw_files: Specific NADAC CSV paths (incremental mode). When None,
            scan INPUT_DIR for nadac-*.csv.
        output_path: Output CSV path. Pass None to skip writing.
        mode: "full" writes to disk, "incremental" returns the DataFrame
            (dispatcher handles merging with existing 002_US_NADAC.csv).

    Returns:
        DataFrame with the 21-column canonical schema. Empty DataFrame on
        any failure.
    """
    logger.info(f"Starting {mode} mode processing")

    if raw_files:
        files = [f for f in raw_files if os.path.isfile(f) and f.lower().endswith(".csv")]
    else:
        files = sorted(glob.glob(os.path.join(INPUT_DIR, "nadac-*.csv")))

    if not files:
        logger.error(f"No NADAC CSV files found (input_dir={INPUT_DIR})")
        return pd.DataFrame()

    logger.info(f"Processing {len(files)} file(s)")

    frames: List[pd.DataFrame] = []
    for fp in files:
        d = _process_one_csv(fp)
        if d is not None and not d.empty:
            frames.append(d)

    if not frames:
        logger.error("No data extracted from any NADAC CSV")
        return pd.DataFrame()

    df_final = pd.concat(frames, ignore_index=True)

    # In-batch dedup (same NDC + same snapshot date duplicates within or across files)
    df_final = df_final.drop_duplicates(subset=DEDUP_KEYS, keep="last")
    df_final = df_final.sort_values(
        by=["Year", "Month", "US_ndc"], kind="mergesort"
    ).reset_index(drop=True)

    # Schema enforcement
    for col in OUTPUT_COLUMNS:
        if col not in df_final.columns:
            df_final[col] = pd.NA
    df_final = df_final[OUTPUT_COLUMNS]

    try:
        validate_output(df_final, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    if mode == "full" and output_path:
        write_output(df_final, output_path, COUNTRY, logger)

    logger.info(f"Processed {len(df_final):,} rows x {len(df_final.columns)} columns")
    return df_final


if __name__ == "__main__":
    process_us_nadac()
