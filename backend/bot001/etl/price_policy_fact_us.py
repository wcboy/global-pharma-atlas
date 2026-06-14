#!/usr/bin/env python3
"""
ETL: 美国 (US) CMS Medicare Part B ASP/NOC Pricing
RAW  → data/RAW_DATA/US/_preparation/
         - Merged_ASP_Pricing_Corrected.csv
         - ALL_YEARS_ASP_CROSSWALK.csv
         - Merged_NOC_Pricing_All_Versions.csv
         - ALL_YEARS_NOC_CROSSWALK.csv
OUT  → data/WASHED_DATA/002_US.csv
来源 → cms.gov

映射说明：
  - ASP Pricing + ASP Crosswalk → left join on YEAR+MONTH+HCPCS_CODE
  - NOC Pricing + NOC Crosswalk → left join on YEAR+MONTH+DESCRIPTION/DRUG_NAME
  - 两者 concat → 27 列标准化输出
  - 列名多候选映射（不同年份文件列名不同）
  - 保留 vaccine/blood/clotting-factor/infusion 列

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import pandas as pd
import numpy as np
import os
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

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "US", "_preparation")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_US.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "US"
CURRENCY = "USD"
SOURCE = "https://www.cms.gov/medicare/payment/part-b-drugs/asp-pricing-files"

# Deduplication keys for incremental mode (matches dispatcher.DEDUP_KEYS["US"])
DEDUP_KEYS = ["Year", "Month", "US_code"]

# Output column order (27 columns, matches existing 002_US.csv header exactly)
OUTPUT_COLUMNS = [
    'Country', 'Currency', 'Source', 'Year', 'Month', 'original_drug_name',
    'generic_name_us', 'US_strength', 'US_code', 'US_payment_limit',
    'US_ndc', 'US_labeler_name', 'US_notes',
    'US_package_size', 'US_package_qty', 'US_bill_units', 'US_bill_units_pkg',
    'US_vaccine_awp_percent', 'US_vaccine_limit',
    'US_blood_awp_percent', 'US_blood_limit',
    'US_clotting_factor', 'US_clotting_factor_fee',
    'US_infusion_awp_percent', 'US_dme_infusion_limit',
    'US_co_insurance_percentage', 'US_source_file',
]

# Multi-candidate column mapping (raw header alternatives → canonical column)
MAPPING_CONFIG = {
    'US_code': ['HCPCS_CODE'],
    'US_payment_limit': ['PAYMENT_LIMIT'],
    'US_ndc': ['NDC', 'NDC_CROSS'],
    'US_labeler_name': ['LABELER_NAME', 'LABELER_NAME_CROSS', 'LABELER NAME'],
    'US_notes': ['NOTES', 'NOTES_CROSS'],
    'US_package_size': ['PACKAGE_SIZE', 'PKG SIZE', 'PKG_SIZE'],
    'US_package_qty': ['PACKAGE_QTY', 'PKG QTY', 'PKG_QTY', 'PACKAGE QTY'],
    'US_bill_units': ['BILL_UNITS', 'BILLUNITS', 'BILL UNITS'],
    'US_bill_units_pkg': ['BILL_UNITS_PKG', 'BILLUNITSPKG'],
    'US_vaccine_awp_percent': ['VACCINE AWP%', 'VACCINE_AWP_PERCENT'],
    'US_vaccine_limit': ['VACCINE LIMIT', 'VACCINE_LIMIT'],
    'US_blood_awp_percent': ['BLOOD AWP%', 'BLOOD_AWP_PERCENT'],
    'US_blood_limit': ['BLOOD LIMIT', 'BLOOD_LIMIT'],
    'US_clotting_factor': ['CLOTTING FACTOR'],
    'US_clotting_factor_fee': ['CLOTTING FACTOR FEE', 'CLOTTING_FACTOR_FEE'],
    'US_infusion_awp_percent': ['INFUSION AWP%', 'INFUSION_AWP_PERCENT'],
    'US_dme_infusion_limit': ['DME INFUSION LIMIT', 'DME_INFUSION_LIMIT'],
    'US_co_insurance_percentage': ['CO-INSURANCE PERCENTAGE', 'CO_INSURANCE_PERCENTAGE'],
    'US_source_file': ['SOURCE_FILE', 'SOURCE_FILE_CROSS'],
}

# Source filenames (used in both full and incremental mode)
SOURCE_FILES = [
    "Merged_ASP_Pricing_Corrected.csv",
    "ALL_YEARS_ASP_CROSSWALK.csv",
    "Merged_NOC_Pricing_All_Versions.csv",
    "ALL_YEARS_NOC_CROSSWALK.csv",
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def clean_key(df: pd.DataFrame, col: str) -> None:
    """
    Normalize a join-key column in place: strip, upper-case, drop trailing '.0'.

    Args:
        df: DataFrame whose column should be normalized.
        col: Column name. Silently no-ops if the column is absent.
    """
    if col in df.columns:
        df[col] = df[col].astype(str).str.strip().str.upper().str.replace(r'\.0$', '', regex=True)


def _resolve_input_dir(raw_files: Optional[List[str]]) -> str:
    """
    Resolve the directory that contains the four CMS source files.

    If raw_files is provided (incremental mode), derive the directory from the
    first file's path; otherwise fall back to the default INPUT_DIR.

    Args:
        raw_files: Optional list of raw file paths from the dispatcher.

    Returns:
        Absolute directory path containing the CMS source CSVs.
    """
    if raw_files:
        for f in raw_files:
            if os.path.isfile(f):
                return os.path.dirname(os.path.abspath(f))
    return INPUT_DIR


def _load_source_files(input_dir: str) -> Optional[dict]:
    """
    Load the four CMS source CSVs from disk.

    Args:
        input_dir: Directory containing the four expected filenames.

    Returns:
        Dict of {logical_name: DataFrame} or None if any required file is missing.
    """
    paths = {name: os.path.join(input_dir, name) for name in SOURCE_FILES}
    missing = [p for p in paths.values() if not os.path.isfile(p)]
    if missing:
        for p in missing:
            logger.error(f"Missing source file: {p}")
        return None

    logger.info("Reading 4 source files...")
    dfs = {
        "asp_price": pd.read_csv(paths["Merged_ASP_Pricing_Corrected.csv"], dtype=str, low_memory=False),
        "asp_cross": pd.read_csv(paths["ALL_YEARS_ASP_CROSSWALK.csv"], dtype=str, low_memory=False),
        "noc_price": pd.read_csv(paths["Merged_NOC_Pricing_All_Versions.csv"], dtype=str, low_memory=False),
        "noc_cross": pd.read_csv(paths["ALL_YEARS_NOC_CROSSWALK.csv"], dtype=str, low_memory=False),
    }
    logger.info(
        f"  ASP Price: {len(dfs['asp_price'])}, ASP Cross: {len(dfs['asp_cross'])}, "
        f"NOC Price: {len(dfs['noc_price'])}, NOC Cross: {len(dfs['noc_cross'])}"
    )
    return dfs


def _build_dataframe(dfs: dict) -> pd.DataFrame:
    """
    Join and normalize the four CMS CSVs into the final 27-column output shape.

    Steps:
      1. Upper-case all column names.
      2. Normalize join keys (HCPCS_CODE, DESCRIPTION/DRUG_NAME, YEAR/MONTH).
      3. Left-join ASP and NOC streams against their crosswalk files.
      4. Concat ASP + NOC into one table.
      5. Inject Country/Currency/Source, derive generic_name_us / US_strength.
      6. Resolve multi-candidate column mapping to canonical US_* columns.
      7. Reorder + dedupe + sort by (Year, Month).

    Args:
        dfs: Dict of the four loaded source DataFrames.

    Returns:
        Final DataFrame with OUTPUT_COLUMNS in order.
    """
    asp_price, asp_cross = dfs["asp_price"], dfs["asp_cross"]
    noc_price, noc_cross = dfs["noc_price"], dfs["noc_cross"]

    # Normalize column names
    for df in (asp_price, asp_cross, noc_price, noc_cross):
        df.columns = [str(c).strip().upper() for c in df.columns]

    # Normalize join keys
    clean_key(asp_price, 'HCPCS_CODE')
    clean_key(asp_cross, 'HCPCS_CODE')
    clean_key(noc_price, 'DESCRIPTION')
    clean_key(noc_cross, 'DRUG_NAME')

    # Unify temporal columns
    asp_cross.rename(columns={'DATA_YEAR': 'YEAR', 'DATA_MONTH': 'MONTH'}, inplace=True)
    noc_cross.rename(columns={'DATA_YEAR': 'YEAR', 'DATA_MONTH': 'MONTH'}, inplace=True)

    for df in (asp_price, asp_cross, noc_price, noc_cross):
        clean_key(df, 'YEAR')
        clean_key(df, 'MONTH')

    # ASP join
    asp_merged = pd.merge(
        asp_price, asp_cross,
        on=['YEAR', 'MONTH', 'HCPCS_CODE'],
        how='left', suffixes=('', '_CROSS'),
    )

    # NOC join
    noc_merged = pd.merge(
        noc_price, noc_cross,
        left_on=['YEAR', 'MONTH', 'DESCRIPTION'],
        right_on=['YEAR', 'MONTH', 'DRUG_NAME'],
        how='left', suffixes=('', '_CROSS'),
    )

    # Concat ASP + NOC
    df_total = pd.concat([asp_merged, noc_merged], ignore_index=True)

    # Constant columns
    df_total['Country'] = COUNTRY
    df_total['Currency'] = CURRENCY
    df_total['Source'] = SOURCE
    df_total['Year'] = df_total['YEAR']
    df_total['Month'] = df_total['MONTH']

    # Generic name (prefer DRUG_NAME, fall back to DESCRIPTION)
    col_drug = 'DRUG_NAME' if 'DRUG_NAME' in df_total.columns else 'DRUG_NAME_CROSS'
    df_total['generic_name_us'] = df_total[col_drug].fillna(df_total.get('DESCRIPTION', ''))

    # Preserve original drug name
    df_total['original_drug_name'] = df_total['generic_name_us']

    # Strength (merge DOSAGE / DOSAGE_CROSS)
    df_total['US_strength'] = df_total.get('DOSAGE', pd.Series(dtype=str))
    if 'DOSAGE_CROSS' in df_total.columns:
        df_total['US_strength'] = df_total['US_strength'].fillna(df_total['DOSAGE_CROSS'])

    # Multi-candidate mapping → canonical US_* columns
    for target_col, candidates in MAPPING_CONFIG.items():
        combined = pd.Series([np.nan] * len(df_total), index=df_total.index)
        found = False
        for src in candidates:
            if src in df_total.columns:
                if not found:
                    combined = df_total[src].copy()
                    found = True
                else:
                    combined = combined.fillna(df_total[src])
        df_total[target_col] = combined if found else None

    if 'SOURCE_FILE' in df_total.columns:
        df_total['US_source_file'] = df_total['SOURCE_FILE']

    # Fill missing output columns, then project + dedupe
    for col in OUTPUT_COLUMNS:
        if col not in df_total.columns:
            df_total[col] = None

    df_final = df_total[OUTPUT_COLUMNS].drop_duplicates()

    # Type coercion + sort
    df_final['Year'] = pd.to_numeric(df_final['Year'], errors='coerce')
    df_final['Month'] = pd.to_numeric(df_final['Month'], errors='coerce')
    df_final = df_final.sort_values(by=['Year', 'Month'])

    return df_final


def process_us(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process US CMS Medicare Part B ASP/NOC pricing data.

    Supports two modes:
    - full: Read the four source CSVs from INPUT_DIR, build the final
      DataFrame, and (if output_path is truthy) write to CSV.
    - incremental: Read the four source CSVs from the directory of the
      provided raw_files and return the DataFrame without writing; the
      dispatcher handles the merge against existing output using DEDUP_KEYS.

    Args:
        raw_files: Specific files to process. When provided, the directory
            containing them is used as the source folder. (The ETL always
            reads all four CMS source CSVs since they form a joined dataset.)
        output_path: Output CSV path. Pass None to skip writing entirely
            (the dispatcher uses this to handle output itself).
        mode: "full" to write output to disk, "incremental" to only return
            the DataFrame.

    Returns:
        DataFrame with the standard 27 US output columns. Empty DataFrame
        on any failure.
    """
    logger.info(f"Starting {mode} mode processing")

    input_dir = _resolve_input_dir(raw_files)
    dfs = _load_source_files(input_dir)
    if dfs is None:
        return pd.DataFrame()

    df_final = _build_dataframe(dfs)

    if df_final.empty:
        logger.error("No data produced")
        return pd.DataFrame()

    # Enforce declared schema — drops stray columns, backfills missing ones
    for col in OUTPUT_COLUMNS:
        if col not in df_final.columns:
            df_final[col] = pd.NA
    df_final = df_final[OUTPUT_COLUMNS]

    # Validate output
    try:
        validate_output(df_final, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    # Write output (full mode only, and only if a path was given)
    if mode == "full" and output_path:
        write_output(df_final, output_path, COUNTRY, logger)

    logger.info(f"Processed {len(df_final):,} rows x {len(df_final.columns)} columns")
    return df_final


if __name__ == "__main__":
    process_us()
