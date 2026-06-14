#!/usr/bin/env python3
"""
ETL: 意大利 (IT) AIFA 药品列表
RAW  → data/RAW_DATA/IT/data/Classe_*.csv  (sep=';', encoding='latin1')
OUT  → data/WASHED_DATA/002_IT.csv
来源 → www.aifa.gov.it/web/guest/liste-dei-farmaci

映射说明：
  - Classe_A: 表头含特殊字符 → 关键词模糊匹配重命名
  - Classe_H: 表头通常损坏 → 强制预设列名, skiprows=2
  - 文件名提取日期: DD-MM-YYYY
  - Country/Currency/Source 注入后移至前列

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
    inject_base_columns,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "IT", "data")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_IT.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "IT"
CURRENCY = "EUR"
SOURCE = "www.aifa.gov.it/web/guest/liste-dei-farmaci"

# Deduplication keys for incremental mode
DEDUP_KEYS = ["IT_AIC_Code", "Year", "Month"]

# Encoding fallbacks for Italian CSV files
IT_ENCODINGS = ["latin-1", "iso-8859-1", "cp1252", "utf-8", "utf-8-sig"]

# Output column order — common block + IT-specific block (authoritative schema).
# `process_it` reindexes the final DataFrame to this list before writing so the
# CSV header never drifts from the declaration.
OUTPUT_COLUMNS = [
    # Common block
    "Country",
    "Currency",
    "Source",
    "Year",
    "Month",
    "original_drug_name",
    # IT-specific
    "IT_Active_Ingredient",
    "IT_Group_Description",
    "IT_Name_and_Package",
    "IT_Public_Price",
    "IT_Ex_Factory_Price",
    "IT_Max_Transfer_Price",
    "IT_MAH",
    "IT_AIC_Code",
    "IT_Equivalence_Group_Code",
    "IT_In_Transparency_List",
    "IT_Regional_List_Only",
    "IT_Oxygen_Cubic_Meters",
]


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def clean_column_name(col_name: str) -> str:
    """
    Apply fuzzy keyword matching to rename Italian columns.

    Italian CSV headers often contain special characters or variations,
    so we match by keywords rather than exact strings.

    Args:
        col_name: Original column name from CSV

    Returns:
        Standardized column name with IT_ prefix
    """
    cl = col_name.lower()
    if "prezzo al pubblico" in cl:
        return "IT_Public_Price"
    if "prezzo ex-factory" in cl:
        return "IT_Ex_Factory_Price"
    if "prezzo massimo di cessione" in cl:
        return "IT_Max_Transfer_Price"
    if "principio attivo" in cl:
        return "IT_Active_Ingredient"
    if "descrizione gruppo" in cl:
        return "IT_Group_Description"
    if "denominazione e confezione" in cl:
        return "IT_Name_and_Package"
    if "titolare aic" in cl:
        return "IT_MAH"
    if "codice gruppo equivalenza" in cl:
        return "IT_Equivalence_Group_Code"
    if "metri cubi ossigeno" in cl:
        return "IT_Oxygen_Cubic_Meters"
    if "solo in lista di regione" in cl:
        return "IT_Regional_List_Only"
    if "in lista di trasparenza" in cl:
        return "IT_In_Transparency_List"
    if cl.strip() in ("aic", "codice aic"):
        return "IT_AIC_Code"
    return col_name


def _extract_date_from_filename(filename: str) -> Optional[tuple]:
    """
    Extract day, month, year from Italian CSV filename.

    Filename format: Classe_XX_DD-MM-YYYY.csv

    Args:
        filename: CSV filename to parse

    Returns:
        Tuple of (day, month, year) as integers, or None if not found
    """
    date_match = re.search(r"(\d{2})-(\d{2})-(\d{4})", filename)
    if not date_match:
        return None
    day, month, year = date_match.groups()
    return int(day), int(month), int(year)


def _read_classe_file(filepath: str) -> Optional[pd.DataFrame]:
    """
    Read a single Classe_*.csv file with proper handling for different formats.

    Classe_H files have corrupted headers and require predefined column names.
    Classe_A files have special characters in headers requiring fuzzy matching.
    Other files use standard column name cleaning.

    Args:
        filepath: Path to the CSV file

    Returns:
        DataFrame with cleaned columns, or None if reading failed
    """
    filename = os.path.basename(filepath)

    try:
        if "Classe_H" in filename:
            # Classe_H has corrupted headers - use predefined column names
            cols_h = [
                "IT_Active_Ingredient",
                "IT_Group_Description",
                "IT_Name_and_Package",
                "IT_Public_Price",
                "IT_Ex_Factory_Price",
                "IT_Max_Transfer_Price",
                "IT_MAH",
                "IT_AIC_Code",
                "IT_Equivalence_Group_Code",
                "IT_Oxygen_Cubic_Meters",
            ]
            df = pd.read_csv(
                filepath, sep=";", skiprows=2, names=cols_h, encoding="latin-1", on_bad_lines="skip"
            )
            df = df.dropna(axis=1, how="all")

        elif "Classe_A" in filename:
            # Classe_A has special characters - use fuzzy matching, keep unmatched
            df = pd.read_csv(filepath, sep=";", encoding="latin-1")
            df = df.loc[:, ~df.columns.str.contains("^Unnamed")]
            new_cols = {
                col: clean_column_name(col) for col in df.columns if clean_column_name(col) != col
            }
            df.rename(columns=new_cols, inplace=True)

        else:
            # Standard files - apply fuzzy matching to all columns
            df = pd.read_csv(filepath, sep=";", encoding="latin-1")
            new_cols = {col: clean_column_name(col) for col in df.columns}
            df.rename(columns=new_cols, inplace=True)

        return df

    except Exception as e:
        logger.error(f"Error reading {filename}: {e}")
        return None


def _load_all_raw_files(input_dir: str = INPUT_DIR) -> pd.DataFrame:
    """
    Load and merge all Classe_*.csv files from the input directory.

    Extracts date from filename and adds Year/Month columns.

    Args:
        input_dir: Directory containing Classe_*.csv files

    Returns:
        Merged DataFrame with all files, or empty DataFrame if none found
    """
    all_files = sorted(glob.glob(os.path.join(input_dir, "Classe_*.csv")))

    if not all_files:
        logger.error("No CSV files found")
        return pd.DataFrame()

    logger.info(f"Found {len(all_files)} files")
    all_dfs = []

    for filepath in all_files:
        filename = os.path.basename(filepath)

        # Extract date from filename
        date_info = _extract_date_from_filename(filename)
        if not date_info:
            logger.warning(f"Cannot extract date from {filename}, skipping")
            continue

        day, month, year = date_info

        # Read the file
        df = _read_classe_file(filepath)

        if df is not None and not df.empty:
            df["Year"] = year
            df["Month"] = month
            # Preserve original drug name
            df["original_drug_name"] = df.get("IT_Name_and_Package", None)
            all_dfs.append(df)
            logger.info(f"  {filename}: {len(df)} rows, {year}-{month:02d}")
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
    Project DataFrame onto OUTPUT_COLUMNS. Missing cols filled with None,
    extra cols dropped. Single source of truth for IT output schema.
    """
    for col in OUTPUT_COLUMNS:
        if col not in df.columns:
            df[col] = None
    return df[OUTPUT_COLUMNS]


def process_it(
    raw_files: List[str] = None, output_path: str = OUTPUT_FILE, mode: str = "full"
) -> pd.DataFrame:
    """
    Process Italian AIFA drug data.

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
            date_info = _extract_date_from_filename(filename)
            if not date_info:
                logger.warning(f"Cannot extract date from {filename}, skipping")
                continue

            day, month, year = date_info
            df = _read_classe_file(filepath)

            if df is not None and not df.empty:
                df["Year"] = year
                df["Month"] = month
                df["original_drug_name"] = df.get("IT_Name_and_Package", None)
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
    process_it()
