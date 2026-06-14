#!/usr/bin/env python3
"""
ETL: 土耳其 (TR) ilacfiyati.com RAW 爬虫输出
RAW  → data/RAW_DATA/TR/*.csv（爬虫列已与 washed 对齐）
OUT  → data/WASHED_DATA/002_TR.csv

映射说明：
  - RAW 已由 scraper 使用英文列名；本模块做类型规范化、列序统一、校验与写出
  - Year / Month 为爬取日（来自 RAW）
"""

from __future__ import annotations

import glob
import os
from typing import List, Optional

import pandas as pd

from common import read_csv_with_encoding, setup_logger, validate_output, write_output

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "TR")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_TR.csv")

COUNTRY = "TR"
CURRENCY = "TRY"
SOURCE = "https://ilacfiyati.com/"

DEDUP_KEYS = ["slug", "Year", "Month"]

TR_ENCODINGS = ["utf-8-sig", "utf-8", "latin-1"]

OUTPUT_COLUMNS = [
    "Country",
    "Currency",
    "Source",
    "Year",
    "Month",
    "original_drug_name",
    "drug_status",
    "sgk_payment_status",
    "drug_price_try",
    "public_price_try",
    "public_reimbursed_amount_try",
    "public_discount_pct",
    "manufacturing_origin",
    "manufacturer_name",
    "prescription_category",
    "package_amount",
    "dosage_form",
    "administration_route",
    "shelf_life",
    "storage_conditions",
    "special_information",
    "barcode",
    "active_ingredient",
    "atc_code",
    "nfc_code",
    "sgk_equivalent_code",
    "sgk_active_ingredient_code",
    "sgk_public_reference_no",
    "slug",
    "detail_url",
]

logger = setup_logger(COUNTRY)


def _discover_raw_files(explicit: Optional[List[str]]) -> List[str]:
    if explicit:
        return [f for f in explicit if os.path.isfile(f)]
    if not os.path.isdir(INPUT_DIR):
        return []
    preferred = sorted(glob.glob(os.path.join(INPUT_DIR, "001_TR*.csv")))
    if preferred:
        return preferred
    return sorted(glob.glob(os.path.join(INPUT_DIR, "*.csv")))


def _coerce_types(df: pd.DataFrame) -> pd.DataFrame:
    for col in ("Year", "Month"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    if "Source" in df.columns:
        df["Source"] = df["Source"].fillna("").astype(str)
    else:
        df["Source"] = SOURCE
    mask = (df["Source"].astype(str).str.len() == 0) | (df["Source"].isna())
    if mask.any():
        df.loc[mask, "Source"] = SOURCE
    return df


def _reorder(df: pd.DataFrame) -> pd.DataFrame:
    for c in OUTPUT_COLUMNS:
        if c not in df.columns:
            df[c] = ""
    return df[OUTPUT_COLUMNS]


def process_tr(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    paths = _discover_raw_files(raw_files)
    if not paths:
        logger.error("No TR raw CSV files under %s", INPUT_DIR)
        return pd.DataFrame()

    frames: List[pd.DataFrame] = []
    for fp in paths:
        try:
            chunk = read_csv_with_encoding(fp, encodings=TR_ENCODINGS, logger=logger)
        except Exception as exc:
            logger.error("Read failed %s: %s", fp, exc)
            continue
        if chunk is not None and not chunk.empty:
            frames.append(chunk)
            logger.info("Read %s → %s rows", os.path.basename(fp), len(chunk))

    if not frames:
        return pd.DataFrame()

    merged = pd.concat(frames, ignore_index=True)
    merged = _coerce_types(merged)
    merged = _reorder(merged)

    try:
        validate_output(merged, COUNTRY, min_rows=1)
    except ValueError as exc:
        logger.error("Validation failed: %s", exc)
        return pd.DataFrame()

    if mode == "full" and output_path:
        write_output(merged, output_path, COUNTRY, logger)
    logger.info("TR processed %s rows × %s columns", len(merged), len(merged.columns))
    return merged


if __name__ == "__main__":
    process_tr()
