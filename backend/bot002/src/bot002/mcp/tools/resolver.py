"""MCP tool: run_resolver.

Runs a country's entity-resolver against the raw CSVs in the latest
bot001 snapshot (or one identified by `snapshot_id`) and writes a
resolved parquet to `03_staging/resolved/<C>/<ts>.parquet`. Returns
match-rate stats so the caller can decide whether to proceed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from bot002.config import BOT002_DATA_ROOT
from bot002.mcp.server import mcp
from bot002.mcp.tools import _common
from bot002.mcp.tools._common import (
    STAGING_DIR,
    latest_snapshot_dir,
    now_ts,
    require_country,
)
from bot002.resolvers import (
    base,
    country_au,
    country_cn,
    country_de,
    country_fr,
    country_it,
    country_jp,
    country_kr,
    country_tw,
    country_uk,
    country_us,
    country_us_nadac,
)

MASTER_DIR = BOT002_DATA_ROOT / "02_dictionaries" / "resolver"
STAGING_RESOLVED_DIR = BOT002_DATA_ROOT / "03_staging" / "resolved"

SPECIAL_UNMAPPED = {"TCM_UNMAPPED", "VACCINE_UNMAPPED", "DEVICE_UNMAPPED", "COMBO_UNMAPPED"}


def _load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_aux_dicts(country: str) -> dict:
    """Load country-specific aux dicts. global_unmapped_llm_dict.json is
    required by every country; additional dicts only for CN/DE/JP."""
    dicts = {"llm_dict": _load_json(STAGING_RESOLVED_DIR / "global_unmapped_llm_dict.json")}
    if country == "CN":
        dicts["cn_dict"] = _load_json(MASTER_DIR / "cn_drug_name_dict.json")
    elif country == "DE":
        dicts["de_group"] = _load_json(STAGING_RESOLVED_DIR / "de_group_llm_resolved.json")
    elif country == "JP":
        dicts["jp_dict"] = _load_json(MASTER_DIR / "jp_translation_dict.json")
    return dicts


_DISPATCH = {
    "AU": lambda df, matcher, d: country_au.resolve_batch(df, matcher, d["llm_dict"]),
    "CN": lambda df, matcher, d: country_cn.resolve_batch(df, matcher, d["cn_dict"], d["llm_dict"]),
    "DE": lambda df, matcher, d: country_de.resolve_batch(
        df, matcher, d["de_group"], d["llm_dict"]
    ),
    "FR": lambda df, matcher, d: country_fr.resolve_batch(df, matcher, d["llm_dict"]),
    "IT": lambda df, matcher, d: country_it.resolve_batch(df, matcher, d["llm_dict"]),
    "JP": lambda df, matcher, d: country_jp.resolve_batch(df, matcher, d["jp_dict"], d["llm_dict"]),
    "KR": lambda df, matcher, d: country_kr.resolve_batch(df, matcher, d["llm_dict"]),
    "TW": lambda df, matcher, d: country_tw.resolve_batch(df, matcher, d["llm_dict"]),
    "UK": lambda df, matcher, d: country_uk.resolve_batch(df, matcher, d["llm_dict"]),
    "US": lambda df, matcher, d: country_us.resolve_batch(df, matcher, d["llm_dict"]),
    "US_NADAC": lambda df, matcher, d: country_us_nadac.resolve_batch(df, matcher, d["llm_dict"]),
}


def _resolve_snapshot_dir(snapshot_id: str | None) -> Path:
    if snapshot_id is None:
        return latest_snapshot_dir()
    candidate = _common.RAW_DIR / snapshot_id
    if not candidate.exists():
        raise FileNotFoundError(f"Snapshot not found: {candidate}")
    return candidate


def _load_country_csvs(snap_dir: Path, country: str) -> pd.DataFrame:
    cdir = snap_dir / country
    files = sorted(cdir.glob("*.csv")) if cdir.exists() else []
    if not files:
        raise FileNotFoundError(
            f"No CSV for {country} in {snap_dir}. Run sync_bot001_snapshot first."
        )
    return pd.concat([pd.read_csv(p, dtype=str) for p in files], ignore_index=True)


def _match_stats(resolved: pd.DataFrame) -> dict:
    total = len(resolved)
    if total == 0 or "Drug_ID" not in resolved.columns:
        return {
            "total": total,
            "special": 0,
            "drug_rows": total,
            "matched": 0,
            "rate": 0.0,
            "match_type_hist": {},
        }
    drug_ids = resolved["Drug_ID"].astype(str)
    special = int(drug_ids.isin(SPECIAL_UNMAPPED).sum())
    matched_mask = drug_ids.notna() & ~drug_ids.isin(SPECIAL_UNMAPPED | {"UNMAPPED", "nan", ""})
    matched = int(matched_mask.sum())
    drug_rows = total - special
    rate = round(100.0 * matched / max(drug_rows, 1), 2)
    hist = (
        resolved["Match_Type"].value_counts().head(20).to_dict()
        if "Match_Type" in resolved.columns
        else {}
    )
    return {
        "total": total,
        "special": special,
        "drug_rows": drug_rows,
        "matched": matched,
        "rate": rate,
        "match_type_hist": hist,
    }


async def _run_resolver_impl(
    country: str,
    snapshot_id: str | None = None,
    output_dir: Path | None = None,
) -> dict:
    c = require_country(country)
    if c not in _DISPATCH:
        raise KeyError(f"No resolver dispatch for {c}")

    snap_dir = _resolve_snapshot_dir(snapshot_id)
    df = _load_country_csvs(snap_dir, c)

    matcher = base.get_matcher()
    aux = _load_aux_dicts(c)
    resolved = _DISPATCH[c](df, matcher, aux)
    resolved = _ensure_resolver_audit_columns(resolved, c)

    target_dir = (output_dir if output_dir else STAGING_DIR / "resolved") / c
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{now_ts()}.parquet"
    resolved.to_parquet(out_path)

    stats = _match_stats(resolved)
    return {
        "country": c,
        "snapshot_dir": str(snap_dir),
        "rows_in": len(df),
        "rows_out": len(resolved),
        "output_path": str(out_path),
        **stats,
    }


@mcp.tool()
async def run_resolver(
    country: str,
    snapshot_id: str | None = None,
) -> dict:
    """Run the entity resolver for one country against a bot001 snapshot.

    Args:
        country: ISO country code (AU, CN, DE, FR, IT, JP, KR, TW, UK, US).
        snapshot_id: Optional snapshot timestamp directory (e.g.,
            "20260418_085359"). Defaults to the newest snapshot via the
            `01_raw/LATEST` pointer.

    Returns:
        Stats dict with `country`, `rows_in`, `rows_out`, `matched`,
        `rate`, `match_type_hist`, and the resolved-parquet `output_path`.
    """
    return await _run_resolver_impl(country=country, snapshot_id=snapshot_id)


def _ensure_resolver_audit_columns(df, country: str):
    resolved = df.copy()
    n = len(resolved)
    if "Resolver_Evidence" not in resolved.columns:
        resolved["Resolver_Evidence"] = None
    evidence = resolved["Resolver_Evidence"].fillna("").astype(str)
    missing_evidence = evidence.str.strip().str.lower().isin({"", "nan", "none"})
    if missing_evidence.any():
        generated = [
            (
                f"country={country};"
                f"drug_id={_clean_audit_value(row.get('Drug_ID'))};"
                f"match_type={_clean_audit_value(row.get('Match_Type'))};"
                f"confidence={_clean_audit_value(row.get('Confidence'))};"
                f"matched_name={_clean_audit_value(row.get('Matched_Name'))};"
                f"conflict_flag={_clean_audit_value(row.get('Conflict_Flag'))}"
            )
            for row in resolved.loc[missing_evidence].to_dict(orient="records")
        ]
        resolved.loc[missing_evidence, "Resolver_Evidence"] = generated
    if "Resolver_Block_Reason" not in resolved.columns:
        resolved["Resolver_Block_Reason"] = [""] * n
    else:
        block_reason = resolved["Resolver_Block_Reason"].fillna("").astype(str)
        missing_block = block_reason.str.strip().str.lower().isin({"nan", "none"})
        resolved.loc[missing_block, "Resolver_Block_Reason"] = ""
    if "Conflict_Flag" in resolved.columns:
        conflict = resolved["Conflict_Flag"].fillna("").astype(str).str.lower()
        empty_block = resolved["Resolver_Block_Reason"].fillna("").astype(str).str.strip().eq("")
        resolved.loc[
            conflict.isin({"true", "1", "yes"}) & empty_block,
            "Resolver_Block_Reason",
        ] = "CONFLICT_FLAG"
    return resolved


def _clean_audit_value(value) -> str:
    text = str(value or "").strip()
    return "" if text.lower() in {"nan", "none"} else text
