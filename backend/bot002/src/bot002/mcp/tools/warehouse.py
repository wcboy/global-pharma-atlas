"""MCP tools: bootstrap_warehouse + merge_country.

Thin wrappers around `bot002.etl.warehouse_builder`. `merge_country` also
owns the priced-parquet → (Fact_Pricing, Detail_<C>) split, replicating
the legacy `rebuild_fact_pricing.py` column mapping but targeting the
schema already present in the baseline DuckDB (so the split is driven by
`DESCRIBE`, not by a hard-coded column list).
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd

from bot002.etl import warehouse_builder as wb
from bot002.mcp.server import mcp
from bot002.mcp.tools import _common
from bot002.mcp.tools._common import latest_parquet, require_country

CURRENCY_MAP = {
    "AU": "AUD",
    "CN": "CNY",
    "DE": "EUR",
    "FR": "EUR",
    "IT": "EUR",
    "JP": "JPY",
    "KR": "KRW",
    "TW": "TWD",
    "UK": "GBP",
    "US": "USD",
    "US_NADAC": "USD",
}

_DRUG_META_COMBINATION_RE = re.compile(
    r"\b(?:and|with|combination|combinations|multivitamin|multivitamins|multimineral|multiminerals)\b",
    re.IGNORECASE,
)
_FR_NAME_SLASH_COMBINATION_RE = re.compile(r"\b[A-Z][A-Z]+/[A-Z][A-Z]+\b")
_KR_COMPONENT_SEPARATOR_RE = re.compile(r"\)\s*,\s*[A-Za-z]|[+]")


def _load_drug_combination_metadata(target_db: Path, drug_ids: pd.Series) -> dict[str, bool]:
    unique_ids = sorted(
        {
            str(value)
            for value in pd.unique(drug_ids.dropna())
            if str(value) and str(value).lower() != "nan"
        }
    )
    if not unique_ids:
        return {}

    con = duckdb.connect(str(target_db), read_only=True)
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        if "Dim_Drug" not in tables:
            return {}
        dim_cols = {row[0] for row in con.execute("DESCRIBE Dim_Drug").fetchall()}
        selected_cols = [
            col
            for col in ("generic_name_en", "generic_name_cn", "brand_name_global", "atc_code")
            if col in dim_cols
        ]
        if not selected_cols:
            return {}
        ids_df = pd.DataFrame({"Drug_ID": unique_ids})
        con.register("_drug_ids", ids_df)
        select_expr = ", ".join(f'd."{col}"' for col in selected_cols)
        meta_df = con.execute(
            f"""
            SELECT d.Drug_ID, {select_expr}
            FROM Dim_Drug d
            JOIN _drug_ids ids ON d.Drug_ID = ids.Drug_ID
            """
        ).fetchdf()
    finally:
        con.close()

    flags: dict[str, bool] = {}
    for row in meta_df.to_dict(orient="records"):
        text = " ".join(str(row.get(col) or "") for col in selected_cols)
        atc_code = str(row.get("atc_code") or "").strip().upper()
        flags[str(row["Drug_ID"])] = bool(
            _DRUG_META_COMBINATION_RE.search(text)
            or re.search(r"[+]", text)
            or "复方" in text
            or "複方" in text
            or (len(atc_code) >= 5 and atc_code.endswith("51"))
        )
    return flags


def _infer_combination_flags(
    *,
    country: str,
    target_db: Path,
    priced_df: pd.DataFrame,
    drug_ids: pd.Series,
    get,
) -> pd.Series:
    n = len(priced_df)
    signals = pd.Series([False] * n)

    normalized_drug_ids = drug_ids.fillna("").astype(str).reset_index(drop=True)
    meta_flags = _load_drug_combination_metadata(target_db, normalized_drug_ids)
    if meta_flags:
        combo_ids = {drug_id for drug_id, is_combo in meta_flags.items() if is_combo}
        signals |= normalized_drug_ids.isin(combo_ids)

    if country == "TW":
        compound_type = get("TW_Compound_Type").fillna("").astype(str)
        ingredient = get("TW_Ingredient").fillna("").astype(str)
        signals |= compound_type.str.contains(
            r"複方|复方|compound|combo", case=False, regex=True
        ).reset_index(drop=True)
        signals |= ingredient.str.contains(r"[+]", regex=True).reset_index(drop=True)
    elif country == "KR":
        ingredient_name = get("KR_Ingredient_Name").fillna("").astype(str)
        ingredient_spec = get("KR_Ingredient_Spec").fillna("").astype(str)
        signals |= ingredient_name.str.contains(r"[+]", regex=True).reset_index(drop=True)
        signals |= ingredient_spec.str.contains(_KR_COMPONENT_SEPARATOR_RE).reset_index(drop=True)
    elif country == "FR":
        drug_name = get("FR_Drug_Name").fillna("").astype(str).str.upper()
        signals |= drug_name.str.contains(_FR_NAME_SLASH_COMBINATION_RE).reset_index(drop=True)

    return signals.fillna(False).astype(int).reset_index(drop=True)


def _split_priced_to_fact_detail(
    priced_df: pd.DataFrame, country: str, target_db: Path
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split a priced parquet into fact_df + detail_df matching DB schema.

    Column names in the priced parquet are matched case-insensitively
    against the target DB's Fact_Pricing / Detail_<C> schemas. Missing
    columns are filled with None; numeric columns are coerced with
    errors="coerce".
    """
    wb._ensure_post_baseline_schema(target_db)

    con = duckdb.connect(str(target_db), read_only=True)
    try:
        fact_target_cols = [r[0] for r in con.execute("DESCRIBE Fact_Pricing").fetchall()]
        detail_target_cols = [r[0] for r in con.execute(f'DESCRIBE "Detail_{country}"').fetchall()]
        next_fact_id = int(
            con.execute("SELECT COALESCE(MAX(fact_id), 0) + 1 FROM Fact_Pricing").fetchone()[0]
        )
        next_detail_id = int(
            con.execute(
                f'SELECT COALESCE(MAX(detail_id), 0) + 1 FROM "Detail_{country}"'
            ).fetchone()[0]
        )
    finally:
        con.close()

    n = len(priced_df)
    col_map_lower = {c.lower(): c for c in priced_df.columns}

    def get(name: str) -> pd.Series:
        actual = col_map_lower.get(name.lower())
        if actual is None:
            return pd.Series([None] * n)
        return priced_df[actual]

    fact_df = pd.DataFrame()
    fact_df["fact_id"] = range(next_fact_id, next_fact_id + n)
    fact_df["Drug_ID"] = get("Drug_ID").fillna("UNMAPPED").astype(str)
    fact_df["Country"] = country
    fact_df["Currency"] = CURRENCY_MAP[country]
    fact_df["Year"] = pd.to_numeric(get("Year"), errors="coerce").astype("Int64")
    fact_df["Month"] = pd.to_numeric(get("Month"), errors="coerce").astype("Int64")
    fact_df["Price_Raw"] = pd.to_numeric(get("Price_Raw"), errors="coerce")
    fact_df["Unit_Price_Raw"] = pd.to_numeric(get("Unit_Price_Raw"), errors="coerce")
    fact_df["Price_Per_DDD"] = pd.to_numeric(get("Price_Per_DDD"), errors="coerce")
    fact_df["Quote_Unit"] = get("Quote_Unit").fillna("pack")
    fact_df["Normalization_Strategy"] = get("Normalization_Strategy").fillna(
        "price_per_active_content"
    )
    fact_df["Quote_Category"] = get("Quote_Category").fillna("ACTIVE_CONTENT")
    fact_df["Comparable_Unit"] = get("Comparable_Unit").fillna("LCU_PER_MG")
    fact_df["Comparable_Scope"] = get("Comparable_Scope").fillna("active_content_mg")
    fact_df["Country_Pipeline"] = get("Country_Pipeline").fillna(f"{country}_pricing")
    fact_df["Pricing_Evidence"] = get("Pricing_Evidence").fillna("")
    fact_df["Resolver_Evidence"] = get("Resolver_Evidence").fillna("")
    fact_df["Resolver_Block_Reason"] = get("Resolver_Block_Reason").fillna("")
    fact_df["Normalized_Spec_Value"] = pd.to_numeric(get("Spec_Value"), errors="coerce")
    fact_df["Normalized_Spec_Unit"] = get("Spec_Unit")
    fact_df["Pack_Size"] = pd.to_numeric(get("Pack_Size"), errors="coerce")
    fact_df["Is_Liquid"] = pd.to_numeric(get("Is_Liquid"), errors="coerce").fillna(0).astype(int)
    match_type = get("Match_Type").fillna("")
    fact_df["Is_Master_Fallback"] = match_type.apply(
        lambda x: 1 if x in ("Fuzzy", "LLM_Recovered") else 0
    ).astype(int)
    fact_df["Match_Type"] = get("Match_Type")
    fact_df["Match_Score"] = pd.to_numeric(get("Confidence"), errors="coerce")
    fact_df["Is_Combination"] = _infer_combination_flags(
        country=country,
        target_db=target_db,
        priced_df=priced_df,
        drug_ids=fact_df["Drug_ID"],
        get=get,
    )
    fact_df["Dosage_Form_Std"] = get("Dosage_Form_Std")
    fact_df["Route_Group"] = get("Route_Group")
    fact_df["Drug_Type"] = None
    fact_df["UK_Tariff_Category"] = (
        get("UK_tariff_category") if country == "UK" else pd.Series([None] * n)
    )
    fact_df["detail_id"] = range(next_detail_id, next_detail_id + n)

    missing_fact = [c for c in fact_target_cols if c not in fact_df.columns]
    if missing_fact:
        raise KeyError(f"Fact_Pricing target columns not built by splitter: {missing_fact}")
    fact_df = fact_df[fact_target_cols]

    detail_df = pd.DataFrame()
    detail_df["detail_id"] = range(next_detail_id, next_detail_id + n)
    for col in detail_target_cols:
        if col == "detail_id":
            continue
        if col == "Currency.1":
            detail_df[col] = CURRENCY_MAP[country]
            continue
        actual = col_map_lower.get(col.lower())
        if actual is not None:
            detail_df[col] = priced_df[actual].astype(str).replace({"nan": None, "": None})
        else:
            detail_df[col] = None
    detail_df = detail_df[detail_target_cols]

    return fact_df, detail_df


async def _bootstrap_impl(confirm: str, source: str | None = None) -> dict:
    if confirm != "REBUILD_ALL":
        raise ValueError(
            "bootstrap_warehouse is destructive; pass confirm='REBUILD_ALL' to proceed."
        )
    return wb.bootstrap(source=Path(source) if source else None)


async def _merge_country_impl(
    country: str,
    priced_path: str | None = None,
    db_path: str | None = None,
) -> dict:
    c = require_country(country)
    if priced_path:
        src = Path(priced_path)
        if not src.exists():
            raise FileNotFoundError(f"Priced parquet missing: {src}")
    else:
        cdir = _common.STAGING_DIR / "priced" / c
        if not cdir.exists():
            raise FileNotFoundError(f"No priced dir for {c}: {cdir}")
        src = latest_parquet(cdir)

    target_db = Path(db_path) if db_path else wb.PRIMARY_DB
    if not target_db.exists():
        raise FileNotFoundError(f"Warehouse missing — run bootstrap_warehouse first: {target_db}")

    priced = pd.read_parquet(src)
    fact_df, detail_df = _split_priced_to_fact_detail(priced, c, target_db)

    result = wb.merge_country(
        country=c,
        fact_df=fact_df,
        detail_df=detail_df,
        source_file=src.name,
        db_path=target_db,
    )
    result["priced_path"] = str(src)
    return result


@mcp.tool()
async def bootstrap_warehouse(confirm: str, source: str | None = None) -> dict:
    """Install PRIMARY_DB by cloning the baseline warehouse.

    Destructive: archives and removes any existing PRIMARY_DB first.

    Args:
        confirm: Must be the literal string ``"REBUILD_ALL"`` — guards against
            accidental rebuilds.
        source: Optional baseline DB path. Defaults to the canonical
            ``master_database_v3_baseline.duckdb``.

    Returns:
        Dict with ``warehouse_path``, ``source``, ``archived_to`` (or None),
        and ``table_stats`` (per-table row counts).
    """
    return await _bootstrap_impl(confirm=confirm, source=source)


@mcp.tool()
async def merge_country(
    country: str,
    priced_path: str | None = None,
) -> dict:
    """Merge one country's priced parquet into the warehouse transactionally.

    Reads the priced parquet (latest under ``03_staging/priced/<C>/`` or the
    explicit ``priced_path``), splits it into Fact_Pricing + Detail_<C>
    DataFrames using the target DB's current schema, then DELETEs the
    country's existing rows and INSERTs the new ones inside a single
    transaction. Writes one Audit_Log row on success.

    Args:
        country: ISO country code.
        priced_path: Optional path to a specific priced parquet. Defaults
            to the newest parquet in ``03_staging/priced/<C>/``.

    Returns:
        Dict with ``country``, ``fact_rows_replaced``, ``detail_rows_replaced``,
        ``audit_log_id``, ``warehouse_path``, and ``priced_path``.
    """
    return await _merge_country_impl(country=country, priced_path=priced_path)
