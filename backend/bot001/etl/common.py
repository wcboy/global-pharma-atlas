#!/usr/bin/env python3
"""
Shared utilities for all country ETL scripts.
Provides standardized encoding detection, validation, logging, and output handling.
"""

import pandas as pd
import os
import logging
from typing import List, Optional, Dict, Any
from pathlib import Path

# ─── Logging Setup ───────────────────────────────────────────────────────────
def setup_logger(country: str) -> logging.Logger:
    """Create a standardized logger for ETL scripts."""
    logger = logging.getLogger(f"ETL.{country}")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(f"[{country}] %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger

# ─── Encoding Detection ───────────────────────────────────────────────────────
ENCODING_FALLBACKS = ['utf-8', 'utf-8-sig', 'cp950', 'big5', 'latin-1', 'iso-8859-1']

def read_csv_with_encoding(
    file_path: str,
    encodings: Optional[List[str]] = None,
    logger: Optional[logging.Logger] = None
) -> pd.DataFrame:
    """
    Try multiple encodings to read CSV, raise if all fail.

    Args:
        file_path: Path to CSV file
        encodings: List of encodings to try (default: ENCODING_FALLBACKS)
        logger: Optional logger for info messages

    Returns:
        DataFrame with file contents

    Raises:
        ValueError: If no encoding works
    """
    encodings = encodings or ENCODING_FALLBACKS
    for enc in encodings:
        try:
            df = pd.read_csv(file_path, encoding=enc, low_memory=False)
            if logger:
                logger.info(f"Read {Path(file_path).name}: encoding={enc}, rows={len(df)}")
            return df
        except (UnicodeDecodeError, Exception):
            continue
    raise ValueError(f"Cannot read file with any encoding: {file_path}")

# ─── Validation ───────────────────────────────────────────────────────────────
def validate_required_columns(
    df: pd.DataFrame,
    required: List[str],
    country: str
) -> None:
    """
    Fail fast if required columns are missing.

    Args:
        df: DataFrame to validate
        required: List of required column names
        country: Country code for error messages

    Raises:
        ValueError: If any required columns are missing
    """
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"[{country}] Missing required columns: {missing}")

def validate_output(df: pd.DataFrame, country: str, min_rows: int = 1) -> None:
    """
    Ensure output meets minimum quality thresholds.

    Args:
        df: DataFrame to validate
        country: Country code for error messages
        min_rows: Minimum required rows

    Raises:
        ValueError: If validation fails
    """
    if df.empty:
        raise ValueError(f"[{country}] Output DataFrame is empty")
    if len(df) < min_rows:
        raise ValueError(f"[{country}] Output has only {len(df)} rows, expected >= {min_rows}")

# ─── Output Handling ──────────────────────────────────────────────────────────
def write_output(
    df: pd.DataFrame,
    output_path: str,
    country: str,
    logger: Optional[logging.Logger] = None
) -> None:
    """
    Write standardized CSV output with validation.

    Args:
        df: DataFrame to write
        output_path: Output file path
        country: Country code for logging
        logger: Optional logger for info messages
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    df.to_csv(output_path, index=False, encoding='utf-8-sig')
    if logger:
        logger.info(f"Output: {output_path} ({len(df):,} rows x {len(df.columns)} cols)")

# ─── Incremental Merge ────────────────────────────────────────────────────────
def merge_incremental(
    df_existing: pd.DataFrame,
    df_new: pd.DataFrame,
    country: str,
    dedup_keys: List[str]
) -> pd.DataFrame:
    """
    Merge new data with existing, deduplicating on key columns.

    Args:
        df_existing: Current output data
        df_new: Newly processed data
        country: Country code for logging
        dedup_keys: Columns to use for deduplication

    Returns:
        Merged DataFrame with duplicates removed (new overwrites old)
    """
    before = len(df_existing)

    # Union
    df_merged = pd.concat([df_existing, df_new], ignore_index=True)

    # Dedup: keep last occurrence (new data overwrites old)
    df_merged = df_merged.drop_duplicates(subset=dedup_keys, keep="last")

    after = len(df_merged)
    added = after - before

    print(f"[{country}] Merge: {before:,} existing + {len(df_new):,} new -> {after:,} total ({added:+,} rows)")

    return df_merged

# ─── Column Mapping Helper ────────────────────────────────────────────────────
def apply_column_mapping(
    df: pd.DataFrame,
    mapping: Dict[str, str],
    drop_unnamed: bool = True
) -> pd.DataFrame:
    """
    Apply column name mapping to DataFrame.

    Args:
        df: DataFrame to transform
        mapping: Dict of {source_col: target_col}
        drop_unnamed: Whether to drop columns starting with 'Unnamed'

    Returns:
        DataFrame with renamed columns
    """
    rename_map = {k: v for k, v in mapping.items() if k in df.columns}
    df = df.rename(columns=rename_map)

    if drop_unnamed:
        df = df.loc[:, ~df.columns.str.contains('^Unnamed')]

    return df

# ─── Base Columns Injection ───────────────────────────────────────────────────
def inject_base_columns(
    df: pd.DataFrame,
    country: str,
    currency: str,
    source: str
) -> pd.DataFrame:
    """
    Add Country, Currency, Source columns at the front.

    Args:
        df: DataFrame to transform
        country: Country code
        currency: Currency code
        source: Data source URL

    Returns:
        DataFrame with base columns inserted
    """
    df.insert(0, 'Source', source)
    df.insert(0, 'Currency', currency)
    df.insert(0, 'Country', country)
    return df
