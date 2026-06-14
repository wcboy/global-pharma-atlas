"""Drug-centric endpoints (search, list, per-drug metadata, metrics).

Migrated from pharma_workspace/backend/app.py (2468-line legacy).
- All SQL is parameterized.
- All query-string input validated via pydantic v2 models.
- DB access goes through bot003.db.get_db() (read-only).
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from bot003.db import get_db

from .._util import (
    fact_column_expr,
    internal_error_response,
    sanitize_row,
    validation_error_response,
)

bp = Blueprint("drugs", __name__)


# ─── pydantic param models ─────────────────────────────────────────────────


class SearchParams(BaseModel):
    q: str = Field(default="", max_length=200)


class TimelineParams(BaseModel):
    drug_id: str = Field(min_length=1, max_length=80)
    country: str = Field(min_length=1, max_length=10)


class AtcClassParams(BaseModel):
    prefix: str = Field(min_length=3, max_length=20)


class ClassComparisonParams(BaseModel):
    drug: list[str] = Field(default_factory=list, min_length=1, max_length=15)
    year: int = Field(default=2024, ge=1990, le=2100)


# ─── timeline helpers ─────────────────────────────────────────────────────────


def _format_spec_value(value: object) -> str:
    if value is None:
        return ""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return str(value)
    if numeric.is_integer():
        return str(int(numeric))
    return f"{numeric:g}"


def _absolute_timeline_series_label(row: dict) -> str:
    spec_value = _format_spec_value(row.get("Normalized_Spec_Value"))
    spec_unit = str(row.get("Normalized_Spec_Unit") or "").strip()
    dosage = str(row.get("Dosage_Form_Std") or "").strip()
    route = str(row.get("Route_Group") or "").strip()
    quote_category = str(row.get("Quote_Category") or "").strip()
    quote_unit = str(row.get("Quote_Unit") or "").strip()
    spec = " ".join(part for part in [spec_value, spec_unit] if part).strip()
    parts = [part for part in [spec or "Unspecified spec", dosage, route] if part]
    if quote_category and quote_category != "ACTIVE_CONTENT":
        parts.append(quote_category)
    if quote_unit and quote_unit.lower() != "pack":
        parts.append(quote_unit)
    return " / ".join(parts)


def _absolute_timeline_series_key(row: dict) -> str:
    parts = [
        _format_spec_value(row.get("Normalized_Spec_Value")),
        str(row.get("Normalized_Spec_Unit") or ""),
        str(row.get("Dosage_Form_Std") or ""),
        str(row.get("Route_Group") or ""),
        str(row.get("Comparable_Unit") or ""),
        str(row.get("Quote_Unit") or ""),
        str(row.get("Normalization_Strategy") or ""),
        str(row.get("Quote_Category") or ""),
    ]
    return "|".join(part.strip() or "NA" for part in parts)


def _fetch_absolute_timeline_rows(con, drug_id: str, country: str) -> list[dict]:
    comparable_expr = fact_column_expr(con, "Comparable_Unit", "''")
    quote_expr = fact_column_expr(con, "Quote_Unit", "'pack'")
    strategy_expr = fact_column_expr(con, "Normalization_Strategy", "'price_per_ddd'")
    quote_category_expr = fact_column_expr(con, "Quote_Category", "''")
    sql = f"""
    SELECT
        f.Year,
        f.Month,
        median(f.Price_Per_DDD) as median_price,
        COUNT(*) as record_count,
        MIN(f.Currency) as Currency,
        f.Normalized_Spec_Value,
        COALESCE(f.Normalized_Spec_Unit, '') as Normalized_Spec_Unit,
        COALESCE(f.Dosage_Form_Std, '') as Dosage_Form_Std,
        COALESCE(f.Route_Group, '') as Route_Group,
        {comparable_expr} as Comparable_Unit,
        {quote_expr} as Quote_Unit,
        {strategy_expr} as Normalization_Strategy,
        {quote_category_expr} as Quote_Category
    FROM Fact_Pricing f
    WHERE f.Drug_ID = ?
      AND f.Country = ?
      AND f.Year IS NOT NULL
      AND f.Price_Per_DDD IS NOT NULL
      AND f.Price_Per_DDD > 0
    GROUP BY
        f.Year,
        f.Month,
        f.Normalized_Spec_Value,
        COALESCE(f.Normalized_Spec_Unit, ''),
        COALESCE(f.Dosage_Form_Std, ''),
        COALESCE(f.Route_Group, ''),
        {comparable_expr},
        {quote_expr},
        {strategy_expr},
        {quote_category_expr}
    ORDER BY f.Year ASC, f.Month ASC, f.Normalized_Spec_Value ASC
    """
    df = con.execute(sql, [drug_id, country]).df()
    rows = []
    for raw in df.to_dict(orient="records"):
        row = sanitize_row(raw)
        row["series_key"] = _absolute_timeline_series_key(row)
        row["series_label"] = _absolute_timeline_series_label(row)
        rows.append(row)
    return rows


# ─── routes ─────────────────────────────────────────────────────────────────

DETAIL_SEARCH_COLS = {
    "Detail_JP": ["JP_ProductName"],
    "Detail_AU": ["AU_Brand_Name"],
    "Detail_FR": ["FR_Drug_Name"],
    "Detail_KR": ["KR_Ingredient_Name"],
    "Detail_TW": ["TW_Drug_Name_EN"],
    "Detail_US": ["US_labeler_name"],
}


@bp.route("/api/search", methods=["GET"])
def search_drugs():
    """Two-phase fuzzy drug search.

    Phase 1: primary search on Dim_Drug.
    Phase 2: chain-search Detail tables for local trade/product names when phase 1 < 10.
    """
    try:
        params = SearchParams(**request.args.to_dict())
    except ValidationError as e:
        return validation_error_response(e)
    q = params.q.strip()
    if not q or len(q) < 2:
        return jsonify([])
    pat = f"%{q}%"

    try:
        con = get_db()
        try:
            # Phase 1: primary search on Dim_Drug
            primary_sql = (
                "SELECT Drug_ID, generic_name_en, generic_name_cn, "
                "brand_name_global, atc_code FROM Dim_Drug "
                "WHERE Drug_ID LIKE ? OR generic_name_en LIKE ? "
                "OR generic_name_cn LIKE ? OR brand_name_global LIKE ? "
                "ORDER BY Drug_ID LIMIT 30"
            )
            rows = con.execute(primary_sql, [pat, pat, pat, pat]).fetchall()

            results: list[dict] = []
            seen_ids: set = set()
            q_lower = q.lower()
            for r in rows:
                did = r[0]
                seen_ids.add(did)
                match_src = "drug_id"
                if did and q_lower in did.lower():
                    match_src = "drug_id"
                elif r[1] and q_lower in r[1].lower():
                    match_src = "generic_name_en"
                elif r[2] and q_lower in r[2].lower():
                    match_src = "generic_name_cn"
                elif r[3] and q_lower in r[3].lower():
                    match_src = "brand_name_global"
                results.append(
                    {
                        "drug_id": did,
                        "generic_name_en": r[1],
                        "generic_name_cn": r[2],
                        "brand_name_global": r[3],
                        "atc_code": r[4],
                        "match_source": match_src,
                        "match_detail": None,
                    }
                )

            # Phase 2: chain-search detail tables.
            # Table/column names are hardcoded — never derived from user input —
            # so the f-string composition of the UNION is safe.
            if len(results) < 10:
                remaining = 30 - len(results)
                chain_unions = []
                chain_params: list = []
                for table, cols in DETAIL_SEARCH_COLS.items():
                    for col in cols:
                        chain_unions.append(
                            "SELECT DISTINCT f.Drug_ID, "
                            f"'{table}.{col}' as src, d.\"{col}\" as matched_value "
                            f"FROM Fact_Pricing f JOIN {table} d "
                            f'ON f.detail_id = d.detail_id WHERE d."{col}" LIKE ?'
                        )
                        chain_params.append(pat)
                if chain_unions:
                    chain_sql = " UNION ".join(chain_unions) + " LIMIT ?"
                    chain_params.append(remaining + 20)
                    try:
                        chain_rows = con.execute(chain_sql, chain_params).fetchall()
                        chain_meta: dict = {}
                        new_ids: list = []
                        for cr in chain_rows:
                            did = cr[0]
                            if did not in seen_ids and did not in chain_meta:
                                new_ids.append(did)
                                chain_meta[did] = (cr[1], cr[2])
                                if len(new_ids) >= remaining:
                                    break
                        if new_ids:
                            placeholders = ",".join(["?"] * len(new_ids))
                            dim_rows = con.execute(
                                f"SELECT Drug_ID, generic_name_en, generic_name_cn, "
                                f"brand_name_global, atc_code FROM Dim_Drug "
                                f"WHERE Drug_ID IN ({placeholders}) ORDER BY Drug_ID",
                                new_ids,
                            ).fetchall()
                            for dr in dim_rows:
                                did = dr[0]
                                src, matched_val = chain_meta.get(did, ("", None))
                                results.append(
                                    {
                                        "drug_id": did,
                                        "generic_name_en": dr[1],
                                        "generic_name_cn": dr[2],
                                        "brand_name_global": dr[3],
                                        "atc_code": dr[4],
                                        "match_source": src,
                                        "match_detail": (str(matched_val) if matched_val else None),
                                    }
                                )
                    except Exception:
                        # Chain search is best-effort; swallow silently like the legacy impl.
                        pass
            return jsonify(results)
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/drug/<drug_id>", methods=["GET"])
def get_drug_meta(drug_id: str):
    """Drug metadata + per-country record counts."""
    if not drug_id or len(drug_id) > 80:
        return jsonify({"error": "invalid drug_id"}), 422
    try:
        con = get_db()
        try:
            drug_row = con.execute("SELECT * FROM Dim_Drug WHERE Drug_ID = ?", [drug_id]).fetchone()
            if not drug_row:
                return jsonify({"error": f"Drug {drug_id} not found"}), 404
            cols = [desc[0] for desc in con.description]
            drug_dict = dict(zip(cols, drug_row, strict=False))

            counts = con.execute(
                "SELECT Country, COUNT(*) as cnt FROM Fact_Pricing "
                "WHERE Drug_ID = ? GROUP BY Country ORDER BY cnt DESC",
                [drug_id],
            ).fetchall()
            country_counts = {r[0]: r[1] for r in counts}

            year_rows = con.execute(
                "SELECT Country, MIN(Year) AS y_min, MAX(Year) AS y_max FROM Fact_Pricing "
                "WHERE Drug_ID = ? GROUP BY Country ORDER BY Country",
                [drug_id],
            ).fetchall()
            country_year_ranges = {
                str(r[0]): {"min_year": int(r[1]), "max_year": int(r[2])}
                for r in year_rows
                if r[1] is not None and r[2] is not None
            }

            return jsonify(
                {
                    "drug_id": drug_dict.get("Drug_ID"),
                    "generic_name_en": drug_dict.get("generic_name_en"),
                    "generic_name_cn": drug_dict.get("generic_name_cn"),
                    "brand_name_global": drug_dict.get("brand_name_global"),
                    "atc_code": drug_dict.get("atc_code"),
                    "ddd": drug_dict.get("ddd"),
                    "ddd_uom": drug_dict.get("ddd_uom"),
                    "manufacturer": drug_dict.get("manufacturer"),
                    "country_counts": country_counts,
                    "country_year_ranges": country_year_ranges,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/metrics/absolute_timeline", methods=["GET"])
def get_absolute_timeline():
    try:
        params = TimelineParams(**request.args.to_dict())
    except ValidationError as e:
        return validation_error_response(e)

    try:
        con = get_db()
        try:
            results = _fetch_absolute_timeline_rows(con, params.drug_id, params.country)
            return jsonify(
                {
                    "drug_id": params.drug_id,
                    "country": params.country,
                    "price_metric": "Price_Per_DDD",
                    "series_basis": [
                        "Normalized_Spec_Value",
                        "Normalized_Spec_Unit",
                        "Dosage_Form_Std",
                        "Route_Group",
                        "Comparable_Unit",
                        "Quote_Unit",
                        "Normalization_Strategy",
                        "Quote_Category",
                    ],
                    "data": results,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/atc_class", methods=["GET"])
def api_atc_class():
    """Drugs matching an ATC prefix."""
    try:
        params = AtcClassParams(**request.args.to_dict())
    except ValidationError as e:
        return validation_error_response(e)
    try:
        con = get_db()
        try:
            df = con.execute(
                "SELECT Drug_ID, generic_name_en, generic_name_cn, atc_code, "
                "brand_name_global FROM Dim_Drug WHERE atc_code LIKE ? || '%' "
                "ORDER BY generic_name_en LIMIT 50",
                [params.prefix],
            ).df()
            drugs = [sanitize_row(r) for r in df.to_dict(orient="records")]
            return jsonify({"prefix": params.prefix, "count": len(drugs), "drugs": drugs})
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/class_comparison", methods=["GET"])
def api_class_comparison():
    """Multi-drug × multi-country median price matrix."""
    # Flask .getlist() needed; reconstruct dict
    try:
        params = ClassComparisonParams(
            drug=request.args.getlist("drug"),
            year=int(request.args.get("year", 2024)),
        )
    except (ValidationError, ValueError) as e:
        if isinstance(e, ValidationError):
            return validation_error_response(e)
        return jsonify({"error": "invalid year"}), 422

    placeholders = ",".join(["?"] * len(params.drug))
    try:
        con = get_db()
        try:
            df = con.execute(
                f"""
                SELECT f.Drug_ID, d.generic_name_en, f.Country, f.Currency,
                       MEDIAN(f.Unit_Price_Raw) AS median_price,
                       COUNT(*) AS record_count,
                       MIN(f.Unit_Price_Raw) AS min_price,
                       MAX(f.Unit_Price_Raw) AS max_price
                FROM Fact_Pricing f
                JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID
                WHERE f.Drug_ID IN ({placeholders})
                  AND f.Year = ?
                  AND f.Unit_Price_Raw IS NOT NULL AND f.Unit_Price_Raw > 0
                  AND (f.Is_Combination IS NULL OR CAST(f.Is_Combination AS VARCHAR)
                       IN ('0','N','n','false'))
                GROUP BY f.Drug_ID, d.generic_name_en, f.Country, f.Currency
                ORDER BY f.Drug_ID, f.Country
                """,
                params.drug + [params.year],
            ).df()
            df_years = con.execute(
                f"""
                SELECT DISTINCT f.Year FROM Fact_Pricing f
                WHERE f.Drug_ID IN ({placeholders})
                  AND f.Unit_Price_Raw IS NOT NULL AND f.Unit_Price_Raw > 0
                ORDER BY f.Year DESC
                """,
                params.drug,
            ).df()
            rows = [sanitize_row(r) for r in df.to_dict(orient="records")]
            years = sorted([int(y) for y in df_years["Year"].tolist()], reverse=True)
            currency_map: dict = {}
            for r in rows:
                if r.get("Country") and r.get("Currency"):
                    currency_map[r["Country"]] = r["Currency"]
            return jsonify(
                {
                    "year": params.year,
                    "rows": rows,
                    "available_years": years,
                    "currency_map": currency_map,
                    "drug_count": len(params.drug),
                    "country_count": len({r.get("Country", "") for r in rows}),
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()
