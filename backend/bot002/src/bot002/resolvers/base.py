"""
Base resolver — shared utilities for all country resolvers.

Each country resolver implements:
  - preprocess(row) -> dict   : country-specific name cleaning
  - resolve(row, matcher, aux) -> dict : full ER for one row
  - resolve_batch(df, matcher, aux) -> DataFrame : batch ER + conflict detection
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from bot002.config import BOT002_DATA_ROOT
from bot002.etl.dim_drug_cleaning import filter_meaningless_dim_drugs
from bot002.resolvers.heuristic import HeuristicMatcher, normalize_name

MASTER_DIR = BOT002_DATA_ROOT / "02_dictionaries" / "resolver"
STAGING_DIR = BOT002_DATA_ROOT / "03_staging" / "resolved"

logger = logging.getLogger(__name__)

# ── Shared data loaders ─────────────────────────────────────────────────────

_ROOT_DF = None
_MATCHER = None


def get_root_df() -> pd.DataFrame:
    global _ROOT_DF
    if _ROOT_DF is None:
        root_path = MASTER_DIR / "001_ROOT_EXPANDED.csv"
        _ROOT_DF = filter_meaningless_dim_drugs(pd.read_csv(root_path, dtype=str))
        logger.info("Loaded ROOT_EXPANDED: %d rows", len(_ROOT_DF))
    return _ROOT_DF


def get_matcher() -> HeuristicMatcher:
    global _MATCHER
    if _MATCHER is None:
        _MATCHER = HeuristicMatcher(get_root_df())
        logger.info("HeuristicMatcher initialized")
    return _MATCHER


def load_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_llm_dict() -> dict:
    """Load global_unmapped_llm_dict.json (drug_name -> INN english)."""
    return load_json(STAGING_DIR / "global_unmapped_llm_dict.json")


# ── CN name index (ROOT generic_name_cn → Drug_ID reverse lookup) ────────────

_CN_NAME_INDEX = None


def build_cn_name_index() -> dict[str, str]:
    """Build reverse index: ROOT generic_name_cn → Drug_ID.

    Returns dict of {cn_name_normalized: Drug_ID}.
    """
    global _CN_NAME_INDEX
    if _CN_NAME_INDEX is not None:
        return _CN_NAME_INDEX

    root_df = get_root_df()
    _CN_NAME_INDEX = {}
    for _, row in root_df.iterrows():
        cn = str(row.get("generic_name_cn") or "").strip()
        if cn:
            _CN_NAME_INDEX[cn] = row["Drug_ID"]
    logger.info("Built CN name index: %d entries", len(_CN_NAME_INDEX))
    return _CN_NAME_INDEX


def lookup_by_cn(cn_name: str, cn_index: dict) -> dict | None:
    """Lookup a Chinese drug name in the ROOT CN index.
    Returns match result dict or None."""
    if not cn_name:
        return None
    if cn_name in cn_index:
        return {
            "Drug_ID": cn_index[cn_name],
            "Match_Type": "ROOT_CN_Direct",
            "Confidence": 0.95,
            "Matched_Name": cn_name,
        }
    return None


# ── Shared matching helpers ──────────────────────────────────────────────────

UNMATCHED_RESULT = {
    "Drug_ID": None,
    "Match_Type": "Unmatched",
    "Confidence": 0.0,
    "Matched_Name": None,
}


def lookup_by_inn(inn: str, matcher: HeuristicMatcher) -> dict | None:
    """Direct INN lookup in matcher's English name index (bypass match_row)."""
    if not inn or not inn.strip():
        return None
    norm = normalize_name(inn, "en")
    if norm in matcher.name_index_en:
        cand = matcher.name_index_en[norm]
        return {
            "Drug_ID": cand["Drug_ID"],
            "Match_Type": "INN_Direct",
            "Confidence": 0.95,
            "Matched_Name": cand["generic_name_en"],
        }
    # Try synonym index
    if norm in matcher.synonym_index:
        drug_id = matcher.synonym_index[norm]
        matches = matcher.root_df[matcher.root_df["Drug_ID"] == drug_id]
        if len(matches) > 0:
            cand = matches.iloc[0]
            return {
                "Drug_ID": drug_id,
                "Match_Type": "Synonym_Direct",
                "Confidence": 0.93,
                "Matched_Name": cand["generic_name_en"],
            }
    return None


def check_conflicts(
    df: pd.DataFrame,
    name_col: str,
    max_per_id: int = 5,
    revoke: bool = True,
) -> pd.DataFrame:
    """
    Post-batch conflict detection and optional revocation.
    If a single Drug_ID maps to more than `max_per_id` distinct raw names,
    flag those rows as CONFLICT (likely systematic mis-match).

    When revoke=True (default), conflicting rows have Drug_ID nulled and
    Match_Type set to CONFLICT_Revoked for auditability.
    Returns the dataframe with a 'Conflict_Flag' column.
    """
    if "Drug_ID" not in df.columns or name_col not in df.columns:
        df["Conflict_Flag"] = False
        return df

    special_tags = {
        "TCM_UNMAPPED",
        "VACCINE_UNMAPPED",
        "DEVICE_UNMAPPED",
        "COMBO_UNMAPPED",
        "UNMAPPED",
    }
    mapped = df[df["Drug_ID"].notna() & ~df["Drug_ID"].isin(special_tags)]
    name_counts = mapped.groupby("Drug_ID")[name_col].nunique()
    conflict_ids = set(name_counts[name_counts > max_per_id].index)

    if conflict_ids:
        logger.warning(
            "Conflict detected: %d Drug_IDs with >%d distinct names → %s",
            len(conflict_ids),
            max_per_id,
            conflict_ids,
        )

    df["Conflict_Flag"] = df["Drug_ID"].isin(conflict_ids)

    # Revoke: null out Drug_ID and mark Match_Type for conflicting rows
    if revoke and conflict_ids:
        mask = df["Conflict_Flag"]
        df.loc[mask, "Drug_ID"] = None
        df.loc[mask, "Match_Type"] = "CONFLICT_Revoked"
        df.loc[mask, "Confidence"] = 0.0
        df.loc[mask, "Matched_Name"] = None
        logger.info("Revoked %d rows across %d conflict Drug_IDs", mask.sum(), len(conflict_ids))

    return df
