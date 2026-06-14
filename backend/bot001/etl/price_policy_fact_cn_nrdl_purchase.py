#!/usr/bin/env python3
"""ETL for 2018-2023 CN national-negotiation purchase-price increment.

Source files are one workbook per generic name. The source is order-level
procurement data, but this module maps it into the existing BOT001 CN washed
schema so it can be appended as an increment without changing downstream
country-specific table contracts.
"""

from __future__ import annotations

import json
import os
import sys
import types
from collections.abc import Mapping
from pathlib import Path

import duckdb
import pandas as pd

ETL_DIR = Path(__file__).resolve().parent
BOT001_DIR = ETL_DIR.parent
BOT003_ROOT = BOT001_DIR.parent.parent
BOT002_SRC = BOT003_ROOT / "backend" / "bot002" / "src"
if str(ETL_DIR) not in sys.path:
    sys.path.insert(0, str(ETL_DIR))
if str(BOT002_SRC) not in sys.path:
    sys.path.insert(0, str(BOT002_SRC))

from bot002.pricing.adapter_cn import AdapterCN  # noqa: E402
from bot002.pricing.classifiers import (  # noqa: E402
    classify_dosage_form,
    result_to_dict,
)
from bot002.pricing.normalizer import (  # noqa: E402
    build_ddd_lookup,
    compute_pricing,
    pricing_result_to_dict,
)
from price_policy_fact_cn import OUTPUT_COLUMNS as CN_BASE_COLUMNS  # noqa: E402

SOURCE_LABEL = "国谈药物18-23采购价"
PIPELINE_TAG = "CN_nrdl_purchase_pricing"
COUNTRY = "CN"
CURRENCY = "CNY"
RAW_SOURCE_DIR = Path(
    os.getenv(
        "CN_NRDL_PURCHASE_RAW_DIR",
        "data/RAW_DATA/CN/nrdl_purchase",
    )
)
DEFAULT_INCREMENT_CSV = BOT003_ROOT / "data" / "WASHED_DATA" / "002_CN_nrdl_purchase_2018_2023.csv"
DEFAULT_CN_CSV = BOT003_ROOT / "data" / "WASHED_DATA" / "002_CN.csv"
DEFAULT_DB = BOT003_ROOT / "data" / "04_warehouse" / "master_database_v3.duckdb"
ROOT_CSV = BOT003_ROOT / "data" / "02_dictionaries" / "resolver" / "001_ROOT_EXPANDED.csv"

CN_DYNAMIC_COLUMNS = ["CN_transaction_status_202506"]
CN_WASHED_COLUMNS = list(CN_BASE_COLUMNS) + [
    c for c in CN_DYNAMIC_COLUMNS if c not in CN_BASE_COLUMNS
]

PURCHASE_COLUMN_MAPPING = {
    "通用名": "generic_name_cn",
    "注册名称": "original_drug_name",
    "规格名称": "CN_strength",
    "剂型名称": "CN_dosage_form",
    "生产企业名称": "CN_manufacturer",
    "招采药品代码": "CN_drug_code",
    "最小包装数量": "CN_conversion_ratio",
    "采购价格": "CN_listing_price",
    "医保区划名称": "CN_province",
    "项目名称": "CN_price_formation",
    "单位制剂价格": "CN_unit_comparable_price",
}


def _manual_load_dotenv(path: Path | str, override: bool = False) -> bool:
    path = Path(path)
    if not path.exists():
        return False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if override or key not in os.environ:
            os.environ[key] = value
    return True


def _ensure_dotenv_module() -> None:
    """Provide a tiny dotenv fallback for environments without python-dotenv."""
    if "dotenv" in sys.modules:
        return
    module = types.ModuleType("dotenv")

    def load_dotenv(path=None, override: bool = False, **_kwargs):
        return _manual_load_dotenv(path or ".env", override=override)

    module.load_dotenv = load_dotenv
    sys.modules["dotenv"] = module


def _clean_cell(value) -> str | None:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


def _get_case_insensitive(df: pd.DataFrame, column: str) -> pd.Series:
    lower_map = {str(c).lower(): c for c in df.columns}
    actual = lower_map.get(column.lower())
    if actual is None:
        return pd.Series([None] * len(df), index=df.index)
    return df[actual]


def transform_purchase_frame(
    raw: pd.DataFrame,
    *,
    output_columns: list[str] | None = None,
    start_year: int = 2018,
    end_year: int = 2023,
) -> pd.DataFrame:
    """Map one raw purchase DataFrame into the BOT001 CN washed schema."""
    output_columns = output_columns or CN_WASHED_COLUMNS
    if raw.empty:
        return pd.DataFrame(columns=output_columns)

    df = pd.DataFrame(index=raw.index)
    purchase_time = pd.to_datetime(_get_case_insensitive(raw, "采购时间"), errors="coerce")
    df["year"] = purchase_time.dt.year.astype("Int64")
    df["month"] = purchase_time.dt.month.astype("Int64")

    valid_year = df["year"].between(start_year, end_year)
    df = df.loc[valid_year].copy()
    raw = raw.loc[valid_year].copy()
    purchase_time = purchase_time.loc[valid_year]
    if df.empty:
        return pd.DataFrame(columns=output_columns)

    df["country"] = COUNTRY
    df["currency"] = CURRENCY
    df["source"] = SOURCE_LABEL
    df["CN_listing_time"] = purchase_time.dt.strftime("%Y-%m-%d")

    for source_col, target_col in PURCHASE_COLUMN_MAPPING.items():
        df[target_col] = _get_case_insensitive(raw, source_col).map(_clean_cell)

    if "original_drug_name" not in df or df["original_drug_name"].isna().all():
        df["original_drug_name"] = df.get("generic_name_cn")

    for col in output_columns:
        if col not in df.columns:
            df[col] = None

    return df[output_columns].reset_index(drop=True)


def iter_purchase_files(source_dir: Path = RAW_SOURCE_DIR) -> list[Path]:
    """Return sorted source xlsx files, excluding Excel lock files."""
    return sorted(p for p in Path(source_dir).glob("*.xlsx") if not p.name.startswith("~$"))


def process_purchase_file(
    xlsx_path: Path | str,
    *,
    output_columns: list[str] | None = None,
) -> pd.DataFrame:
    """Read one source workbook and return BOT001 CN washed rows."""
    path = Path(xlsx_path)
    raw = pd.read_excel(path, sheet_name="数据", dtype=object)
    return transform_purchase_frame(raw, output_columns=output_columns)


def write_increment_csv(
    source_dir: Path = RAW_SOURCE_DIR,
    output_path: Path = DEFAULT_INCREMENT_CSV,
    *,
    output_columns: list[str] | None = None,
) -> dict:
    """Convert all readable source workbooks into one increment CSV."""
    output_columns = output_columns or CN_WASHED_COLUMNS
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    stats = {
        "source_dir": str(source_dir),
        "output_path": str(output_path),
        "files_seen": 0,
        "files_ok": 0,
        "files_failed": 0,
        "rows_written": 0,
        "failed_files": [],
    }

    first = True
    for file_path in iter_purchase_files(source_dir):
        stats["files_seen"] += 1
        try:
            chunk = process_purchase_file(file_path, output_columns=output_columns)
        except Exception as exc:  # corrupt source files should not abort the whole import
            stats["files_failed"] += 1
            stats["failed_files"].append({"file": str(file_path), "error": str(exc)})
            continue

        chunk.to_csv(
            output_path,
            mode="w" if first else "a",
            header=first,
            index=False,
            encoding="utf-8-sig" if first else "utf-8",
        )
        first = False
        stats["files_ok"] += 1
        stats["rows_written"] += int(len(chunk))

    if first:
        pd.DataFrame(columns=output_columns).to_csv(output_path, index=False, encoding="utf-8-sig")

    manifest_path = output_path.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    stats["manifest_path"] = str(manifest_path)
    return stats


def append_increment_to_cn_csv(
    increment_csv: Path = DEFAULT_INCREMENT_CSV,
    cn_csv: Path = DEFAULT_CN_CSV,
) -> dict:
    """Append the generated increment CSV to the canonical BOT001 CN CSV."""
    increment_csv = Path(increment_csv)
    cn_csv = Path(cn_csv)
    if not increment_csv.exists():
        raise FileNotFoundError(f"increment CSV missing: {increment_csv}")
    if not cn_csv.exists():
        raise FileNotFoundError(f"CN CSV missing: {cn_csv}")

    current_header = pd.read_csv(cn_csv, nrows=0, encoding="utf-8-sig").columns.tolist()
    inc_header = pd.read_csv(increment_csv, nrows=0, encoding="utf-8-sig").columns.tolist()
    if current_header != inc_header:
        raise ValueError(f"increment header does not match CN CSV header: {inc_header}")

    rows = 0
    with open(cn_csv, "ab") as target, open(increment_csv, "rb") as source:
        first_line = source.readline()
        if not first_line:
            return {"rows_appended": 0, "cn_csv": str(cn_csv)}
        for line in source:
            target.write(line)
            rows += 1
    return {"rows_appended": rows, "cn_csv": str(cn_csv), "increment_csv": str(increment_csv)}


def _resolver_evidence(row: Mapping, country: str = COUNTRY) -> str:
    return (
        f"country={country};"
        f"drug_id={str(row.get('Drug_ID') or '').strip()};"
        f"match_type={str(row.get('Match_Type') or '').strip()};"
        f"confidence={str(row.get('Confidence') or '').strip()};"
        f"matched_name={str(row.get('Matched_Name') or '').strip()};"
        f"conflict_flag={str(row.get('Conflict_Flag') or '').strip()}"
    )


def _lookup_resolver(row: Mapping, resolver_lookup: Mapping[tuple[str, str], Mapping]) -> dict:
    name = str(row.get("generic_name_cn") or "").strip()
    code = str(row.get("CN_drug_code") or "").strip()
    result = resolver_lookup.get((name, code)) or resolver_lookup.get((name, ""))
    if result:
        out = dict(result)
    else:
        out = {
            "Drug_ID": "UNMAPPED",
            "Match_Type": "Unmatched",
            "Confidence": 0.0,
            "Matched_Name": None,
            "Conflict_Flag": False,
        }
    out.setdefault("Conflict_Flag", False)
    return out


_PRICE_CACHE_COLUMNS = (
    "Drug_ID",
    "generic_name_cn",
    "original_drug_name",
    "CN_strength",
    "CN_dosage_form",
    "CN_listing_price",
    "CN_unit_comparable_price",
    "CN_conversion_ratio",
)


def _price_cache_key(row: Mapping) -> tuple:
    return tuple(str(row.get(col) or "").strip() for col in _PRICE_CACHE_COLUMNS)


def prepare_priced_chunk(
    washed_df: pd.DataFrame,
    *,
    resolver_lookup: Mapping[tuple[str, str], Mapping],
    ddd_lookup: Mapping | None = None,
    pricing_cache: dict[tuple, dict] | None = None,
) -> pd.DataFrame:
    """Resolve and price a BOT001 CN washed chunk for warehouse insertion."""
    ddd_lookup = ddd_lookup if ddd_lookup is not None else build_ddd_lookup(ROOT_CSV)
    pricing_cache = pricing_cache if pricing_cache is not None else {}
    adapter = AdapterCN()
    columns = list(washed_df.columns)
    out_rows = []

    for values in washed_df.itertuples(index=False, name=None):
        row = dict(zip(columns, values, strict=True))
        resolved = _lookup_resolver(row, resolver_lookup)
        row.update(resolved)
        row["Resolver_Evidence"] = _resolver_evidence(row)
        row["Resolver_Block_Reason"] = "CONFLICT_FLAG" if bool(row.get("Conflict_Flag")) else ""

        cache_key = _price_cache_key(row)
        cached = pricing_cache.get(cache_key)
        if cached is None:
            dosage = classify_dosage_form(row, COUNTRY)
            ar = adapter.adapt(row)
            drug_id = str(row.get("Drug_ID") or "").strip()
            ddd_info = ddd_lookup.get(drug_id) if drug_id else None
            pricing = compute_pricing(ar, ddd_info=ddd_info, route_group=dosage.Route_Group)

            cached = {}
            cached.update(pricing_result_to_dict(pricing))
            cached.update(result_to_dict(dosage))
            cached["Country_Pipeline"] = PIPELINE_TAG
            evidence = str(cached.get("Pricing_Evidence") or "").rstrip(";")
            cached["Pricing_Evidence"] = f"{evidence};data_source={SOURCE_LABEL}"
            pricing_cache[cache_key] = cached

        row.update(cached)
        row["source"] = SOURCE_LABEL
        out_rows.append(row)

    return pd.DataFrame(out_rows)


def build_resolver_lookup(unique_rows: pd.DataFrame) -> dict[tuple[str, str], dict]:
    """Resolve unique CN name/code pairs and return a lookup for chunk pricing."""
    _ensure_dotenv_module()
    _manual_load_dotenv(BOT003_ROOT / "backend" / "bot002" / ".env")
    _manual_load_dotenv(BOT003_ROOT / ".env", override=False)

    from bot002.resolvers import base, country_cn

    cn_dict = base.load_json(base.MASTER_DIR / "cn_drug_name_dict.json")
    llm_dict = base.load_json(base.STAGING_DIR / "global_unmapped_llm_dict.json")
    cols = ["generic_name_cn", "CN_drug_code"]
    unique = unique_rows[cols].drop_duplicates().reset_index(drop=True)
    resolved = country_cn.resolve_batch(unique, base.get_matcher(), cn_dict, llm_dict)

    lookup: dict[tuple[str, str], dict] = {}
    for row in resolved.to_dict(orient="records"):
        key = (
            str(row.get("generic_name_cn") or "").strip(),
            str(row.get("CN_drug_code") or "").strip(),
        )
        lookup[key] = {
            "Drug_ID": row.get("Drug_ID") or "UNMAPPED",
            "Match_Type": row.get("Match_Type") or "Unmatched",
            "Confidence": row.get("Confidence") or 0.0,
            "Matched_Name": row.get("Matched_Name"),
            "Conflict_Flag": row.get("Conflict_Flag", False),
        }
    return lookup


def collect_unique_resolver_rows(csv_path: Path, *, chunksize: int = 250_000) -> pd.DataFrame:
    """Collect unique CN resolver keys from a generated increment CSV."""
    seen = set()
    rows = []
    for chunk in pd.read_csv(
        csv_path,
        usecols=["generic_name_cn", "CN_drug_code"],
        dtype=str,
        chunksize=chunksize,
        encoding="utf-8-sig",
    ):
        chunk = chunk.fillna("")
        for name, code in chunk.drop_duplicates().itertuples(index=False, name=None):
            key = (str(name).strip(), str(code).strip())
            if key not in seen:
                seen.add(key)
                rows.append({"generic_name_cn": key[0], "CN_drug_code": key[1]})
    return pd.DataFrame(rows, columns=["generic_name_cn", "CN_drug_code"])


def _table_columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    return [row[1] for row in con.execute(f'PRAGMA table_info("{table}")').fetchall()]


def _get_series(df: pd.DataFrame, name: str, default=None) -> pd.Series:
    lower_map = {c.lower(): c for c in df.columns}
    actual = lower_map.get(name.lower())
    if actual is None:
        return pd.Series([default] * len(df), index=df.index)
    return df[actual]


def _build_fact_detail(
    priced_df: pd.DataFrame,
    con: duckdb.DuckDBPyConnection,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    fact_cols = _table_columns(con, "Fact_Pricing")
    detail_cols = _table_columns(con, "Detail_CN")
    n = len(priced_df)

    next_fact_id = int(
        con.execute("SELECT COALESCE(MAX(fact_id), 0) + 1 FROM Fact_Pricing").fetchone()[0]
    )
    next_detail_id = int(
        con.execute('SELECT COALESCE(MAX(detail_id), 0) + 1 FROM "Detail_CN"').fetchone()[0]
    )

    fact = pd.DataFrame(index=priced_df.index)
    fact["fact_id"] = range(next_fact_id, next_fact_id + n)
    fact["Drug_ID"] = _get_series(priced_df, "Drug_ID", "UNMAPPED").fillna("UNMAPPED").astype(str)
    fact["Country"] = COUNTRY
    fact["Currency"] = CURRENCY
    fact["Year"] = pd.to_numeric(_get_series(priced_df, "year"), errors="coerce").astype("Int64")
    fact["Month"] = pd.to_numeric(_get_series(priced_df, "month"), errors="coerce").astype("Int64")
    fact["Price_Raw"] = pd.to_numeric(_get_series(priced_df, "Price_Raw"), errors="coerce")
    fact["Unit_Price_Raw"] = pd.to_numeric(
        _get_series(priced_df, "Unit_Price_Raw"), errors="coerce"
    )
    fact["Price_Per_DDD"] = pd.to_numeric(_get_series(priced_df, "Price_Per_DDD"), errors="coerce")
    fact["Normalized_Spec_Value"] = pd.to_numeric(
        _get_series(priced_df, "Spec_Value"), errors="coerce"
    )
    fact["Normalized_Spec_Unit"] = _get_series(priced_df, "Spec_Unit")
    fact["Pack_Size"] = pd.to_numeric(_get_series(priced_df, "Pack_Size"), errors="coerce")
    fact["Is_Liquid"] = (
        pd.to_numeric(_get_series(priced_df, "Is_Liquid"), errors="coerce").fillna(0).astype(int)
    )
    match_type = _get_series(priced_df, "Match_Type").fillna("")
    fact["Is_Master_Fallback"] = match_type.astype(str).isin({"Fuzzy", "LLM_Recovered"}).astype(int)
    fact["Match_Type"] = match_type
    fact["Match_Score"] = pd.to_numeric(_get_series(priced_df, "Confidence"), errors="coerce")
    fact["Is_Combination"] = 0
    fact["Dosage_Form_Std"] = _get_series(priced_df, "Dosage_Form_Std")
    fact["Route_Group"] = _get_series(priced_df, "Route_Group")
    fact["Drug_Type"] = None
    fact["UK_Tariff_Category"] = None
    fact["detail_id"] = range(next_detail_id, next_detail_id + n)
    for col in (
        "Quote_Unit",
        "Normalization_Strategy",
        "Quote_Category",
        "Comparable_Unit",
        "Comparable_Scope",
        "Country_Pipeline",
        "Pricing_Evidence",
        "Resolver_Evidence",
        "Resolver_Block_Reason",
    ):
        fact[col] = _get_series(priced_df, col, "")

    for col in fact_cols:
        if col not in fact.columns:
            fact[col] = _get_series(priced_df, col)
    fact = fact[fact_cols]

    detail = pd.DataFrame(index=priced_df.index)
    detail["detail_id"] = range(next_detail_id, next_detail_id + n)
    for col in detail_cols:
        if col == "detail_id":
            continue
        detail[col] = _get_series(priced_df, col)
    detail = detail[detail_cols]

    return fact.reset_index(drop=True), detail.reset_index(drop=True)


def append_priced_dataframe_to_warehouse(
    priced_df: pd.DataFrame,
    *,
    db_path: Path = DEFAULT_DB,
    source_file: str = SOURCE_LABEL,
    pipeline_tag: str = PIPELINE_TAG,
    replace_existing: bool = True,
) -> dict:
    """Append one priced DataFrame to DuckDB, replacing prior rows for this increment."""
    if priced_df.empty:
        return {
            "inserted_rows": 0,
            "removed_existing_rows": 0,
            "db_path": str(db_path),
            "pipeline_tag": pipeline_tag,
        }

    con = duckdb.connect(str(db_path))
    registered = False
    try:
        con.execute("BEGIN TRANSACTION")
        removed = 0
        if replace_existing:
            removed = con.execute(
                """
                SELECT COUNT(*) FROM Fact_Pricing
                WHERE Country = ? AND Country_Pipeline = ?
                """,
                [COUNTRY, pipeline_tag],
            ).fetchone()[0]
            con.execute(
                """
                DELETE FROM Detail_CN
                WHERE detail_id IN (
                    SELECT detail_id FROM Fact_Pricing
                    WHERE Country = ? AND Country_Pipeline = ?
                )
                """,
                [COUNTRY, pipeline_tag],
            )
            con.execute(
                "DELETE FROM Fact_Pricing WHERE Country = ? AND Country_Pipeline = ?",
                [COUNTRY, pipeline_tag],
            )

        fact, detail = _build_fact_detail(priced_df, con)
        con.register("_nrdl_fact", fact)
        con.register("_nrdl_detail", detail)
        registered = True
        con.execute('INSERT INTO "Detail_CN" SELECT * FROM _nrdl_detail')
        con.execute("INSERT INTO Fact_Pricing SELECT * FROM _nrdl_fact")

        audit_id = None
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        if "Audit_Log" in tables:
            audit_id = con.execute("SELECT COALESCE(MAX(log_id), 0) + 1 FROM Audit_Log").fetchone()[
                0
            ]
            con.execute(
                """
                INSERT INTO Audit_Log
                    (log_id, timestamp, action, country, affected_rows,
                     description, source_file, checksum)
                VALUES
                    (?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, NULL)
                """,
                [
                    audit_id,
                    "MERGE_PIPELINE",
                    COUNTRY,
                    len(priced_df),
                    f"merge_pipeline: {pipeline_tag}",
                    source_file,
                ],
            )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        if registered:
            con.unregister("_nrdl_fact")
            con.unregister("_nrdl_detail")
        con.close()

    return {
        "inserted_rows": int(len(priced_df)),
        "removed_existing_rows": int(removed),
        "audit_log_id": int(audit_id) if audit_id is not None else None,
        "db_path": str(db_path),
        "pipeline_tag": pipeline_tag,
    }


def append_priced_csv_to_warehouse(
    increment_csv: Path = DEFAULT_INCREMENT_CSV,
    *,
    db_path: Path = DEFAULT_DB,
    chunksize: int = 100_000,
) -> dict:
    """Resolve, price, and append a generated increment CSV to DuckDB in chunks."""
    unique = collect_unique_resolver_rows(increment_csv)
    resolver_lookup = build_resolver_lookup(unique)
    ddd_lookup = build_ddd_lookup(ROOT_CSV)

    total_inserted = 0
    total_removed = 0
    first = True
    pricing_cache: dict[tuple, dict] = {}
    for washed_chunk in pd.read_csv(
        increment_csv,
        dtype=str,
        chunksize=chunksize,
        encoding="utf-8-sig",
        low_memory=False,
    ):
        priced = prepare_priced_chunk(
            washed_chunk,
            resolver_lookup=resolver_lookup,
            ddd_lookup=ddd_lookup,
            pricing_cache=pricing_cache,
        )
        result = append_priced_dataframe_to_warehouse(
            priced,
            db_path=db_path,
            source_file=SOURCE_LABEL,
            replace_existing=first,
        )
        total_inserted += result["inserted_rows"]
        total_removed += result["removed_existing_rows"]
        first = False

    return {
        "inserted_rows": total_inserted,
        "removed_existing_rows": total_removed,
        "db_path": str(db_path),
        "pipeline_tag": PIPELINE_TAG,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", default=str(RAW_SOURCE_DIR))
    parser.add_argument("--increment-csv", default=str(DEFAULT_INCREMENT_CSV))
    parser.add_argument("--cn-csv", default=str(DEFAULT_CN_CSV))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--skip-write-increment", action="store_true")
    parser.add_argument("--append-cn-csv", action="store_true")
    parser.add_argument("--append-warehouse", action="store_true")
    parser.add_argument("--chunksize", type=int, default=100_000)
    args = parser.parse_args(argv)

    increment_csv = Path(args.increment_csv)
    if not args.skip_write_increment:
        stats = write_increment_csv(Path(args.source_dir), increment_csv)
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    if args.append_cn_csv:
        print(
            json.dumps(
                append_increment_to_cn_csv(increment_csv, Path(args.cn_csv)),
                ensure_ascii=False,
                indent=2,
            )
        )
    if args.append_warehouse:
        print(
            json.dumps(
                append_priced_csv_to_warehouse(
                    increment_csv, db_path=Path(args.db), chunksize=args.chunksize
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
