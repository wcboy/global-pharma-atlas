#!/usr/bin/env python3
"""
ETL: 加拿大 BC 省 (CA_BC) — PharmaCare Plan Drug Data File (PDDF)
RAW  → data/RAW_DATA/CA/pddf/*.csv  (supports multiple snapshots)
OUT  → data/WASHED_DATA/002_CA_BC.csv
来源 → https://www2.gov.bc.ca/.../downloadable-drug-data-files

映射说明：
  - 31 个原始列 → CA_BC_ 前缀英文列（直接一对一映射）
  - 注入 5 个基础维度列 (Country/Currency/Source/Year/Month)
  - 多快照并集去重：按 (DIN/PIN, Plan, Rec Eff Date) 联合主键去重
  - 6-month expansion：按 [Rec Eff Date, Rec End Date] 区间每 6 个月打一个点
    Sentinel End Date 40001230 截断到当前月，首尾点始终保留
  - 添加 CA_BC_Is_Benefit 标记列 (Plan != 'NB')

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
    validate_output,
    write_output,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

RAW_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "CA", "pddf")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_CA_BC.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "CA_BC"
CURRENCY = "CAD"
SOURCE = "https://www2.gov.bc.ca/gov/content/health/practitioner-professional-resources/pharmacare/health-industry-professionals/downloadable-drug-data-files"

# Deduplication keys for incremental mode.
# NOTE: dispatcher.DEDUP_KEYS["CA_BC"] lists "CA_BC_DIN" which does NOT exist;
# the real column in 002_CA_BC.csv (raw index 7 "DIN/PIN") is CA_BC_DIN_PIN.
# This module follows the real column name.
DEDUP_KEYS = ["CA_BC_DIN_PIN", "Year", "Month"]

# In-file dedup composite key for merging multiple snapshots before expansion.
SNAPSHOT_DEDUP_KEY = ["CA_BC_DIN_PIN", "CA_BC_Plan", "CA_BC_Rec_Eff_Date"]

# 6-month expansion settings
EXPANSION_STEP = 6  # months between data points
SENTINEL_END_DATE = 40001230  # means "still active" in PDDF

# Column mapping: raw header → CA_BC_ prefixed name
COLUMN_MAPPING = {
    'DIN/PIN':              'CA_BC_DIN_PIN',
    'Plan':                 'CA_BC_Plan',
    'Rec Eff Date':         'CA_BC_Rec_Eff_Date',
    'Rec End Date':         'CA_BC_Rec_End_Date',
    'Ben Grp List':         'CA_BC_Benefit_Group_List',
    'LCA Ind':              'CA_BC_LCA_Indicator',
    'Pay Gen Ind':          'CA_BC_Pay_Generic_Indicator',
    'Brand Nm':             'CA_BC_Brand_Name',
    'Manuf':                'CA_BC_Manufacturer',
    'Generic Nm':           'CA_BC_Generic_Name',
    'Dosage Form':          'CA_BC_Dosage_Form',
    'Trial Flg':            'CA_BC_Trial_Flag',
    'Max Price':            'CA_BC_Max_Price',
    'LCA Price':            'CA_BC_LCA_Price',
    'RDP Cat':              'CA_BC_RDP_Category',
    'RDP Sub Cat':          'CA_BC_RDP_Sub_Category',
    'RDP Price':            'CA_BC_RDP_Price',
    'RDP Excl Plans':       'CA_BC_RDP_Excluded_Plans',
    'Can Fed Reg Cd':       'CA_BC_Fed_Reg_Code',
    'Pcare Plan Desc':      'CA_BC_Plan_Description',
    'Max Days Supply':      'CA_BC_Max_Days_Supply',
    'Qty Limit':            'CA_BC_Qty_Limit',
    'Formulary List Date':  'CA_BC_Formulary_List_Date',
    'Ltd Use Flag':         'CA_BC_Limited_Use_Flag',
    'Max Daily Qty':        'CA_BC_Max_Daily_Qty',
    'Max Period Qty':       'CA_BC_Max_Period_Qty',
    'Max Period Qty Days':  'CA_BC_Max_Period_Qty_Days',
    'Max Annual Qty':       'CA_BC_Max_Annual_Qty',
    'BGTS Cat Cd':          'CA_BC_BGTS_Category_Code',
    'BGTS Cat Desc':        'CA_BC_BGTS_Category_Desc',
    'BGTS Max Annual Qty':  'CA_BC_BGTS_Max_Annual_Qty',
}

# Output column order (6 base dims + 31 CA_BC_* + CA_BC_Is_Benefit derived = 38
# columns expected; matches existing 002_CA_BC.csv header)
OUTPUT_COLUMNS = [
    'Country', 'Currency', 'Source', 'Year', 'Month', 'original_drug_name',
    'CA_BC_DIN_PIN', 'CA_BC_Plan', 'CA_BC_Brand_Name', 'CA_BC_Generic_Name',
    'CA_BC_Dosage_Form', 'CA_BC_Max_Price', 'CA_BC_LCA_Price', 'CA_BC_RDP_Price',
    'CA_BC_Manufacturer', 'CA_BC_Plan_Description', 'CA_BC_Is_Benefit',
    'CA_BC_Rec_Eff_Date', 'CA_BC_Rec_End_Date',
    'CA_BC_Benefit_Group_List', 'CA_BC_LCA_Indicator',
    'CA_BC_Pay_Generic_Indicator', 'CA_BC_Trial_Flag',
    'CA_BC_RDP_Category', 'CA_BC_RDP_Sub_Category',
    'CA_BC_RDP_Excluded_Plans', 'CA_BC_Fed_Reg_Code',
    'CA_BC_Max_Days_Supply', 'CA_BC_Qty_Limit',
    'CA_BC_Formulary_List_Date', 'CA_BC_Limited_Use_Flag',
    'CA_BC_Max_Daily_Qty', 'CA_BC_Max_Period_Qty',
    'CA_BC_Max_Period_Qty_Days', 'CA_BC_Max_Annual_Qty',
    'CA_BC_BGTS_Category_Code', 'CA_BC_BGTS_Category_Desc',
    'CA_BC_BGTS_Max_Annual_Qty',
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def _try_read_csv(path: str) -> pd.DataFrame:
    """
    Read a PDDF CSV with encoding fallback.

    Args:
        path: Absolute path to a PDDF snapshot CSV.

    Returns:
        DataFrame with str dtype (prevents premature numeric coercion).

    Raises:
        ValueError: If no encoding successfully decodes the file.
    """
    encodings = ['utf-8', 'utf-8-sig', 'latin1']
    for enc in encodings:
        try:
            df = pd.read_csv(path, dtype=str, low_memory=False, encoding=enc)
            logger.info(f"  {os.path.basename(path)}: encoding={enc}, rows={len(df)}")
            return df
        except (UnicodeDecodeError, Exception):
            continue
    raise ValueError(f"Cannot read file with any known encoding: {path}")


def _apply_mapping(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize column names: strip whitespace, drop Unnamed, rename to CA_BC_*.

    Args:
        df: Raw PDDF DataFrame.

    Returns:
        DataFrame with prefixed CA_BC_* column names.
    """
    df.columns = df.columns.str.strip()
    df = df.loc[:, ~df.columns.str.contains('^Unnamed')]
    rename_map = {k: v for k, v in COLUMN_MAPPING.items() if k in df.columns}
    return df.rename(columns=rename_map)


def _load_and_merge_raw(filepaths: List[str]) -> pd.DataFrame:
    """
    Load the given PDDF CSVs, apply column mapping, union and dedup snapshots.

    Dedup key: (DIN/PIN, Plan, Rec Eff Date). When duplicates exist,
    keep last (latest snapshot takes precedence).

    Args:
        filepaths: List of absolute paths to PDDF CSV snapshots.

    Returns:
        Unioned, deduplicated DataFrame with CA_BC_* column names.

    Raises:
        ValueError: If any dedup-key column is missing after merge.
    """
    logger.info(f"Found {len(filepaths)} CSV file(s)")
    frames: List[pd.DataFrame] = []
    for f in filepaths:
        df = _try_read_csv(f)
        frames.append(_apply_mapping(df))

    merged = pd.concat(frames, ignore_index=True)
    before = len(merged)

    for col in SNAPSHOT_DEDUP_KEY:
        if col not in merged.columns:
            raise ValueError(f"Missing dedup key column after merge: {col}")

    merged.drop_duplicates(subset=SNAPSHOT_DEDUP_KEY, keep='last', inplace=True)
    after = len(merged)
    logger.info(f"Snapshot merge dedup: {before:,} -> {after:,} rows "
                f"(removed {before - after:,} duplicates)")
    return merged


def _clean_price(series: pd.Series) -> pd.Series:
    """
    Convert a zero-padded price string (e.g. ' 0000.1439') to a float.

    Args:
        series: Raw price string column.

    Returns:
        Float series; non-parseable values become NaN.
    """
    return pd.to_numeric(series.str.strip(), errors='coerce')


def _parse_yyyymmdd(arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """
    Parse a YYYYMMDD-like string array into (year, month) arrays.

    Args:
        arr: Array of raw date values (any castable to str).

    Returns:
        Tuple of int arrays (years, months).
    """
    strs = np.array([str(v).strip().zfill(8)[:8] for v in arr])
    years = np.array([int(s[:4]) for s in strs])
    months = np.array([int(s[4:6]) for s in strs])
    return years, months


def _expand_6month(df: pd.DataFrame) -> pd.DataFrame:
    """
    Expand each record's effective period into rows at 6-month intervals.

    For period [Rec Eff Date, Rec End Date], generate data points at:
      start, start+6m, start+12m, ...
    Sentinel end date 40001230 is capped at the current month.
    Both start and end points are always included.

    Args:
        df: DataFrame containing CA_BC_Rec_Eff_Date and CA_BC_Rec_End_Date.

    Returns:
        Expanded DataFrame with new 'Year' and 'Month' integer columns.
    """
    now = datetime.now()
    cap_year, cap_month = now.year, now.month

    n = len(df)
    eff_raw = df['CA_BC_Rec_Eff_Date'].values
    end_raw = df['CA_BC_Rec_End_Date'].values

    start_y, start_m = _parse_yyyymmdd(eff_raw)
    end_y, end_m = _parse_yyyymmdd(end_raw)

    # Cap sentinel and far-future end dates
    is_sentinel = (end_y >= 3000)
    end_y[is_sentinel] = cap_year
    end_m[is_sentinel] = cap_month

    all_indices: List[int] = []
    all_years: List[int] = []
    all_months: List[int] = []

    for i in range(n):
        sy, sm = int(start_y[i]), int(start_m[i])
        ey, em = int(end_y[i]), int(end_m[i])

        # Validate
        if sy < 1900 or sm < 1 or sm > 12:
            continue
        if ey < 1900 or em < 1 or em > 12:
            ey, em = cap_year, cap_month

        abs_start = sy * 12 + sm - 1
        abs_end = ey * 12 + em - 1

        if abs_start > abs_end:
            # Start after end — just keep the start point
            all_indices.append(i)
            all_years.append(sy)
            all_months.append(sm)
            continue

        # Generate points at 6-month intervals
        offset = 0
        last_abs: Optional[int] = None
        while abs_start + offset <= abs_end:
            abs_month = abs_start + offset
            all_indices.append(i)
            all_years.append(abs_month // 12)
            all_months.append(abs_month % 12 + 1)
            last_abs = abs_month
            offset += EXPANSION_STEP

        # Ensure the exact end point is included
        if last_abs is not None and last_abs < abs_end:
            all_indices.append(i)
            all_years.append(abs_end // 12)
            all_months.append(abs_end % 12 + 1)

    total = len(all_indices)
    logger.info(f"6-month expansion: {n:,} -> {total:,} rows "
                f"({total / max(n, 1):.1f}x)")

    result = df.iloc[all_indices].reset_index(drop=True)
    result['Year'] = all_years
    result['Month'] = all_months
    return result


def _discover_raw_files() -> List[str]:
    """
    Discover every PDDF snapshot CSV to process in full mode.

    Returns:
        Sorted list of absolute CSV paths under RAW_DIR.
    """
    return sorted(glob.glob(os.path.join(RAW_DIR, "*.csv")))


def _build_dataframe(filepaths: List[str]) -> pd.DataFrame:
    """
    End-to-end build of the CA_BC long-format DataFrame from a file list.

    Steps: union snapshots, clean prices, derive CA_BC_Is_Benefit,
    inject base dims, 6-month expansion, enforce output column order,
    and stable sort.

    Args:
        filepaths: List of absolute PDDF CSV paths.

    Returns:
        Final DataFrame with OUTPUT_COLUMNS in the specified order.
    """
    df = _load_and_merge_raw(filepaths)

    # ─── Clean price columns ───
    for pcol in ['CA_BC_Max_Price', 'CA_BC_LCA_Price', 'CA_BC_RDP_Price']:
        if pcol in df.columns:
            df[pcol] = _clean_price(df[pcol])

    # ─── Add Is_Benefit flag (Plan != 'NB') ───
    if 'CA_BC_Plan' in df.columns:
        df['CA_BC_Is_Benefit'] = (df['CA_BC_Plan'].str.strip() != 'NB')
    else:
        df['CA_BC_Is_Benefit'] = None

    # ─── Inject base dimensions ───
    df.insert(0, 'Source', SOURCE)
    df.insert(0, 'Currency', CURRENCY)
    df.insert(0, 'Country', COUNTRY)
    df['original_drug_name'] = df.get('CA_BC_Generic_Name', None)

    # ─── 6-month expansion (generates Year/Month) ───
    if 'CA_BC_Rec_Eff_Date' in df.columns and 'CA_BC_Rec_End_Date' in df.columns:
        df = _expand_6month(df)
    else:
        # Fallback: current year/month
        now = datetime.now()
        df['Year'] = now.year
        df['Month'] = now.month

    # ─── Ensure all output columns exist, enforce order ───
    for col in OUTPUT_COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[OUTPUT_COLUMNS]

    # ─── Sort ───
    df.sort_values(['Year', 'Month', 'CA_BC_DIN_PIN', 'CA_BC_Plan'], inplace=True)
    df.reset_index(drop=True, inplace=True)
    return df


def process_ca_bc(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process BC PharmaCare PDDF data.

    Supports two modes:
    - full: Scan all CSVs in RAW_DIR, build the DataFrame, and (if
      output_path is truthy) write to CSV.
    - incremental: Process only the given raw_files and return the DataFrame
      without writing; the dispatcher handles the merge against existing output
      using DEDUP_KEYS.

    Args:
        raw_files: Specific PDDF CSV files to process. When provided, processes
            only those files regardless of mode.
        output_path: Output CSV path. Pass None to skip writing entirely
            (the dispatcher uses this to handle output itself).
        mode: "full" to write output to disk, "incremental" to only return
            the DataFrame.

    Returns:
        DataFrame with standard CA_BC output columns. Empty DataFrame on failure.
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine the file list
    if raw_files:
        filepaths = list(raw_files)
    else:
        filepaths = _discover_raw_files()

    if not filepaths:
        logger.error(f"No input CSV files found in: {RAW_DIR}")
        return pd.DataFrame()

    try:
        merged = _build_dataframe(filepaths)
    except (FileNotFoundError, ValueError) as e:
        logger.error(f"Build failed: {e}")
        return pd.DataFrame()

    if merged.empty:
        logger.error("No data to process")
        return pd.DataFrame()

    # Validate output
    try:
        validate_output(merged, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    # Write output (full mode only, and only if a path was given)
    if mode == "full" and output_path:
        write_output(merged, output_path, COUNTRY, logger)

        # Summary diagnostics
        yr_min, yr_max = merged['Year'].min(), merged['Year'].max()
        benefit_count = (
            merged['CA_BC_Is_Benefit'].sum()
            if 'CA_BC_Is_Benefit' in merged.columns else 'N/A'
        )
        price_nonzero = (
            (merged['CA_BC_Max_Price'] > 0).sum()
            if 'CA_BC_Max_Price' in merged.columns else 'N/A'
        )
        logger.info(f"Years: {yr_min}-{yr_max}, "
                    f"Benefit rows: {benefit_count:,}, "
                    f"Price>0 rows: {price_nonzero:,}")

    logger.info(f"Processed {len(merged):,} rows x {len(merged.columns)} columns")
    return merged


if __name__ == "__main__":
    process_ca_bc()
