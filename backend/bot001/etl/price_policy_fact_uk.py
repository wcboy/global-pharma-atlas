#!/usr/bin/env python3
"""
ETL: 英国 (UK) NHS Drug Tariff
RAW  → data/RAW_DATA/UK/tariff.csv
OUT  → data/WASHED_DATA/002_UK.csv
来源 → openprescribing.net/tariff/

映射说明：
  RAW 8 列 → 14 列
  - vmpp → UK_strength (正则提取) + UK_pack_spec (正则提取) + generic_name_uk (药名)
  - price_pence → UK_price_gbp (÷100)
  - date → year, month
  - 其余直接映射

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import os
import re

import pandas as pd

# Import shared utilities
from common import (
    read_csv_with_encoding,
    setup_logger,
    validate_output,
    write_output,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

INPUT_FILE = os.path.join(BOT_DIR, "data", "RAW_DATA", "UK", "tariff.csv")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_UK.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "UK"
CURRENCY = "GBP"
SOURCE = "https://openprescribing.net/tariff/"

# Deduplication keys for incremental mode
DEDUP_KEYS = ["UK_vmpp_id", "Year", "Month"]

# Encoding fallbacks for UK CSV files
UK_ENCODINGS = ["utf-8", "utf-8-sig", "latin-1", "iso-8859-1"]

# Output column order
OUTPUT_COLUMNS = [
    "Country",
    "Currency",
    "Source",
    "Year",
    "Month",
    "original_drug_name",
    "generic_name_uk",
    "UK_strength",
    "UK_pack_spec",
    "UK_price_gbp",
    "UK_pack_size_raw",
    "UK_concession",
    "UK_product_id",
    "UK_tariff_category",
    "UK_vmpp_id",
]

# Column mapping from raw CSV to output columns
COLUMN_MAPPING = {
    "vmpp": "generic_name_uk",
    "pack_size": "UK_pack_size_raw",
    "concession": "UK_concession",
    "product": "UK_product_id",
    "tariff_category": "UK_tariff_category",
    "vmpp_id": "UK_vmpp_id",
}

# 强度单位正则（排除包装相关数字）
STRENGTH_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*"
    r"(mg|g|mcg|microgram|micrograms|nanogram|nanograms|ml|%|iu|unit|units|mmol)"
    r"(?:/(\d+(?:\.\d+)?)\s*(mg|g|mcg|ml|%))?",
    re.IGNORECASE,
)

# 包装规格正则（末尾的数字+单位）
PACK_SPEC_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*"
    r"(tablet|tablets|capsule|capsules|ml|dose|doses|sachet|sachets|"
    r"patch|patches|vial|vials|ampoule|ampoules|suppository|suppositories|"
    r"pessary|pessaries|applicator|unit dose|strip|strips|pack|"
    r"pre-filled syringe|pre-filled pen|inhaler|cartridge|"
    r"blister|blisters|lozenge|lozenges|pastille|pastilles|"
    r"enema|tube|dropper|diaphragm|"
    r"piece|pieces|device|devices|pre-filled disposable injection|"
    r"gram|g)\b",
    re.IGNORECASE,
)


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def extract_strength(name: str) -> str:
    """
    Extract strength information from drug name.

    Parses drug names to find strength components like "10mg", "500mg/5ml", etc.

    Args:
        name: Drug name string (typically vmpp field)

    Returns:
        Extracted strength string (e.g., "10mg", "500mg/5ml") or empty string
    """
    if pd.isna(name):
        return ""
    matches = STRENGTH_PATTERN.findall(str(name))
    if not matches:
        return ""
    # Take first match
    m = matches[0]
    result = f"{m[0]}{m[1]}"
    if m[2]:
        result += f"/{m[2]}{m[3]}"
    return result


def extract_pack_spec(name: str) -> str:
    """
    Extract pack specification from end of drug name.

    Parses drug names to find pack size components like "28 tablets", "100ml", etc.

    Args:
        name: Drug name string (typically vmpp field)

    Returns:
        Extracted pack specification string (e.g., "28 tablets") or empty string
    """
    if pd.isna(name):
        return ""
    matches = PACK_SPEC_PATTERN.findall(str(name))
    if not matches:
        return ""
    # Take last match (pack spec is typically at end of name)
    m = matches[-1]
    return f"{m[0]} {m[1]}"


def _read_uk_file(filepath: str) -> pd.DataFrame | None:
    """
    Read the UK tariff CSV file with encoding fallback.

    Args:
        filepath: Path to the CSV file

    Returns:
        DataFrame with file contents, or None if reading failed
    """
    filename = os.path.basename(filepath)

    try:
        df = read_csv_with_encoding(filepath, encodings=UK_ENCODINGS, logger=None)
        logger.info(f"Read {filename}: {len(df)} rows, {len(df.columns)} columns")
        return df
    except Exception as e:
        logger.error(f"Error reading {filename}: {e}")
        return None


def _transform_data(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply all transformations to the raw UK data.

    Transforms include:
    - Extract Year/Month from date column
    - Extract strength and pack_spec from vmpp
    - Convert price from pence to GBP
    - Apply column mappings

    Args:
        df: Raw DataFrame from CSV

    Returns:
        Transformed DataFrame with output columns
    """
    # Extract year/month from date column
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["Year"] = df["date"].dt.year.astype("Int64")
    df["Month"] = df["date"].dt.month.astype("Int64")

    # Extract strength and pack_spec from vmpp
    df["UK_strength"] = df["vmpp"].apply(extract_strength)
    df["UK_pack_spec"] = df["vmpp"].apply(extract_pack_spec)

    # Price conversion: pence -> GBP
    df["UK_price_gbp"] = pd.to_numeric(df["price_pence"], errors="coerce") / 100.0

    # Apply column mapping
    for src_col, tgt_col in COLUMN_MAPPING.items():
        if src_col in df.columns:
            df[tgt_col] = df[src_col]

    # Preserve original drug name
    df["original_drug_name"] = df["vmpp"]

    return df


def _inject_base_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add Country, Currency, Source columns and reorder.

    Args:
        df: DataFrame to transform

    Returns:
        DataFrame with base columns injected at the front
    """
    df.insert(0, "Source", SOURCE)
    df.insert(0, "Currency", CURRENCY)
    df.insert(0, "Country", COUNTRY)
    return df


def _reorder_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Reorder columns to match expected output format.

    Places base columns first, then UK-specific columns.

    Args:
        df: DataFrame to reorder

    Returns:
        DataFrame with columns in standard order
    """
    # Ensure all output columns exist
    for col in OUTPUT_COLUMNS:
        if col not in df.columns:
            df[col] = None

    return df[OUTPUT_COLUMNS]


def process_uk(
    raw_files: list[str] = None, output_path: str = OUTPUT_FILE, mode: str = "full"
) -> pd.DataFrame:
    """
    Process UK NHS Drug Tariff data.

    Supports two modes:
    - full: Process the main tariff.csv file, write to output_path
    - incremental: Process specific raw_files, return DataFrame without writing
                   (dispatcher handles merging with existing data)

    Args:
        raw_files: List of specific files to process (incremental mode).
                   If None, processes INPUT_FILE.
        output_path: Output CSV path. If None, skips writing.
        mode: "full" to write output, "incremental" to return DataFrame only.

    Returns:
        DataFrame containing processed data
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine input file(s)
    if raw_files:
        # Incremental mode: process specific files
        input_files = raw_files
    else:
        # Full mode: process main input file
        input_files = [INPUT_FILE]

    all_dfs = []
    for filepath in input_files:
        df = _read_uk_file(filepath)
        if df is not None and not df.empty:
            df = _transform_data(df)
            all_dfs.append(df)

    if not all_dfs:
        logger.error("No data to process")
        return pd.DataFrame()

    merged = pd.concat(all_dfs, ignore_index=True)

    # Inject base columns
    merged = _inject_base_columns(merged)

    # Reorder columns
    merged = _reorder_columns(merged)

    # Validate output
    try:
        validate_output(merged, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    # Write output (full mode only)
    if mode == "full" and output_path:
        write_output(merged, output_path, COUNTRY, logger)

    logger.info(f"Processed {len(merged):,} rows x {len(merged.columns)} columns")
    return merged


if __name__ == "__main__":
    process_uk()
