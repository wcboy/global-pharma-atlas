#!/usr/bin/env python3
"""
ETL: 法国 (FR) Assurance Maladie — Médic'AM par classe ATC
RAW  → data/RAW_DATA/FR/www.assurance-maladie.ameli.fr/2021-2025/*.xlsx
       data/RAW_DATA/FR/www.assurance-maladie.ameli.fr/2012-2020/*.xlsx
OUT  → data/WASHED_DATA/002_FR.csv
来源 → www.assurance-maladie.ameli.fr

映射说明：
  - 源文件为 wide 格式：静态列(CIP13,药名...) + 动态月份列(Base/Boîtes/Montant × YYYY-MM)
  - 执行 wide_to_long melt → 每个 CIP13 × 月份 一行
  - 拆分 NOM COURT → FR_Drug_Name + FR_Dosage_Specification
  - 清洗数值列（去除€、千分位空格）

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
    validate_output,
    write_output,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

RAW_BASE = os.path.join(BOT_DIR, "data", "RAW_DATA", "FR", "www.assurance-maladie.ameli.fr")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_FR.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "FR"
CURRENCY = "EUR"
SOURCE = "www.assurance-maladie.ameli.fr"

# Deduplication keys for incremental mode.
# NOTE: the actual output column in 002_FR.csv is FR_CIP13_Code (the dispatcher's
# dict uses FR_CIP13 which does not match — this module follows the real column name).
DEDUP_KEYS = ["FR_CIP13_Code", "Year", "Month"]

# Static column mapping (French raw headers → standard FR_ prefixed columns)
STATIC_MAPPING = {
    'CIP13': 'FR_CIP13_Code',
    'NOM COURT': 'FR_Drug_Name_And_Spec',
    'PRODUIT': 'FR_Product_Name',
    'Code ATC2': 'FR_ATC2_Code',
    'Libellé ATC2': 'FR_ATC2_Description',
    'Code ATC5': 'FR_ATC5_Code',
    'Libellé ATC5': 'FR_ATC5_Description',
    'Code EphMRA': 'FR_EphMRA_Code',
    'Classe EphMRA': 'FR_EphMRA_Class',
    'Taux de remboursement': 'FR_Reimbursement_Rate',
}

# Output column order
OUTPUT_COLUMNS = [
    'Country', 'Currency', 'Source', 'Year', 'Month', 'original_drug_name',
    'FR_Drug_Name', 'FR_Dosage_Specification', 'FR_CIP13_Code',
    'FR_ATC2_Code', 'FR_ATC2_Description',
    'FR_ATC5_Code', 'FR_ATC5_Description',
    'FR_EphMRA_Code', 'FR_EphMRA_Class',
    'FR_Reimbursement_Rate', 'FR_Reimbursement_Base',
    'FR_Reimbursed_Box_Count', 'FR_Reimbursed_Amount',
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def parse_source_column(col_name: str) -> tuple:
    """
    Extract measure type and date components from a dynamic column name.

    French Médic'AM files have columns like "Base de remboursement 2021-03"
    or annual-cumul variants like "Nombre de boîtes 2012".

    Args:
        col_name: Raw column name from the source file.

    Returns:
        Tuple of (measure_name, year, month). Month defaults to "12"
        for annual files. Returns ("Unknown", None, None) on failure.
    """
    date_match = re.search(r'(\d{4}-\d{2})', col_name)
    if date_match:
        year, month = date_match.group(1).split('-')
    else:
        # Fallback for annual files (e.g., "Base de remboursement 2012")
        date_match = re.search(r'(\d{4})', col_name)
        if date_match:
            year = date_match.group(1)
            month = "12"  # Mock month for annual data
        else:
            return "Unknown", None, None

    if "Base de remboursement" in col_name:
        measure = "FR_Reimbursement_Base"
    elif "Nombre de bo" in col_name:
        measure = "FR_Reimbursed_Box_Count"
    elif "Montant rembours" in col_name:
        measure = "FR_Reimbursed_Amount"
    else:
        measure = "Unknown"
    return measure, year, month


def extract_spec(row: pd.Series) -> str:
    """
    Derive drug specification by stripping the product name prefix from NOM COURT.

    Args:
        row: A DataFrame row containing FR_Drug_Name_And_Spec and FR_Drug_Name.

    Returns:
        The specification portion of the name, or the full name if no prefix match.
    """
    full_name = str(row.get('FR_Drug_Name_And_Spec', '')) if pd.notna(row.get('FR_Drug_Name_And_Spec')) else ""
    product = str(row.get('FR_Drug_Name', '')) if pd.notna(row.get('FR_Drug_Name')) else ""
    if full_name.startswith(product):
        return full_name[len(product):].strip()
    return full_name


def process_single_file(file_path: str) -> Optional[pd.DataFrame]:
    """
    Process a single FR xlsx/csv file into a long-format DataFrame.

    Handles sheet detection (prefers 'cip_total' / 'cip' sheets), dynamic
    header-row discovery, wide_to_long melt for monthly metrics, name/spec
    split, and numeric cleanup (stripping €, narrow no-break spaces, commas).

    Args:
        file_path: Absolute path to an FR source file (.xlsx or .csv).

    Returns:
        Long-format DataFrame with standard output columns, or None on failure
        / when the file does not contain the expected schema.
    """
    filename = os.path.basename(file_path)
    ext = os.path.splitext(filename)[1].lower()

    try:
        # 1. Determine sheet name for Excel files
        sheet_name = 0  # default to first sheet
        if ext == '.xlsx':
            xl = pd.ExcelFile(file_path)
            sheets = xl.sheet_names
            # Look for sheet containing 'cip_total' or just 'cip'
            target_sheets = [s for s in sheets if 'cip_total' in s.lower()]
            if not target_sheets:
                target_sheets = [s for s in sheets if 'cip' in s.lower()]
            if target_sheets:
                sheet_name = target_sheets[0]

        # 2. Find header row dynamically
        header_idx = 5  # default fallback
        try:
            if ext == '.xlsx':
                df_head = pd.read_excel(file_path, sheet_name=sheet_name, nrows=50, header=None)
            elif ext == '.csv':
                df_head = pd.read_csv(file_path, nrows=50, header=None, encoding='utf-8', on_bad_lines='skip')

            for i, row in df_head.iterrows():
                row_vals = [str(x).strip() for x in row.values if pd.notna(x)]
                if 'NOM COURT' in row_vals or 'PRODUIT' in row_vals or 'CIP13' in row_vals:
                    header_idx = i
                    break
        except Exception:
            pass

        # 3. Read actual data
        if ext == '.xlsx':
            df = pd.read_excel(file_path, sheet_name=sheet_name, skiprows=header_idx)
        elif ext == '.csv':
            df = pd.read_csv(file_path, skiprows=header_idx, encoding='utf-8', low_memory=False, on_bad_lines='skip')
        else:
            return None

        # 检查必要列
        if 'NOM COURT' not in df.columns and 'PRODUIT' not in df.columns and 'CIP13' not in df.columns:
            return None

        # 识别静态和动态列
        id_vars = [c for c in STATIC_MAPPING.keys() if c in df.columns]
        value_vars = [c for c in df.columns if c not in id_vars]

        # 重命名动态列
        rename_map = {}
        for col in value_vars:
            measure, year, month = parse_source_column(str(col))
            if year and month and measure != "Unknown":
                rename_map[col] = f"{measure}_{year}-{month}"

        df = df.rename(columns=rename_map)
        df = df.rename(columns=STATIC_MAPPING)
        df['row_id'] = df.index

        # Wide-to-Long melt
        stubs = ["FR_Reimbursement_Base", "FR_Reimbursed_Box_Count", "FR_Reimbursed_Amount"]
        valid_stubs = [s for s in stubs if any(col.startswith(s) for col in df.columns)]
        if not valid_stubs:
            return None

        mapped_id_vars = [STATIC_MAPPING.get(v, v) for v in id_vars]
        df_long = pd.wide_to_long(
            df, stubnames=valid_stubs,
            i=['row_id'] + mapped_id_vars,
            j='Date_Str', sep='_', suffix=r'\d{4}-\d{2}'
        ).reset_index()

        # 提取 year/month
        df_long['Year'] = df_long['Date_Str'].astype(str).apply(lambda x: x.split('-')[0] if '-' in x else x)
        df_long['Month'] = df_long['Date_Str'].astype(str).apply(lambda x: x.split('-')[1] if '-' in x else '')
        df_long.drop(columns=['Date_Str', 'row_id'], inplace=True, errors='ignore')

        # Drop totally empty rows produced by wide_to_long multiplying trailing blank lines
        cols_to_check = [c for c in ['FR_Drug_Name_And_Spec', 'FR_Product_Name', 'FR_CIP13_Code'] if c in df_long.columns]
        if cols_to_check:
            df_long.dropna(subset=cols_to_check, how='all', inplace=True)

        value_cols = [c for c in valid_stubs if c in df_long.columns]
        if value_cols:
            df_long.dropna(subset=value_cols, how='all', inplace=True)

        if df_long.empty:
            return None

        # 添加元数据
        df_long['Country'] = COUNTRY
        df_long['Currency'] = CURRENCY
        df_long['Source'] = SOURCE

        # 拆分药名/规格
        if 'FR_Drug_Name_And_Spec' in df_long.columns:
            if 'FR_Product_Name' in df_long.columns:
                df_long.rename(columns={'FR_Product_Name': 'FR_Drug_Name'}, inplace=True)
            else:
                # If PRODUIT column doesn't exist, we can't reliably split by prefix.
                df_long['FR_Drug_Name'] = df_long['FR_Drug_Name_And_Spec']

            df_long['FR_Dosage_Specification'] = df_long.apply(extract_spec, axis=1)
            df_long['original_drug_name'] = df_long['FR_Drug_Name_And_Spec']
            df_long.drop(columns=['FR_Drug_Name_And_Spec'], inplace=True, errors='ignore')
        elif 'FR_Product_Name' in df_long.columns:
            df_long.rename(columns={'FR_Product_Name': 'FR_Drug_Name'}, inplace=True)
            df_long['FR_Dosage_Specification'] = ''
            df_long['original_drug_name'] = df_long['FR_Drug_Name']

        # 清洗数值列
        for col in ['FR_Reimbursement_Base', 'FR_Reimbursed_Amount', 'FR_Reimbursed_Box_Count']:
            if col in df_long.columns:
                s = df_long[col].astype(str)
                s = s.str.replace(' €', '', regex=False)
                s = s.str.replace('\u202f', '', regex=False)  # narrow no-break space
                s = s.str.replace(' ', '', regex=False)
                s = s.str.replace(',', '', regex=False)
                df_long[col] = pd.to_numeric(s, errors='coerce')

        # 整理列序
        out_cols = [c for c in OUTPUT_COLUMNS if c in df_long.columns]
        return df_long[out_cols]

    except Exception as e:
        logger.error(f"  {filename}: {e}")
        return None


def _discover_raw_files() -> List[str]:
    """
    Discover every FR raw xlsx/csv file to process in full mode.

    Scans the canonical 2012-2020 and 2021-2025 subdirectories, plus any
    pre-washed CSVs found in other year-prefixed subfolders (excluding the
    Washed intermediate files).

    Returns:
        Sorted, deduplicated list of absolute file paths.
    """
    search_dirs = [
        os.path.join(RAW_BASE, "2021-2025"),
        os.path.join(RAW_BASE, "2012-2020"),
    ]

    all_files: List[str] = []
    for d in search_dirs:
        if os.path.isdir(d):
            all_files.extend(glob.glob(os.path.join(d, "*.xlsx")))
            all_files.extend(glob.glob(os.path.join(d, "*.csv")))

    # Also check for pre-washed CSVs in unzipped subdirectories
    for subdir in glob.glob(os.path.join(RAW_BASE, "20*/")):
        if os.path.isdir(subdir):
            for f in glob.glob(os.path.join(subdir, "*.csv")):
                if f not in all_files and "Washed" not in f:
                    all_files.append(f)

    return sorted(set(all_files))


def _load_files(filepaths: List[str]) -> pd.DataFrame:
    """
    Process every given file and concatenate the results.

    Args:
        filepaths: List of absolute paths to FR raw files.

    Returns:
        Concatenated long-format DataFrame, deduplicated on
        (Country, Year, Month, FR_CIP13_Code). Empty DataFrame if no file
        yielded usable rows.
    """
    logger.info(f"Found {len(filepaths)} files")

    all_dfs: List[pd.DataFrame] = []
    for filepath in filepaths:
        filename = os.path.basename(filepath)
        result = process_single_file(filepath)
        if result is not None and not result.empty:
            all_dfs.append(result)
            logger.info(f"  {filename}: {len(result)} rows")
        else:
            logger.warning(f"  {filename}: skipped")

    if not all_dfs:
        logger.error("No usable data from provided files")
        return pd.DataFrame()

    merged = pd.concat(all_dfs, ignore_index=True)

    # Deduplicate overlapping rows (e.g. from annual + monthly files or copied files)
    subset_cols = ['Country', 'Year', 'Month', 'FR_CIP13_Code']
    if all(c in merged.columns for c in subset_cols):
        merged = merged.drop_duplicates(subset=subset_cols, keep='last')
    else:
        merged = merged.drop_duplicates()

    # Enforce declared schema after concat — pd.concat preserves first-appearance
    # order, which drifts when annual files (no Rate column) come before monthly.
    for col in OUTPUT_COLUMNS:
        if col not in merged.columns:
            merged[col] = pd.NA
    merged = merged[OUTPUT_COLUMNS]

    return merged


def process_fr(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process French Assurance Maladie Médic'AM data.

    Supports two modes:
    - full: Scan all files under RAW_BASE, build the DataFrame, and (if
      output_path is truthy) write to CSV.
    - incremental: Process only the given raw_files and return the DataFrame
      without writing; the dispatcher handles the merge against existing output
      using DEDUP_KEYS.

    Args:
        raw_files: Specific files to process. When provided, switches behavior
            to incremental-style processing regardless of mode.
        output_path: Output CSV path. Pass None to skip writing entirely
            (the dispatcher uses this to handle output itself).
        mode: "full" to write output to disk, "incremental" to only return
            the DataFrame.

    Returns:
        DataFrame with the standard FR output columns. Empty DataFrame on
        total failure.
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
    process_fr()
