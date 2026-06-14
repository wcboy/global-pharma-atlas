#!/usr/bin/env python3
"""
ETL: 台湾 (TW) 健保署药品价格表
RAW  → data/RAW_DATA/TW/*.csv  (supports multiple snapshots)
OUT  → data/WASHED_DATA/002_TW.csv
来源 → data.gov.tw / info.nhi.gov.tw API

映射说明：
  - 20 个中文列 → TW_ 前缀英文列（直接一对一映射）
  - 注入 5 个基础维度列 (Country/Currency/Source/Year/Month)
  - Year/Month 从 TW_Effective_Start_Date (民國紀年) 提取
  - 多文件并集去重：按 (TW_Drug_Code, TW_Effective_Start_Date,
    TW_Effective_End_Date) 联合主键去重，保留所有历史区间
  - 6-month expansion：按生效区间每 6 个月生成一行，End=9991231 截至当前月

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import pandas as pd
import numpy as np
import os
import glob
from datetime import datetime
from typing import List, Optional, Tuple

# Import shared utilities
from common import (
    setup_logger,
    read_csv_with_encoding,
    validate_output,
    write_output,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

RAW_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "TW")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_TW.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "TW"
CURRENCY = "TWD"
SOURCE = "https://data.gov.tw/dataset/23715"

# Deduplication keys for incremental mode — matches dispatcher.DEDUP_KEYS["TW"].
# A TW price record is uniquely identified by (drug code, start, end) because
# the same drug can have multiple historical price intervals.
DEDUP_KEYS = ["TW_Drug_Code", "TW_Effective_Start_Date", "TW_Effective_End_Date"]

# Encoding fallbacks for Taiwanese CSV files (tries UTF first, then Big5 family)
TW_ENCODINGS = ['utf-8', 'utf-8-sig', 'cp950', 'big5']

# 6-month expansion settings
EXPANSION_STEP = 6  # months between generated data points
SENTINEL_RAW = 9991231  # 民國 end-date meaning "still active"

# Column mapping: Chinese header → TW_ prefixed English
COLUMN_MAPPING = {
    '異動':             'TW_Change_Status',
    '藥品代號':         'TW_Drug_Code',
    '藥品英文名稱':     'TW_Drug_Name_EN',
    '藥品中文名稱':     'TW_Drug_Name_ZH',
    '成分':             'TW_Ingredient',
    '規格量':           'TW_Strength',
    '規格單位':         'TW_Unit',
    '單複方':           'TW_Compound_Type',
    '支付價':           'TW_Reimbursement_Price',
    '有效起日':         'TW_Effective_Start_Date',
    '有效迄日':         'TW_Effective_End_Date',
    '藥商':             'TW_Supplier',
    '製造廠名稱':       'TW_Manufacturer',
    '劑型':             'TW_Dosage_Form',
    '藥品分類':         'TW_Drug_Classification',
    '分類分組名稱':     'TW_Classification_Group',
    'ATC代碼':          'TW_ATC_Code',
    '給付規定章節':     'TW_Reimbursement_Regulation',
    '藥品代碼超連結':   'TW_Link_Drug_Code',
    '給付規定章節連結': 'TW_Link_Regulation',
}

# Output column order
OUTPUT_COLUMNS = [
    'Country', 'Currency', 'Source', 'Year', 'Month', 'original_drug_name',
    'TW_Change_Status', 'TW_Drug_Code', 'TW_Drug_Name_EN', 'TW_Drug_Name_ZH',
    'TW_Ingredient', 'TW_Strength', 'TW_Unit', 'TW_Compound_Type',
    'TW_Reimbursement_Price', 'TW_Effective_Start_Date', 'TW_Effective_End_Date',
    'TW_Supplier', 'TW_Manufacturer', 'TW_Dosage_Form',
    'TW_Drug_Classification', 'TW_Classification_Group',
    'TW_ATC_Code', 'TW_Reimbursement_Regulation',
    'TW_Link_Drug_Code', 'TW_Link_Regulation',
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def _try_read_csv(raw_path: str) -> pd.DataFrame:
    """
    Read a TW CSV by trying multiple encodings (utf-8 → utf-8-sig → cp950 → big5).

    Args:
        raw_path: Absolute path to the TW CSV file.

    Returns:
        DataFrame containing the file contents.

    Raises:
        ValueError: If none of the encodings succeed.
    """
    return read_csv_with_encoding(raw_path, encodings=TW_ENCODINGS, logger=logger)


def _roc_to_year_month(val) -> Tuple[Optional[int], Optional[int]]:
    """
    Convert a 民國 YYYMMDD integer to (gregorian_year, month).

    Args:
        val: Value coercible to int representing a minguo-era date.

    Returns:
        Tuple of (year, month) as ints, or (None, None) on parse failure
        or sentinel / invalid month.
    """
    try:
        s = str(int(val)).zfill(7)
        roc_year = int(s[:-4])
        mm = int(s[-4:-2])
        if roc_year >= 999 or mm < 1 or mm > 12:
            return None, None
        return roc_year + 1911, mm
    except (ValueError, TypeError):
        return None, None


def _read_tw_file(filepath: str) -> Optional[pd.DataFrame]:
    """
    Load a single TW CSV file and apply the standard column mapping.

    Drops placeholder 'Unnamed' columns before returning. Returns None on
    read failure so the caller can skip the file instead of aborting.

    Args:
        filepath: Absolute path to the source CSV.

    Returns:
        DataFrame with TW_-prefixed columns, or None on failure.
    """
    filename = os.path.basename(filepath)
    try:
        df = _try_read_csv(filepath)
        df = df.loc[:, ~df.columns.str.contains('^Unnamed')]
        rename_map = {k: v for k, v in COLUMN_MAPPING.items() if k in df.columns}
        df.rename(columns=rename_map, inplace=True)
        return df
    except Exception as e:
        logger.error(f"Error reading {filename}: {e}")
        return None


def _load_and_merge_raw(filepaths: List[str]) -> pd.DataFrame:
    """
    Load and merge the given TW CSV files, deduplicating by composite key.

    Dedup key: (TW_Drug_Code, TW_Effective_Start_Date, TW_Effective_End_Date).
    When duplicates exist across snapshots, keep the first occurrence
    (the data for a given composite key should be identical).

    Args:
        filepaths: List of absolute paths to TW CSV files.

    Returns:
        Merged, deduplicated DataFrame. Empty DataFrame if no file could
        be read.

    Raises:
        ValueError: If the merged DataFrame is missing any DEDUP_KEYS column.
    """
    logger.info(f"Found {len(filepaths)} files")

    frames: List[pd.DataFrame] = []
    for f in filepaths:
        df = _read_tw_file(f)
        if df is not None and not df.empty:
            frames.append(df)
            logger.info(f"  {os.path.basename(f)}: {len(df)} rows")
        else:
            logger.warning(f"  {os.path.basename(f)}: skipped")

    if not frames:
        logger.error("No usable data from provided files")
        return pd.DataFrame()

    merged = pd.concat(frames, ignore_index=True)
    before = len(merged)

    # Ensure dedup key columns exist
    for col in DEDUP_KEYS:
        if col not in merged.columns:
            raise ValueError(f"[{COUNTRY}] Missing dedup key column after merge: {col}")

    merged.drop_duplicates(subset=DEDUP_KEYS, keep='first', inplace=True)
    after = len(merged)
    logger.info(f"Merge dedup: {before:,} -> {after:,} rows (removed {before - after:,} dupes)")

    return merged


def _expand_6month(df: pd.DataFrame) -> pd.DataFrame:
    """
    Expand each price period into rows spaced at 6-month intervals.

    For a period [start, end], emit data points at start, start+6m,
    start+12m, ... up to end. Sentinel end date 9991231 is capped at the
    current month so "still active" records appear up to present.

    Args:
        df: DataFrame with TW_Effective_Start_Date / End_Date columns
            holding 民國 YYYMMDD integers.

    Returns:
        Expanded DataFrame with fresh Year / Month columns set from the
        generated data points.
    """
    now = datetime.now()
    cap_year, cap_month = now.year, now.month

    n = len(df)
    start_raw = df['TW_Effective_Start_Date'].values
    end_raw = df['TW_Effective_End_Date'].values

    # Parse minguo dates vectorized
    start_str = np.array([str(int(v)).zfill(7) for v in start_raw])
    start_y = np.array([int(s[:-4]) + 1911 for s in start_str])
    start_m = np.array([int(s[-4:-2]) for s in start_str])

    end_str = np.array([str(int(v)).zfill(7) for v in end_raw])
    end_y = np.array([int(s[:-4]) + 1911 for s in end_str])
    end_m = np.array([int(s[-4:-2]) for s in end_str])

    # Cap sentinel dates
    is_sentinel = (end_raw.astype(int) == SENTINEL_RAW)
    end_y[is_sentinel] = cap_year
    end_m[is_sentinel] = cap_month

    # Build expanded rows
    all_indices: List[int] = []
    all_years: List[int] = []
    all_months: List[int] = []

    for i in range(n):
        sy, sm = int(start_y[i]), int(start_m[i])
        ey, em = int(end_y[i]), int(end_m[i])
        abs_start = sy * 12 + sm - 1
        abs_end = ey * 12 + em - 1

        if abs_start > abs_end:
            continue

        offset = 0
        last_month = None
        while abs_start + offset <= abs_end:
            abs_month = abs_start + offset
            all_indices.append(i)
            all_years.append(abs_month // 12)
            all_months.append(abs_month % 12 + 1)
            last_month = abs_month
            offset += EXPANSION_STEP

        # Ensure the exact end month is included if the loop missed it
        if last_month is not None and last_month < abs_end:
            all_indices.append(i)
            all_years.append(abs_end // 12)
            all_months.append(abs_end % 12 + 1)

    total = len(all_indices)
    logger.info(f"6-month expansion: {n:,} -> {total:,} rows ({total / max(n, 1):.1f}x)")

    result = df.iloc[all_indices].reset_index(drop=True)
    result['Year'] = all_years
    result['Month'] = all_months
    return result


def _extract_year_month(df: pd.DataFrame) -> pd.DataFrame:
    """
    Populate Year / Month columns from TW_Effective_Start_Date.

    Rows whose minguo start date fails to parse are filled with the
    current year/month as a fallback.

    Args:
        df: DataFrame containing TW_Effective_Start_Date.

    Returns:
        Same DataFrame with integer Year / Month columns.
    """
    if 'TW_Effective_Start_Date' not in df.columns:
        now = datetime.now()
        df['Year'] = now.year
        df['Month'] = now.month
        return df

    parsed = df['TW_Effective_Start_Date'].apply(
        lambda v: pd.Series(_roc_to_year_month(v), index=['_year', '_month'])
    )
    df['Year'] = parsed['_year']
    df['Month'] = parsed['_month']

    null_mask = df['Year'].isna()
    if null_mask.any():
        now = datetime.now()
        logger.warning(f"{null_mask.sum()} rows could not extract year/month, "
                       f"fallback: {now.year}-{now.month:02d}")
        df.loc[null_mask, 'Year'] = now.year
        df.loc[null_mask, 'Month'] = now.month

    df['Year'] = df['Year'].astype(int)
    df['Month'] = df['Month'].astype(int)
    logger.info(f"Extracted year/month from Effective_Start_Date: "
                f"{df['Year'].min()}-{df['Year'].max()}")
    return df


def _discover_raw_files() -> List[str]:
    """
    Discover every TW raw CSV to process in full mode.

    Scans RAW_DIR for all *.csv files (supports multiple snapshots).

    Returns:
        Sorted list of absolute file paths.
    """
    return sorted(glob.glob(os.path.join(RAW_DIR, "*.csv")))


def _finalize_output(df: pd.DataFrame) -> pd.DataFrame:
    """
    Inject base dimensions, ensure schema, and apply 6-month expansion.

    Args:
        df: Merged, deduplicated DataFrame with TW_-prefixed columns.

    Returns:
        DataFrame in final OUTPUT_COLUMNS order, post-expansion.
    """
    # Inject base dimensions
    df.insert(0, 'Source', SOURCE)
    df.insert(0, 'Currency', CURRENCY)
    df.insert(0, 'Country', COUNTRY)
    df['original_drug_name'] = df.get('TW_Drug_Name_EN', None)

    # Ensure all output columns exist
    for col in OUTPUT_COLUMNS:
        if col not in df.columns:
            df[col] = None

    df = df[OUTPUT_COLUMNS]

    # 6-month expansion
    df = _expand_6month(df)
    df = df[OUTPUT_COLUMNS]
    return df


def process_tw(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process Taiwan NHI drug price data.

    Supports two modes:
    - full: Scan all CSVs under RAW_DIR, build the DataFrame, and (if
      output_path is truthy) write to CSV.
    - incremental: Process only the given raw_files and return the
      DataFrame without writing; the dispatcher handles the merge against
      existing output using DEDUP_KEYS.

    Args:
        raw_files: Specific files to process. When provided, only those
            files are loaded (used by dispatcher for incremental runs).
        output_path: Output CSV path. Pass None to skip writing entirely
            (the dispatcher uses this to handle output itself).
        mode: "full" to write output to disk, "incremental" to only
            return the DataFrame.

    Returns:
        DataFrame with the standard TW output columns. Empty DataFrame
        on total failure.
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine file list
    if raw_files:
        filepaths = list(raw_files)
    else:
        filepaths = _discover_raw_files()

    if not filepaths:
        logger.error(f"No input files found in {RAW_DIR}")
        return pd.DataFrame()

    # Load, merge, dedup
    merged = _load_and_merge_raw(filepaths)
    if merged.empty:
        logger.error("No data to process")
        return pd.DataFrame()

    # Extract Year/Month from 民國 start date
    merged = _extract_year_month(merged)

    # Inject base dims, ensure schema, expand 6-monthly
    merged = _finalize_output(merged)

    # Validate
    try:
        validate_output(merged, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    # Write output (full mode only, and only if a path was given)
    if mode == "full" and output_path:
        write_output(merged, output_path, COUNTRY, logger)

    logger.info(f"Processed {len(merged):,} rows x {len(merged.columns)} columns")
    return merged


if __name__ == "__main__":
    process_tw()
