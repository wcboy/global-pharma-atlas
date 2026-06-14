#!/usr/bin/env python3
"""
ETL: 中国 (CN) 医药采购平台挂网价格
RAW  → data/RAW_DATA/CN/002_CN_*.xlsx
OUT  → data/WASHED_DATA/002_CN.csv
来源 → 各省医药采购平台汇总

映射说明：
  - 23 中文列 → 5 base + generic_name_cn + 22 CN_ 前缀
  - year/month 从 '挂网时间' 字段提取
  - '交易状态' 列保留文件中原始列名后缀 (如 _202506)
  - 首尾打点扩展：构造 (挂网年月) + (快照年月) 两条记录
  - 颜色警示 / 红黄标价 / 交易状态 等本土字段完整保留

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.

NOTE: Unlike other countries, the 002_CN.csv output uses **lowercase**
base column names (country, currency, source, year, month) — intentional,
must be preserved byte-for-byte across refactors.
"""

import pandas as pd
import os
import re
import glob
from typing import List, Optional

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

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "CN")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_CN.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "CN"
CURRENCY = "CNY"
SOURCE = "各省医药采购平台"

# Deduplication keys for incremental mode.
# NOTE: dispatcher.DEDUP_KEYS["CN"] specifies ["CN_Drug_Name", "CN_Province",
# "Year", "Month"] (capitalized, drug-name based). The actual output columns
# are lowercase year/month and use CN_drug_code (drug code, not name) plus
# CN_province. This module follows the real column names produced below.
DEDUP_KEYS = ["CN_drug_code", "CN_province", "year", "month"]

# 列名映射：中文 → 英文
COLUMN_MAPPING = {
    '医保药品名称':     'generic_name_cn',
    '医保剂型':         'CN_dosage_form',
    '生产企业':         'CN_manufacturer',
    '规格':             'CN_strength',
    '药品代码':         'CN_drug_code',
    '转换比':           'CN_conversion_ratio',
    '短缺药直接挂网':   'CN_shortage_drug_direct_listing',
    '挂网价格':         'CN_listing_price',
    '省份':             'CN_province',
    '挂网省份数量':     'CN_province_count',
    '首涨标识':         'CN_first_rise_flag',
    '首涨时间':         'CN_first_rise_time',
    '跟涨标识':         'CN_follow_rise_flag',
    '跟涨时间':         'CN_follow_rise_time',
    '价差标识':         'CN_price_diff_flag',
    '颜色警示':         'CN_color_warning',
    '价格风险处置时间': 'CN_risk_handling_time',
    '红标价':           'CN_red_label_price',
    '黄标价':           'CN_yellow_label_price',
    '价格形成方式':     'CN_price_formation',
    '单位可比价（CQ）': 'CN_unit_comparable_price',
    '挂网时间':         'CN_listing_time',
}

# Output column order (23 static + dynamic CN_transaction_status_YYYYMM)
# NOTE: lowercase base columns (country/currency/source/year/month) —
# intentionally different from IT/JP/UK/AU/FR/KR/TW/DE output schemas.
OUTPUT_COLUMNS = [
    'country', 'currency', 'source', 'year', 'month', 'original_drug_name',
    'generic_name_cn', 'CN_strength', 'CN_dosage_form', 'CN_manufacturer',
    'CN_drug_code', 'CN_conversion_ratio', 'CN_shortage_drug_direct_listing',
    'CN_listing_price', 'CN_province', 'CN_province_count',
    'CN_first_rise_flag', 'CN_first_rise_time',
    'CN_follow_rise_flag', 'CN_follow_rise_time',
    'CN_price_diff_flag', 'CN_color_warning', 'CN_risk_handling_time',
    'CN_red_label_price', 'CN_yellow_label_price',
    'CN_price_formation', 'CN_unit_comparable_price', 'CN_listing_time',
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def _extract_date_suffix(filename: str) -> str:
    """
    Extract the YYYYMM date suffix from a CN source filename.

    Example: ``002_CN_202506.xlsx`` → ``"202506"``.

    Args:
        filename: The basename of a CN raw file.

    Returns:
        6-digit date suffix, or empty string if none is found.
    """
    date_suffix_match = re.search(r'(\d{6})', filename)
    return date_suffix_match.group(1) if date_suffix_match else ""


def _find_transaction_col(columns: List[str]) -> Optional[str]:
    """
    Locate the raw '交易状态' column in a CN source DataFrame.

    Args:
        columns: Iterable of column names as read from the xlsx.

    Returns:
        The matching column name, or None if absent.
    """
    for col in columns:
        if '交易状态' in str(col):
            return col
    return None


def _process_single_file(xlsx_path: str) -> Optional[pd.DataFrame]:
    """
    Process a single CN procurement xlsx into the output schema.

    Performs column rename (CN → EN), year/month extraction from
    CN_listing_time, base dimension injection (lowercase), and the
    start/end-point expansion (rows duplicated at both the original
    listing month and the snapshot month, deduplicated on
    ``DEDUP_KEYS``).

    Args:
        xlsx_path: Absolute path to one ``002_CN_YYYYMM.xlsx`` file.

    Returns:
        DataFrame with ``OUTPUT_COLUMNS`` (plus any
        ``CN_transaction_status_YYYYMM`` dynamic cols). None on failure.
    """
    filename = os.path.basename(xlsx_path)
    logger.info(f"Reading: {filename}")

    date_suffix = _extract_date_suffix(filename)

    try:
        df = pd.read_excel(xlsx_path, sheet_name=0)
    except Exception as e:
        logger.error(f"  {filename}: {e}")
        return None

    logger.info(f"  raw shape: {df.shape}")

    # Build rename map; transaction column gets date-suffixed target name
    transaction_col = _find_transaction_col(list(df.columns))
    rename_map = dict(COLUMN_MAPPING)
    if transaction_col:
        target_name = (
            f"CN_transaction_status_{date_suffix}" if date_suffix else "CN_transaction_status"
        )
        rename_map[transaction_col] = target_name

    df.rename(columns=rename_map, inplace=True)

    # Extract year/month from CN_listing_time (no fallback to filename date)
    if 'CN_listing_time' in df.columns:
        listing_time = pd.to_datetime(df['CN_listing_time'], errors='coerce')
        df['year'] = listing_time.dt.year.astype('Int64')
        df['month'] = listing_time.dt.month.astype('Int64')
    else:
        df['year'] = None
        df['month'] = None

    # Inject base dimensions (lowercase — intentional for CN)
    df['country'] = COUNTRY
    df['currency'] = CURRENCY
    df['source'] = SOURCE

    # Preserve the original drug name
    df['original_drug_name'] = df.get('generic_name_cn', None)

    # Assemble output column list (static + dynamic transaction-status)
    output_cols = list(OUTPUT_COLUMNS)
    for c in df.columns:
        if c.startswith('CN_transaction_status') and c not in output_cols:
            output_cols.append(c)

    # Backfill any missing columns with None
    for c in output_cols:
        if c not in df.columns:
            df[c] = None
    df = df[output_cols]

    # ─── Start/End-point Expansion ────────────────────────────────────────────
    # Each row represents a drug that was "listed at (year, month)" and
    # "still listed at (snapshot year, snapshot month)". We materialize both
    # endpoints so downstream time-series joins see coverage at both dates.
    end_year = int(date_suffix[:4]) if date_suffix and len(date_suffix) == 6 else 2025
    end_month = int(date_suffix[4:6]) if date_suffix and len(date_suffix) == 6 else 6

    df_end = df.copy()
    df_end['year'] = end_year
    df_end['month'] = end_month

    df_expanded = pd.concat([df, df_end], ignore_index=True)

    # Dedup: guard against a drug that was listed exactly in the snapshot
    # month (start == end, which would otherwise double-insert the same row).
    dedup_subset = [c for c in DEDUP_KEYS if c in df_expanded.columns]
    if dedup_subset:
        df_expanded.drop_duplicates(subset=dedup_subset, keep='last', inplace=True)

    return df_expanded


def _discover_raw_files(input_dir: str = INPUT_DIR) -> List[str]:
    """
    Discover every CN procurement xlsx file to process in full mode.

    Prefers files matching the canonical ``002_CN_*.xlsx`` pattern; falls
    back to any ``*.xlsx`` under ``input_dir`` that is not inside the
    ``表头`` (header templates) subdirectory.

    Args:
        input_dir: Directory to scan.

    Returns:
        Sorted list of absolute paths.
    """
    xlsx_files = sorted(glob.glob(os.path.join(input_dir, "002_CN_*.xlsx")))
    if not xlsx_files:
        xlsx_files = sorted(glob.glob(os.path.join(input_dir, "*.xlsx")))
        xlsx_files = [f for f in xlsx_files if '表头' not in f]
    return xlsx_files


def _load_files(filepaths: List[str]) -> pd.DataFrame:
    """
    Process every given CN file and concatenate the results.

    Args:
        filepaths: List of absolute paths to CN xlsx files.

    Returns:
        Concatenated DataFrame in standard output schema. Empty DataFrame
        if no file yielded usable rows.
    """
    logger.info(f"Found {len(filepaths)} files")

    all_dfs: List[pd.DataFrame] = []
    for filepath in filepaths:
        result = _process_single_file(filepath)
        if result is not None and not result.empty:
            all_dfs.append(result)

    if not all_dfs:
        logger.error("No usable data from provided files")
        return pd.DataFrame()

    merged = pd.concat(all_dfs, ignore_index=True)
    return merged


def process_cn(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process Chinese provincial procurement-platform price data.

    Supports two modes:
    - ``full``: Scan all files under ``INPUT_DIR``, build the DataFrame,
      and (when ``output_path`` is truthy) write to CSV.
    - ``incremental``: Process only the given ``raw_files`` and return the
      DataFrame without writing; the dispatcher handles the merge against
      existing output using ``DEDUP_KEYS``.

    Args:
        raw_files: Specific files to process. When provided, only these
            files are loaded (typical incremental-mode invocation).
        output_path: Output CSV path. Pass ``None`` to skip writing
            (the dispatcher uses this to own output itself).
        mode: ``"full"`` to write output to disk, ``"incremental"`` to
            only return the DataFrame.

    Returns:
        DataFrame with columns listed in ``OUTPUT_COLUMNS`` (plus any
        dynamic ``CN_transaction_status_YYYYMM`` columns). Empty
        DataFrame on total failure.
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine the file list
    if raw_files:
        filepaths = list(raw_files)
    else:
        filepaths = _discover_raw_files()

    if not filepaths:
        logger.error("No input xlsx files found")
        return pd.DataFrame()

    merged = _load_files(filepaths)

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

    logger.info(f"Processed {len(merged):,} rows x {len(merged.columns)} columns")
    return merged


if __name__ == "__main__":
    process_cn()
