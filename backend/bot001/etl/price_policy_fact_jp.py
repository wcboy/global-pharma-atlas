#!/usr/bin/env python3
"""
ETL: 日本 (JP) 厚生劳动省药价基准
RAW  → data/RAW_DATA/JP/Washed/*.csv  (utf-8-sig 或 shift_jis)
OUT  → data/WASHED_DATA/002_JP.csv
来源 → www.mhlw.go.jp

映射说明：
  - Washed 目录含预清洗的 CSV（从原始 xls 转换）
  - 选取列索引 [0,1,2,3,4,7,8,9,10,11,12,13,14] → 13 列
  - 日期: 日本年号 (R/H/S + 年.月.日) → ISO 日期
  - 布尔: ○ → 1, 其他 → 0
  - 文件名 tpYYYYMMDD → 提取 year/month

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import pandas as pd
import os
import re
import glob
from typing import List, Optional

# Import shared utilities
from common import (
    setup_logger,
    read_csv_with_encoding,
    validate_output,
    write_output,
    inject_base_columns,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "JP", "Washed")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_JP.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "JP"
CURRENCY = "JPY"
SOURCE = "www.mhlw.go.jp"

# Deduplication keys for incremental mode
DEDUP_KEYS = ["JP_DrugCode", "Year", "Month"]

# Encoding fallbacks for Japanese CSV files
JP_ENCODINGS = ["utf-8-sig", "shift_jis", "cp932", "utf-8", "latin-1"]

# Selected column indices and corresponding names
SELECTED_INDICES = [0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14]
COLUMN_NAMES = [
    "JP_Category",
    "JP_DrugCode",
    "JP_IngredientName",
    "JP_Specification",
    "JP_PharmacopoeiaFlag",
    "JP_ProductName",
    "JP_Manufacturer",
    "JP_GenericRewardType",
    "JP_OriginalGenericClass",
    "JP_HasGenericFlag",
    "JP_Price",
    "JP_TransitionalLimitDate",
    "JP_Remarks",
]

# Output column order
OUTPUT_COLUMNS = [
    "Country",
    "Currency",
    "Source",
    "Year",
    "Month",
    "original_drug_name",
] + COLUMN_NAMES


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def convert_japanese_date(date_str) -> Optional[str]:
    """
    Convert Japanese era date (R4.3.31) to ISO date (2022-03-31).

    Supports:
    - R: Reiwa (令和) starting 2019
    - H: Heisei (平成) starting 1989
    - S: Showa (昭和) starting 1926

    Args:
        date_str: Date string in Japanese era format

    Returns:
        ISO date string (YYYY-MM-DD) or None if invalid
    """
    if pd.isna(date_str) or str(date_str).strip() == "":
        return None
    date_str = str(date_str).replace("まで", "").strip()
    match = re.match(r"([RHS])(\d+)\.(\d+)\.(\d+)", date_str)
    if not match:
        return None
    era, year, month, day = match.groups()
    year = int(year)
    if era == "R":
        year += 2018  # 令和
    elif era == "H":
        year += 1988  # 平成
    elif era == "S":
        year += 1925  # 昭和
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _extract_ym_from_filename(filename: str) -> Optional[tuple]:
    """
    Extract year and month from Japanese CSV filename.

    Filename format: tpYYYYMMDD.csv

    Args:
        filename: CSV filename to parse

    Returns:
        Tuple of (year, month) as integers, or None if not found
    """
    ym = re.search(r"tp(\d{4})(\d{2})", filename)
    if not ym:
        return None
    year, month = ym.groups()
    return int(year), int(month)


def _read_jp_file(filepath: str) -> Optional[pd.DataFrame]:
    """
    Read a single Japanese CSV file with encoding fallback.

    Japanese files are typically in utf-8-sig or shift_jis encoding.
    Extracts specific columns by index and renames to standard names.

    Args:
        filepath: Path to the CSV file

    Returns:
        DataFrame with cleaned columns, or None if reading failed
    """
    filename = os.path.basename(filepath)

    try:
        # Try multiple encodings
        df = read_csv_with_encoding(filepath, encodings=JP_ENCODINGS, logger=None)

        if len(df.columns) < 15:
            logger.warning(f"{filename}: insufficient columns ({len(df.columns)})")
            return None

        # Select specific columns by index and rename
        df_clean = df.iloc[:, SELECTED_INDICES].copy()
        df_clean.columns = COLUMN_NAMES

        return df_clean

    except Exception as e:
        logger.error(f"Error reading {filename}: {e}")
        return None


def _load_all_raw_files(input_dir: str = INPUT_DIR) -> pd.DataFrame:
    """
    Load and merge all tp*.csv files from the input directory.

    Extracts year/month from filename and applies column transformations.

    Args:
        input_dir: Directory containing tp*.csv files

    Returns:
        Merged DataFrame with all files, or empty DataFrame if none found
    """
    csv_files = sorted(glob.glob(os.path.join(input_dir, "tp*.csv")))

    if not csv_files:
        logger.error("No CSV files found")
        return pd.DataFrame()

    logger.info(f"Found {len(csv_files)} files")
    all_dfs = []

    for filepath in csv_files:
        filename = os.path.basename(filepath)

        # Extract year/month from filename
        ym_info = _extract_ym_from_filename(filename)
        if not ym_info:
            logger.warning(f"Cannot extract date from {filename}, skipping")
            continue

        file_year, file_month = ym_info

        # Read the file
        df = _read_jp_file(filepath)

        if df is not None and not df.empty:
            df["Year"] = file_year
            df["Month"] = file_month
            # Preserve original drug name (product name)
            df["original_drug_name"] = df.get("JP_ProductName", None)

            # Apply transformations
            df["JP_TransitionalLimitDate"] = df["JP_TransitionalLimitDate"].apply(
                convert_japanese_date
            )
            df["JP_HasGenericFlag"] = df["JP_HasGenericFlag"].apply(
                lambda x: 1 if str(x).strip() == "○" else 0
            )

            all_dfs.append(df)
            logger.info(f"  {filename}: {len(df)} rows, {file_year}-{file_month:02d}")
        else:
            logger.warning(f"  {filename}: empty data")

    if not all_dfs:
        logger.error("No usable data from any file")
        return pd.DataFrame()

    merged = pd.concat(all_dfs, ignore_index=True)
    return merged


# NOTE: local _inject_base_columns removed in B6; call sites now use
# common.inject_base_columns(df, COUNTRY, CURRENCY, SOURCE) directly.


def _reorder_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Reorder columns to match expected output format.

    Places base columns first, then JP-specific columns.

    Args:
        df: DataFrame to reorder

    Returns:
        DataFrame with columns in standard order
    """
    base_cols = ["Country", "Currency", "Source", "Year", "Month", "original_drug_name"]
    other_cols = [c for c in df.columns if c not in base_cols]

    # Ensure all base columns exist
    for col in base_cols:
        if col not in df.columns:
            df[col] = None

    return df[base_cols + other_cols]


def process_jp(
    raw_files: List[str] = None, output_path: str = OUTPUT_FILE, mode: str = "full"
) -> pd.DataFrame:
    """
    Process Japanese MHLW drug pricing data.

    Supports two modes:
    - full: Process all files in INPUT_DIR, write to output_path
    - incremental: Process specific raw_files, return DataFrame without writing
                   (dispatcher handles merging with existing data)

    Args:
        raw_files: List of specific files to process (incremental mode).
                   If None, processes all files in INPUT_DIR.
        output_path: Output CSV path. If None, skips writing.
        mode: "full" to write output, "incremental" to return DataFrame only.

    Returns:
        DataFrame containing processed data
    """
    logger.info(f"Starting {mode} mode processing")

    # Load data
    if raw_files:
        # Incremental mode: process specific files
        all_dfs = []
        for filepath in raw_files:
            filename = os.path.basename(filepath)
            ym_info = _extract_ym_from_filename(filename)
            if not ym_info:
                logger.warning(f"Cannot extract date from {filename}, skipping")
                continue

            file_year, file_month = ym_info
            df = _read_jp_file(filepath)

            if df is not None and not df.empty:
                df["Year"] = file_year
                df["Month"] = file_month
                df["original_drug_name"] = df.get("JP_ProductName", None)
                df["JP_TransitionalLimitDate"] = df["JP_TransitionalLimitDate"].apply(
                    convert_japanese_date
                )
                df["JP_HasGenericFlag"] = df["JP_HasGenericFlag"].apply(
                    lambda x: 1 if str(x).strip() == "○" else 0
                )
                all_dfs.append(df)
                logger.info(f"  {filename}: {len(df)} rows")

        if not all_dfs:
            logger.error("No usable data from provided files")
            return pd.DataFrame()

        merged = pd.concat(all_dfs, ignore_index=True)
    else:
        # Full mode: load all files
        merged = _load_all_raw_files()

    if merged.empty:
        logger.error("No data to process")
        return pd.DataFrame()

    # Inject base columns
    merged = inject_base_columns(merged, COUNTRY, CURRENCY, SOURCE)

    # Reorder columns
    merged = _reorder_columns(merged)

    # Enforce declared schema — drops stray columns, backfills missing ones
    for col in OUTPUT_COLUMNS:
        if col not in merged.columns:
            merged[col] = pd.NA
    merged = merged[OUTPUT_COLUMNS]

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
    process_jp()
