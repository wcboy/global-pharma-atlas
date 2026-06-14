#!/usr/bin/env python3
"""
ETL: 韩国 (KR) HIRA 主成分加权平均价格
RAW  → data/RAW_DATA/KR/hira_scraped/*.{xlsx,xls}
OUT  → data/WASHED_DATA/002_KR.csv
来源 → www.hira.or.kr

映射说明：
  - 源文件为 Excel 格式，前几行为头部元信息
  - 动态寻找包含"주성분코드"或"성 분 명"的行作为表头
  - 仅取前3列：Code, NameSpec, Price
  - NameSpec 通过双空格分割为 Name 和 Spec（含括号平衡修复）
  - 日期识别策略：文件名优先 (YYYY_{A|H1|H2}_...)

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import pandas as pd
import os
import re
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

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "KR", "hira_scraped")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_KR.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "KR"
CURRENCY = "KRW"
SOURCE = "www.hira.or.kr"

# Deduplication keys for incremental mode.
# NOTE: the actual output column in 002_KR.csv is KR_Ingredient_Code (the
# dispatcher's dict uses KR_Drug_Code which does not match — this module
# follows the real column name produced below).
DEDUP_KEYS = ["KR_Ingredient_Code", "Year", "Month"]

# Output column order
OUTPUT_COLUMNS = [
    'Country', 'Currency', 'Source', 'Year', 'Month', 'original_drug_name',
    'KR_Ingredient_Code', 'KR_Ingredient_Name', 'KR_Ingredient_Spec',
    'KR_Weighted_Average_Price',
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def extract_date_from_filename(filename: str) -> Tuple[str, str]:
    """
    Extract year and period identifier from a standardized HIRA filename.

    Filename format: ``YYYY_{Period}_Name.ext`` where Period ∈ {A, H1, H2}.

    Args:
        filename: Raw filename (with or without path prefix).

    Returns:
        Tuple ``(year, month)``. ``month`` uses "H1"/"H2"/"Actual" labels
        rather than a numeric month. Returns ``("Unknown", "Unknown")``
        when the filename does not match the expected pattern.
    """
    year, month = "Unknown", "Unknown"

    year_match = re.search(r'^(\d{4})_', filename)
    if year_match:
        year = year_match.group(1)

    fn_upper = filename.upper()
    if "_H1_" in fn_upper:
        month = "H1"
    elif "_H2_" in fn_upper:
        month = "H2"
    elif "_A_" in fn_upper:
        month = "Actual"

    return year, month


def fix_parentheses(row: pd.Series) -> Tuple[str, str]:
    """
    Repair parenthesis imbalance caused by double-space splitting.

    HIRA "NameSpec" strings occasionally contain parenthesized fragments
    separated from the rest of the name by multiple spaces, which breaks
    the two-column split. If the Name side has an unclosed ``(`` and the
    Spec side ends with ``)``, the trailing ``)`` is moved back to Name.

    Args:
        row: DataFrame row with ``Temp_Name`` and ``Temp_Spec`` fields.

    Returns:
        Tuple ``(name, spec)`` with balanced parentheses.
    """
    name, spec = row['Temp_Name'], row['Temp_Spec']
    if pd.isna(spec) or spec == '':
        return name, spec

    name_str = str(name).strip()
    spec_str = str(spec).strip()

    if name_str.count('(') > name_str.count(')') and spec_str.endswith(')'):
        spec_str = spec_str.strip()
        name_str = name_str + ')'
        spec_str = spec_str[:-1]

    return name_str, spec_str


def read_excel_safely(file_path: str) -> pd.DataFrame:
    """
    Read a HIRA Excel file and isolate the data region.

    Handles both modern ``.xlsx`` (openpyxl) and legacy ``.xls`` (xlrd).
    The header row is located dynamically by searching for a row that
    contains both "주성분" and "코드"; if not found, falls back to row 2
    (0-indexed). Only the first three columns (Code, NameSpec, Price)
    are retained, matching the HIRA dataset schema.

    Args:
        file_path: Absolute path to a ``.xlsx`` or ``.xls`` file.

    Returns:
        DataFrame with columns ``['Raw_Code', 'Raw_NameSpec', 'Raw_Price']``.
        Empty DataFrame on read failure.
    """
    try:
        # 尝试使用 openpyxl (xlsx)
        if file_path.endswith('.xlsx'):
            df_raw = pd.read_excel(file_path, engine='openpyxl', header=None)
        # 使用 xlrd (xls)
        else:
            df_raw = pd.read_excel(file_path, engine='xlrd', header=None)

        # 寻找包含 "주성분" 或 "코드" 的行作为 Header 行
        header_idx = -1
        for idx, row in df_raw.iterrows():
            row_str = " ".join(str(val) for val in row.values if pd.notna(val))
            if "주성분" in row_str and "코드" in row_str:
                header_idx = idx
                break

        if header_idx == -1:
            # 兼容处理：如果没有找到明确的 header 行，通常认为是第 3 或第 4 行 (0-indexed 2 or 3)
            header_idx = 2

        # 截取数据部分
        df = df_raw.iloc[header_idx + 1:].copy()

        # 只保留前三列
        df = df.iloc[:, :3]
        df.columns = ['Raw_Code', 'Raw_NameSpec', 'Raw_Price']

        return df

    except Exception as e:
        logger.error(f"    [解析错误] {e}")
        return pd.DataFrame()


def _process_single_file(file_path: str) -> Optional[pd.DataFrame]:
    """
    Process a single HIRA Excel file into the standard output DataFrame.

    Performs: filename date detection, raw read, row filtering, price
    cleaning (strip non-numeric), name/spec split on double-space with
    parenthesis rebalance, and final output column assembly.

    Args:
        file_path: Absolute path to an ``.xls`` / ``.xlsx`` file.

    Returns:
        Output-shaped DataFrame, or ``None`` if the file yields no usable
        rows (e.g. unknown year, empty sheet, all prices invalid).
    """
    filename = os.path.basename(file_path)

    # 日期识别
    year, month = extract_date_from_filename(filename)
    if year == "Unknown":
        logger.warning(f"  {filename}: cannot extract year, skipping")
        return None

    try:
        # 1. 读取数据
        df = read_excel_safely(file_path)
        if df.empty:
            logger.warning(f"  {filename}: empty or read failure")
            return None

        # 2. 基础过滤
        df = df.dropna(subset=['Raw_Code', 'Raw_Price'], how='all')
        # 过滤掉非代码的干扰行 (代码通常是长英文/数字组合，长度过滤)
        df['Raw_Code_Str'] = df['Raw_Code'].astype(str).str.strip()
        df = df[df['Raw_Code_Str'].str.len() > 3]
        df = df[df['Raw_Code_Str'] != '주성분코드']

        # 3. 价格清洗
        df['Raw_Price'] = df['Raw_Price'].astype(str).str.replace(r'[^\d.]', '', regex=True)
        df['Raw_Price'] = pd.to_numeric(df['Raw_Price'], errors='coerce')
        df = df.dropna(subset=['Raw_Price'])  # 没有价格的数据丢弃

        if df.empty:
            logger.warning(f"  {filename}: no usable rows after cleaning")
            return None

        # 4. 名称/规格分割 + 括号修复
        df['Raw_NameSpec_Str'] = df['Raw_NameSpec'].astype(str)
        split_data = df['Raw_NameSpec_Str'].str.split(r'\s{2,}', n=1, expand=True, regex=True)
        df['Temp_Name'] = split_data[0].str.strip()
        # 如果分割出规格，则使用规格；否则为空
        df['Temp_Spec'] = split_data[1].str.strip() if split_data.shape[1] > 1 else ''

        fixed = df.apply(fix_parentheses, axis=1, result_type='expand')
        df['KR_Ingredient_Name'] = fixed[0]
        df['KR_Ingredient_Spec'] = fixed[1]

        # 5. 构建输出
        out_df = pd.DataFrame(index=df.index)
        out_df['Country'] = COUNTRY
        out_df['Currency'] = CURRENCY
        out_df['Source'] = SOURCE
        out_df['Year'] = year
        out_df['Month'] = month
        out_df['original_drug_name'] = df['Raw_NameSpec_Str']  # 保留原始药品名称（含规格）
        out_df['KR_Ingredient_Code'] = df['Raw_Code_Str']
        out_df['KR_Ingredient_Name'] = df['KR_Ingredient_Name']
        out_df['KR_Ingredient_Spec'] = df['KR_Ingredient_Spec']
        out_df['KR_Weighted_Average_Price'] = df['Raw_Price']

        logger.info(f"  {filename} (Year={year}, Period={month}) → {len(out_df)} rows")
        return out_df

    except Exception as e:
        logger.error(f"  {filename}: {e}")
        return None


def _discover_raw_files(input_dir: str = INPUT_DIR) -> List[str]:
    """
    List all HIRA raw ``.xls``/``.xlsx`` files in the input directory.

    Skips Excel lock files (starting with ``~``) and hidden files
    (starting with ``.``).

    Args:
        input_dir: Directory containing HIRA scraped Excel files.

    Returns:
        Sorted list of absolute file paths.
    """
    if not os.path.isdir(input_dir):
        return []

    files = []
    for f in os.listdir(input_dir):
        if f.startswith('~') or f.startswith('.'):
            continue
        if f.lower().endswith('.xlsx') or f.lower().endswith('.xls'):
            files.append(os.path.join(input_dir, f))
    return sorted(files)


def _load_files(filepaths: List[str]) -> pd.DataFrame:
    """
    Process every given HIRA file and concatenate results.

    Args:
        filepaths: List of absolute paths to HIRA Excel files.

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

    # Enforce declared schema — drops stray columns, backfills missing ones
    for col in OUTPUT_COLUMNS:
        if col not in merged.columns:
            merged[col] = pd.NA
    merged = merged[OUTPUT_COLUMNS]

    return merged


def process_kr(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process Korean HIRA weighted-average-price data.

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
        DataFrame with columns listed in ``OUTPUT_COLUMNS``. Empty
        DataFrame on total failure.
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine the file list
    if raw_files:
        filepaths = list(raw_files)
    else:
        filepaths = _discover_raw_files()

    if not filepaths:
        logger.error("No input files found")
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
    process_kr()
