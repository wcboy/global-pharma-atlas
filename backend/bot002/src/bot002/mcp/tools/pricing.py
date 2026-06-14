"""MCP tool: run_pricing_adapter.

Reads a country's resolved parquet, runs the full per-row pricing pipeline
(adapter → DDD normalization → dosage classification), and writes a single
priced parquet to `03_staging/priced/<C>/<ts>.parquet`. The Fact/Detail
split happens at the warehouse-merge boundary (T25).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from bot002.config import BOT002_DATA_ROOT
from bot002.mcp.server import mcp
from bot002.mcp.tools._common import (
    STAGING_DIR,
    latest_parquet,
    now_ts,
    require_country,
)
from bot002.pricing import (
    adapter_au,
    adapter_cn,
    adapter_de,
    adapter_fr,
    adapter_it,
    adapter_jp,
    adapter_kr,
    adapter_tw,
    adapter_uk,
    adapter_us,
    adapter_us_nadac,
)
from bot002.pricing.classifiers import RESULT_COLUMNS, classify_dosage_form, result_to_dict
from bot002.pricing.normalizer import (
    PRICING_COLUMNS,
    build_ddd_lookup,
    compute_pricing,
    pricing_result_to_dict,
)

MASTER_DIR = BOT002_DATA_ROOT / "02_dictionaries" / "resolver"
ROOT_CSV = MASTER_DIR / "001_ROOT_EXPANDED.csv"

ADAPTERS = {
    "AU": adapter_au.AdapterAU,
    "CN": adapter_cn.AdapterCN,
    "DE": adapter_de.AdapterDE,
    "FR": adapter_fr.AdapterFR,
    "IT": adapter_it.AdapterIT,
    "JP": adapter_jp.AdapterJP,
    "KR": adapter_kr.AdapterKR,
    "TW": adapter_tw.AdapterTW,
    "UK": adapter_uk.AdapterUK,
    "US": adapter_us.AdapterUS,
    "US_NADAC": adapter_us_nadac.AdapterUSNADAC,
}

_DDD_LOOKUP_CACHE: dict | None = None


def _get_ddd_lookup() -> dict:
    global _DDD_LOOKUP_CACHE
    if _DDD_LOOKUP_CACHE is None:
        if ROOT_CSV.exists():
            _DDD_LOOKUP_CACHE = build_ddd_lookup(ROOT_CSV)
        else:
            _DDD_LOOKUP_CACHE = {}
    return _DDD_LOOKUP_CACHE


def _process_row(row: dict, adapter, ddd_lookup: dict, country: str) -> dict:
    ar = adapter.adapt(row)
    raw_drug_id = row.get("Drug_ID")
    drug_id = str(raw_drug_id).strip() if raw_drug_id is not None else ""
    if drug_id in ("", "nan", "None"):
        ddd_info = None
    else:
        ddd_info = ddd_lookup.get(drug_id)
    dfr = classify_dosage_form(row, country)
    pr = compute_pricing(ar, ddd_info=ddd_info, route_group=dfr.Route_Group)

    out = dict(row)
    pr_dict = pricing_result_to_dict(pr)
    for col in PRICING_COLUMNS:
        out[col] = pr_dict[col]
    cls_dict = result_to_dict(dfr)
    for col in RESULT_COLUMNS:
        out[col] = cls_dict[col]
    out["Resolver_Evidence"] = _resolver_evidence(row, country)
    out["Resolver_Block_Reason"] = _resolver_block_reason(row)
    return out


def _resolver_evidence(row: dict, country: str) -> str:
    existing = str(row.get("Resolver_Evidence") or "").strip()
    if existing and existing.lower() not in {"nan", "none"}:
        return existing
    return (
        f"country={country};"
        f"drug_id={str(row.get('Drug_ID') or '').strip()};"
        f"match_type={str(row.get('Match_Type') or '').strip()};"
        f"confidence={str(row.get('Confidence') or '').strip()};"
        f"matched_name={str(row.get('Matched_Name') or '').strip()};"
        f"conflict_flag={str(row.get('Conflict_Flag') or '').strip()}"
    )


def _resolver_block_reason(row: dict) -> str:
    existing = str(row.get("Resolver_Block_Reason") or "").strip()
    if existing and existing.lower() not in {"nan", "none"}:
        return existing
    conflict = str(row.get("Conflict_Flag") or "").strip().lower()
    if conflict in {"true", "1", "yes"}:
        return "CONFLICT_FLAG"
    return ""


def _resolve_resolved_parquet(country: str, resolved_path: str | None) -> Path:
    if resolved_path:
        p = Path(resolved_path)
        if not p.exists():
            raise FileNotFoundError(f"Resolved parquet missing: {p}")
        return p
    cdir = STAGING_DIR / "resolved" / country
    if not cdir.exists():
        raise FileNotFoundError(f"No resolved dir for {country}: {cdir}")
    return latest_parquet(cdir)


async def _run_pricing_impl(
    country: str,
    resolved_path: str | None = None,
    output_dir: Path | None = None,
    ddd_lookup: dict | None = None,
) -> dict:
    c = require_country(country)
    if c not in ADAPTERS:
        raise KeyError(f"No pricing adapter for {c}")

    src = _resolve_resolved_parquet(c, resolved_path)
    resolved = pd.read_parquet(src)

    adapter = ADAPTERS[c]()
    lookup = ddd_lookup if ddd_lookup is not None else _get_ddd_lookup()

    columns = list(resolved.columns)
    rows_out = [
        _process_row(dict(zip(columns, values)), adapter, lookup, c)
        for values in resolved.itertuples(index=False, name=None)
    ]
    priced = pd.DataFrame(rows_out) if rows_out else resolved.copy()

    target_dir = (output_dir if output_dir else STAGING_DIR / "priced") / c
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{now_ts()}.parquet"
    priced.to_parquet(out_path)

    stats = {
        "rows_in": len(resolved),
        "rows_out": len(priced),
        "price_raw_nonnull": int(priced["Price_Raw"].notna().sum())
        if "Price_Raw" in priced.columns
        else 0,
        "unit_price_nonnull": int(priced["Unit_Price_Raw"].notna().sum())
        if "Unit_Price_Raw" in priced.columns
        else 0,
        "price_per_ddd_nonnull": int(priced["Price_Per_DDD"].notna().sum())
        if "Price_Per_DDD" in priced.columns
        else 0,
        "ddd_lookup_size": len(lookup),
    }
    return {
        "country": c,
        "resolved_path": str(src),
        "output_path": str(out_path),
        **stats,
    }


@mcp.tool()
async def run_pricing_adapter(
    country: str,
    resolved_path: str | None = None,
) -> dict:
    """Run the full pricing pipeline for one country.

    Reads the resolved parquet (latest under `03_staging/resolved/<C>/` or
    the explicit `resolved_path`), runs adapter → DDD normalization →
    dosage classification per row, and writes a priced parquet to
    `03_staging/priced/<C>/<ts>.parquet`.

    Args:
        country: ISO country code.
        resolved_path: Optional path to a specific resolved parquet.
            Defaults to the newest parquet in `03_staging/resolved/<C>/`.

    Returns:
        Stats dict: `country`, `rows_in`, `rows_out`, `price_raw_nonnull`,
        `unit_price_nonnull`, `price_per_ddd_nonnull`, `ddd_lookup_size`,
        and `output_path`.
    """
    return await _run_pricing_impl(country=country, resolved_path=resolved_path)
