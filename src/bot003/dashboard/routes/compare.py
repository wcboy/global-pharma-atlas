"""Cross-country comparison + per-country summary + pivot + explorer endpoints.

This is the catch-all blueprint for analytical endpoints that don't neatly fit
drugs / pricing / map. Migrated from pharma_workspace/backend/app.py.
"""

from __future__ import annotations

import math

from flask import Blueprint, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from bot003.db import get_db
from bot003.db.schema import COUNTRY_BRAND_COL, COUNTRY_LABELS

from .._util import (
    df_to_records,
    internal_error_response,
    sanitize_nan,
    sanitize_row,
    validation_error_response,
)

bp = Blueprint("compare", __name__)


def _summary_or_error(build_payload):
    """Run a country-summary handler under the standard scaffolding.

    The wrapped ``build_payload(con, params)`` callable receives a live
    read-only DuckDB connection and the validated :class:`SummaryParams`;
    it returns a JSON-serializable dict that this helper merges into the
    response envelope ``{"drug_id": params.drug_id, "year": params.year,
    **payload}``.

    Centralizes the four-step scaffolding (``SummaryParams`` validation →
    422, ``get_db`` + try/finally close, generic exception → 500, and the
    drug_id/year envelope) that previously appeared verbatim in each of
    the 11 country-summary endpoints; this is the consolidation point for
    B3 of the BOT003 slimming plan.
    """
    try:
        params = SummaryParams(**request.args.to_dict())
    except ValidationError as e:
        return validation_error_response(e)
    try:
        con = get_db()
        try:
            payload = build_payload(con, params)
        finally:
            con.close()
        return jsonify({"drug_id": params.drug_id, "year": params.year, **payload})
    except Exception:
        return internal_error_response()


VALID_COUNTRIES = set(COUNTRY_BRAND_COL.keys())

# ─── pydantic models ─────────────────────────────────────────────────────


class CountryDetailParams(BaseModel):
    drug_id: str = Field(min_length=1, max_length=80)
    year: int = Field(default=2024, ge=1990, le=2100)
    limit: int = Field(default=200, ge=1, le=1000)


class SummaryParams(BaseModel):
    drug_id: str = Field(min_length=1, max_length=80)
    year: int = Field(default=2024, ge=1990, le=2100)


class PivotParams(BaseModel):
    row_dim: str = Field(default="Country", min_length=1, max_length=40)
    col_dim: str = Field(default="Drug_Type", min_length=1, max_length=40)
    metric: str = Field(default="count", min_length=1, max_length=20)
    countries: str | None = Field(default=None, max_length=200)
    year: int | None = Field(default=None, ge=1990, le=2100)


class ExplorerSchemaParams(BaseModel):
    country: str = Field(min_length=1, max_length=10)


class ExplorerBrowseParams(BaseModel):
    country: str = Field(min_length=1, max_length=10)
    page: int = Field(default=0, ge=0, le=100_000)
    page_size: int = Field(default=50, ge=1, le=200)
    sort_col: str = Field(default="Unit_Price_Raw", max_length=80)
    sort_dir: str = Field(default="desc")
    search: str | None = Field(default=None, max_length=200)
    drug_type: str | None = Field(default=None, max_length=40)
    dosage_form: str | None = Field(default=None, max_length=80)
    year: int | None = Field(default=None, ge=1990, le=2100)


class ExplorerAggregateParams(BaseModel):
    country: str = Field(min_length=1, max_length=10)
    group_by: str = Field(default="Drug_Type", min_length=1, max_length=40)
    metric: str = Field(default="count", min_length=1, max_length=20)
    year: int | None = Field(default=None, ge=1990, le=2100)


class ExplorerTimeseries3DParams(BaseModel):
    """Same browse filters minus paging/sort — collapses to (Drug_ID, Year) grid."""

    country: str = Field(min_length=1, max_length=10)
    search: str | None = Field(default=None, max_length=200)
    drug_type: str | None = Field(default=None, max_length=40)
    year: int | None = Field(default=None, ge=1990, le=2100)
    # When the browse hit set is huge, top-N truncation keeps the surface readable;
    # 0 means "return everything" (frontend may further cap render breadth).
    limit: int = Field(default=0, ge=0, le=2000)


PIVOT_DIMENSIONS = {
    "Country": {"label": "Country", "table": "Fact_Pricing", "col": "Country"},
    "Drug_Type": {"label": "Drug Type", "table": "Fact_Pricing", "col": "Drug_Type"},
    "dosage_form_std": {"label": "Dosage Form", "table": "Dim_Drug", "col": "dosage_form_std"},
    "Year": {"label": "Year", "table": "Fact_Pricing", "col": "Year"},
    "Normalized_Spec_Unit": {
        "label": "Spec Unit",
        "table": "Fact_Pricing",
        "col": "Normalized_Spec_Unit",
    },
}

PIVOT_METRICS = {
    "count": {"label": "Record Count", "sql": "COUNT(*)"},
    "avg_price": {"label": "Avg Unit Price", "sql": "AVG(Unit_Price_Raw)"},
    "avg_ddd": {"label": "Avg Price/DDD", "sql": "AVG(Price_Per_DDD)"},
}

# ─── generic country detail ────────────────────────────────────────────────


@bp.route("/api/country/<country>/detail", methods=["GET"])
def get_country_detail(country: str):
    """Country-specific detail rows for a drug, JOINed with Fact_Pricing."""
    country = country.upper()
    if country not in VALID_COUNTRIES:
        return jsonify({"error": f"Unknown country: {country}"}), 400
    try:
        params = CountryDetailParams(**request.args.to_dict())
    except ValidationError as e:
        return validation_error_response(e)

    table = f"Detail_{country}"  # whitelisted via VALID_COUNTRIES
    try:
        con = get_db()
        try:
            # Get detail column names (except detail_id) — parameterised on table name
            col_rows = con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = ? AND column_name != 'detail_id' "
                "ORDER BY ordinal_position",
                [table],
            ).fetchall()
            detail_cols = ", ".join([f'd."{c[0]}"' for c in col_rows])

            query = (
                f"SELECT f.Drug_ID, f.Year, f.Month, f.Unit_Price_Raw, f.Price_Per_DDD, "
                f"f.Drug_Type, f.Dosage_Form_Std, f.Normalized_Spec_Value, "
                f"f.Normalized_Spec_Unit{',' if detail_cols else ''} {detail_cols} "
                f"FROM Fact_Pricing f JOIN {table} d ON f.detail_id = d.detail_id "
                f"WHERE f.Drug_ID = ? AND f.Country = ? AND f.Year = ? "
                f"ORDER BY f.Unit_Price_Raw DESC LIMIT ?"
            )
            df = con.execute(query, [params.drug_id, country, params.year, params.limit]).df()
            results = [sanitize_row(r) for r in df.to_dict(orient="records")]
            return jsonify(
                {
                    "drug_id": params.drug_id,
                    "country": country,
                    "year": params.year,
                    "count": len(results),
                    "data": results,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


# ─── per-country summaries ─────────────────────────────────────────────────


_UK_TARIFF_SQL = """
WITH parsed AS (
    SELECT d.detail_id,
        CASE
            WHEN f.UK_Tariff_Category LIKE '%Category A%' THEN 'A'
            WHEN f.UK_Tariff_Category LIKE '%Category C%' THEN 'C'
            WHEN f.UK_Tariff_Category LIKE '%Category M%' THEN 'M'
            ELSE f.UK_Tariff_Category END as cat_letter,
        TRY_CAST(d.UK_price_gbp AS DOUBLE) as original_price_gbp,
        TRY_CAST(d.UK_pack_size_raw AS DOUBLE) as pack_size,
        d.UK_concession
    FROM Detail_UK d JOIN Fact_Pricing f ON f.detail_id = d.detail_id
    WHERE f.Drug_ID = ? AND f.Country = 'UK' AND f.Year = ?
),
unit_prices AS (
    SELECT cat_letter, original_price_gbp / pack_size as unit_price_gbp, UK_concession
    FROM parsed
    WHERE original_price_gbp IS NOT NULL AND pack_size IS NOT NULL AND pack_size > 0
)
SELECT cat_letter as category, COUNT(*) as record_count,
    MEDIAN(unit_price_gbp) as median_price_gbp,
    MIN(unit_price_gbp) as min_price_gbp,
    MAX(unit_price_gbp) as max_price_gbp,
    SUM(CASE WHEN UK_concession IS NOT NULL AND UK_concession != '' THEN 1 ELSE 0 END) as concession_count,
    MEDIAN(unit_price_gbp * CASE
        WHEN cat_letter = 'A' THEN 0.926
        WHEN cat_letter = 'C' THEN 0.730
        WHEN cat_letter = 'M' THEN 0.950
        ELSE 1.0 END) as median_paf_adjusted
FROM unit_prices GROUP BY cat_letter ORDER BY cat_letter
"""


def _build_uk_tariff_payload(con, params):
    df = con.execute(_UK_TARIFF_SQL, [params.drug_id, params.year]).df()
    return {"categories": df_to_records(df)}


@bp.route("/api/country/UK/tariff_summary", methods=["GET"])
def get_uk_tariff_summary():
    return _summary_or_error(_build_uk_tariff_payload)


_CN_STATS_SQL = """
SELECT COUNT(*) as total_records,
    SUM(CASE WHEN d.CN_transaction_status_202506 LIKE '%活跃区%'
         AND d.CN_transaction_status_202506 NOT LIKE '%不活跃区%' THEN 1 ELSE 0 END) as active_records,
    SUM(CASE WHEN d.CN_transaction_status_202506 LIKE '%不活跃区%' THEN 1 ELSE 0 END) as inactive_records,
    MEDIAN(TRY_CAST(d.CN_province_count AS INTEGER)) as median_province_count,
    MAX(TRY_CAST(d.CN_province_count AS INTEGER)) as max_province_count,
    MEDIAN(f.Unit_Price_Raw) as median_price_cny,
    AVG(f.Unit_Price_Raw) as national_avg_price,
    MIN(f.Unit_Price_Raw) as min_price_cny,
    MAX(f.Unit_Price_Raw) as max_price_cny,
    SUM(CASE WHEN TRY_CAST(d.CN_first_rise_flag AS INTEGER) = 1 THEN 1 ELSE 0 END) as first_rise_count,
    SUM(CASE WHEN d.CN_color_warning = '红标' THEN 1 ELSE 0 END) as red_label_count,
    SUM(CASE WHEN d.CN_color_warning = '黄标' THEN 1 ELSE 0 END) as yellow_label_count
FROM Fact_Pricing f JOIN Detail_CN d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'CN' AND f.Year = ?
"""

_CN_FORMATION_SQL = """
SELECT d.CN_price_formation as formation_type, COUNT(*) as count,
    MEDIAN(f.Unit_Price_Raw) as median_price,
    MIN(f.Unit_Price_Raw) as min_price,
    MAX(f.Unit_Price_Raw) as max_price
FROM Fact_Pricing f JOIN Detail_CN d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'CN' AND f.Year = ? AND d.CN_price_formation IS NOT NULL
GROUP BY d.CN_price_formation ORDER BY median_price DESC
"""

_CN_YOY_SQL = """
SELECT MEDIAN(f.Unit_Price_Raw) as prev_median_price
FROM Fact_Pricing f JOIN Detail_CN d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'CN' AND f.Year = ?
"""


def _build_cn_payload(con, params):
    df_stats = con.execute(_CN_STATS_SQL, [params.drug_id, params.year]).df()
    df_form = con.execute(_CN_FORMATION_SQL, [params.drug_id, params.year]).df()
    df_yoy = con.execute(_CN_YOY_SQL, [params.drug_id, params.year - 1]).df()

    stats_list = df_to_records(df_stats)
    stats = stats_list[0] if stats_list else {}
    min_p = stats.get("min_price_cny")
    max_p = stats.get("max_price_cny")
    stats["price_dispersion_ratio"] = (
        round(max_p / min_p, 1) if min_p and max_p and min_p > 0 else None
    )
    prev_median = sanitize_nan(df_yoy.iloc[0]["prev_median_price"]) if len(df_yoy) > 0 else None
    curr_median = stats.get("median_price_cny")
    stats["prev_year_median"] = round(prev_median, 6) if prev_median else None
    stats["yoy_change_pct"] = (
        round(((curr_median - prev_median) / prev_median) * 100, 1)
        if prev_median and curr_median and prev_median > 0
        else None
    )
    return {"stats": stats, "formations": df_to_records(df_form)}


@bp.route("/api/country/CN/summary", methods=["GET"])
def get_cn_summary():
    return _summary_or_error(_build_cn_payload)


_DE_LEVELS_SQL = """
SELECT COALESCE(d.DE_level, '?') as level, COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.DE_pharmacy_sales_price AS DOUBLE)) as median_pharmacy_price,
    MEDIAN(TRY_CAST(d.DE_fixed_amount AS DOUBLE)) as median_fixed_amount,
    MEDIAN(TRY_CAST(d.DE_diff_amount AS DOUBLE)) as median_diff_amount,
    MIN(TRY_CAST(d.DE_pharmacy_sales_price AS DOUBLE)) as min_pharmacy_price,
    MAX(TRY_CAST(d.DE_pharmacy_sales_price AS DOUBLE)) as max_pharmacy_price
FROM Fact_Pricing f JOIN Detail_DE d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'DE' AND f.Year = ?
GROUP BY d.DE_level ORDER BY level
"""

_DE_WATERFALL_SQL = """
SELECT COUNT(*) as total_records,
    MEDIAN(TRY_CAST(d.DE_pharmacy_sales_price AS DOUBLE)) as median_pharmacy,
    MEDIAN(TRY_CAST(d.DE_fixed_amount AS DOUBLE)) as median_fixed,
    MEDIAN(TRY_CAST(d.DE_diff_amount AS DOUBLE)) as median_diff,
    MIN(TRY_CAST(d.DE_diff_amount AS DOUBLE)) as min_diff,
    MAX(TRY_CAST(d.DE_diff_amount AS DOUBLE)) as max_diff,
    SUM(CASE WHEN TRY_CAST(d.DE_diff_amount AS DOUBLE) > 0 THEN 1 ELSE 0 END) as above_fixed_count,
    COUNT(*) as total_count
FROM Fact_Pricing f JOIN Detail_DE d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'DE' AND f.Year = ?
"""


def _build_de_payload(con, params):
    df_levels = con.execute(_DE_LEVELS_SQL, [params.drug_id, params.year]).df()
    df_wf = con.execute(_DE_WATERFALL_SQL, [params.drug_id, params.year]).df()
    wf_list = df_to_records(df_wf)
    wf = wf_list[0] if wf_list else {}
    pharm = wf.get("median_pharmacy")
    fixed = wf.get("median_fixed")
    wf["computed_copay"] = (
        round(max(0, pharm - fixed), 2) if pharm is not None and fixed is not None else None
    )
    wf["patient_burden_pct"] = (
        round(max(0, (pharm - fixed)) / pharm * 100, 1) if pharm and fixed and pharm > 0 else None
    )
    above = wf.get("above_fixed_count", 0) or 0
    total = wf.get("total_count", 0) or 0
    wf["above_fixed_pct"] = round((above / total) * 100, 1) if total > 0 else None
    return {"waterfall": wf, "levels": df_to_records(df_levels)}


@bp.route("/api/country/DE/summary", methods=["GET"])
def get_de_summary():
    return _summary_or_error(_build_de_payload)


_IT_SQL = """
SELECT CASE
    WHEN TRY_CAST(d.IT_Ex_Factory_Price AS DOUBLE) IS NOT NULL
         AND TRY_CAST(d.IT_Public_Price AS DOUBLE) IS NOT NULL THEN 'Both'
    WHEN TRY_CAST(d.IT_Ex_Factory_Price AS DOUBLE) IS NOT NULL THEN 'Ex-Factory'
    WHEN TRY_CAST(d.IT_Public_Price AS DOUBLE) IS NOT NULL THEN 'Public'
    ELSE 'No Price' END as price_type,
    COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.IT_Public_Price AS DOUBLE)) as median_public,
    MIN(TRY_CAST(d.IT_Public_Price AS DOUBLE)) as min_public,
    MAX(TRY_CAST(d.IT_Public_Price AS DOUBLE)) as max_public,
    MEDIAN(TRY_CAST(d.IT_Ex_Factory_Price AS DOUBLE)) as median_ex_factory,
    MEDIAN(TRY_CAST(d.IT_Max_Transfer_Price AS DOUBLE)) as median_max_transfer,
    SUM(CASE WHEN d.IT_In_Transparency_List = 'Y' THEN 1 ELSE 0 END) as transparency_count,
    SUM(CASE WHEN TRY_CAST(d.IT_Public_Price AS DOUBLE) IS NOT NULL THEN 1 ELSE 0 END) as public_non_null,
    SUM(CASE WHEN TRY_CAST(d.IT_Ex_Factory_Price AS DOUBLE) IS NOT NULL THEN 1 ELSE 0 END) as exf_non_null
FROM Fact_Pricing f JOIN Detail_IT d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'IT' AND f.Year = ?
GROUP BY price_type ORDER BY record_count DESC
"""


def _build_it_payload(con, params):
    df = con.execute(_IT_SQL, [params.drug_id, params.year]).df()
    types = df_to_records(df)
    total_records = sum(t.get("record_count", 0) for t in types)
    transparency_total = sum(t.get("transparency_count", 0) for t in types)
    pub_type = next((t for t in types if t.get("price_type") == "Public"), None)
    exf_type = next((t for t in types if t.get("price_type") in ("Ex-Factory", "Both")), None)
    stats = {
        "total_records": total_records,
        "innovative_total": 0,
        "transparency_total": transparency_total,
        "public_median": pub_type.get("median_public")
        if pub_type
        else (exf_type.get("median_public") if exf_type else None),
        "exfactory_median": exf_type.get("median_ex_factory") if exf_type else None,
        "public_count": sum(t.get("public_non_null", 0) for t in types),
        "exfactory_count": sum(t.get("exf_non_null", 0) for t in types),
    }
    both_type = next((t for t in types if t.get("price_type") == "Both"), None)
    if both_type and both_type.get("median_public") and both_type.get("median_ex_factory"):
        exf_pub = both_type["median_public"]
        exf_exf = both_type["median_ex_factory"]
        if exf_exf > 0:
            stats["exf_type_markup_pct"] = round(((exf_pub - exf_exf) / exf_exf) * 100, 1)
    return {"stats": stats, "price_types": types}


@bp.route("/api/country/IT/summary", methods=["GET"])
def get_it_summary():
    return _summary_or_error(_build_it_payload)


_FR_SQL = """
SELECT COALESCE(d.FR_Reimbursement_Rate, 'Unknown') as reimb_rate, COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.FR_Reimbursement_Base AS DOUBLE)) as median_reimb_base,
    MEDIAN(TRY_CAST(d.FR_Reimbursed_Amount AS DOUBLE)) as median_reimb_amount,
    SUM(TRY_CAST(d.FR_Reimbursed_Box_Count AS BIGINT)) as total_boxes,
    MIN(TRY_CAST(d.FR_Reimbursement_Base AS DOUBLE)) as min_base,
    MAX(TRY_CAST(d.FR_Reimbursement_Base AS DOUBLE)) as max_base
FROM Fact_Pricing f JOIN Detail_FR d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'FR' AND f.Year = ?
GROUP BY d.FR_Reimbursement_Rate ORDER BY reimb_rate DESC
"""


def _build_fr_payload(con, params):
    df = con.execute(_FR_SQL, [params.drug_id, params.year]).df()
    rates = df_to_records(df)
    for r in rates:
        base = r.get("median_reimb_base")
        amt = r.get("median_reimb_amount")
        r["effective_reimb_pct"] = (
            round((amt / base) * 100, 1) if base and amt and base > 0 else None
        )
    total_records = sum(r.get("record_count", 0) for r in rates)
    total_boxes = sum(r.get("total_boxes", 0) or 0 for r in rates)
    return {
        "total_records": total_records,
        "total_boxes": total_boxes,
        "rates": rates,
    }


@bp.route("/api/country/FR/summary", methods=["GET"])
def get_fr_summary():
    return _summary_or_error(_build_fr_payload)


_AU_CHAIN_SQL = """
SELECT COUNT(*) as total_records,
    SUM(CASE WHEN TRY_CAST(d.AU_Price_ExManuf_CEMP AS DOUBLE) IS NOT NULL
              AND TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE) IS NOT NULL
              AND TRY_CAST(d.AU_Price_Pharmacist AS DOUBLE) IS NOT NULL
              AND TRY_CAST(d.AU_Price_DPMQ AS DOUBLE) IS NOT NULL
         THEN 1 ELSE 0 END) as complete_rows,
    MEDIAN(CASE WHEN TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE) IS NOT NULL
                 AND TRY_CAST(d.AU_Price_Pharmacist AS DOUBLE) IS NOT NULL
           THEN TRY_CAST(d.AU_Price_ExManuf_CEMP AS DOUBLE) END) as median_ex_manuf,
    MEDIAN(CASE WHEN TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE) IS NOT NULL
                 AND TRY_CAST(d.AU_Price_Pharmacist AS DOUBLE) IS NOT NULL
           THEN TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE) END) as median_to_pharmacist,
    MEDIAN(CASE WHEN TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE) IS NOT NULL
                 AND TRY_CAST(d.AU_Price_Pharmacist AS DOUBLE) IS NOT NULL
           THEN TRY_CAST(d.AU_Price_Pharmacist AS DOUBLE) END) as median_pharmacist,
    MEDIAN(CASE WHEN TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE) IS NOT NULL
                 AND TRY_CAST(d.AU_Price_Pharmacist AS DOUBLE) IS NOT NULL
           THEN TRY_CAST(d.AU_Price_DPMQ AS DOUBLE) END) as median_dpmq,
    MEDIAN(TRY_CAST(d.AU_Max_Quantity AS INTEGER)) as median_max_qty,
    MEDIAN(TRY_CAST(d.AU_Repeats AS INTEGER)) as median_repeats
FROM Fact_Pricing f JOIN Detail_AU d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'AU' AND f.Year = ?
"""

_AU_PROGS_SQL = """
SELECT COALESCE(d.AU_Program_Code, '?') as program,
    COALESCE(d.AU_Restriction_Level, 'Other') as restriction,
    COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.AU_Price_To_Pharmacist AS DOUBLE)) as median_price,
    MEDIAN(TRY_CAST(d.AU_Price_DPMQ AS DOUBLE)) as median_dpmq
FROM Fact_Pricing f JOIN Detail_AU d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'AU' AND f.Year = ?
GROUP BY d.AU_Program_Code, d.AU_Restriction_Level
ORDER BY median_dpmq DESC LIMIT 10
"""


def _build_au_payload(con, params):
    df_chain = con.execute(_AU_CHAIN_SQL, [params.drug_id, params.year]).df()
    df_progs = con.execute(_AU_PROGS_SQL, [params.drug_id, params.year]).df()
    chain_list = df_to_records(df_chain)
    chain = chain_list[0] if chain_list else {}
    exm = chain.get("median_ex_manuf")
    dpmq = chain.get("median_dpmq")
    chain["supply_chain_markup_pct"] = (
        round(((dpmq - exm) / exm) * 100, 1) if exm and dpmq and exm > 0 else None
    )
    return {"supply_chain": chain, "programs": df_to_records(df_progs)}


@bp.route("/api/country/AU/summary", methods=["GET"])
def get_au_summary():
    return _summary_or_error(_build_au_payload)


_JP_CLASSES_SQL = """
SELECT COALESCE(d.JP_OriginalGenericClass, '後発品 (Generic)') as og_class,
    COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.JP_Price AS DOUBLE)) as median_price,
    MIN(TRY_CAST(d.JP_Price AS DOUBLE)) as min_price,
    MAX(TRY_CAST(d.JP_Price AS DOUBLE)) as max_price,
    SUM(CASE WHEN d.JP_HasGenericFlag = '後発品あり' OR d.JP_HasGenericFlag = '1' THEN 1 ELSE 0 END) as has_generic_count,
    SUM(CASE WHEN d.JP_TransitionalLimitDate IS NOT NULL AND d.JP_TransitionalLimitDate != '' THEN 1 ELSE 0 END) as transitional_count
FROM Fact_Pricing f JOIN Detail_JP d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'JP' AND f.Year = ?
GROUP BY d.JP_OriginalGenericClass ORDER BY median_price DESC
"""

_JP_AGG_SQL = """
SELECT COUNT(*) as total_records,
    COUNT(DISTINCT d.JP_Manufacturer) as manufacturer_count,
    MEDIAN(TRY_CAST(d.JP_Price AS DOUBLE)) as median_nhi_price,
    SUM(CASE WHEN d.JP_HasGenericFlag = '後発品あり' OR d.JP_HasGenericFlag = '1' THEN 1 ELSE 0 END) as total_has_generic,
    SUM(CASE WHEN d.JP_TransitionalLimitDate IS NOT NULL AND d.JP_TransitionalLimitDate != '' THEN 1 ELSE 0 END) as total_transitional
FROM Fact_Pricing f JOIN Detail_JP d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'JP' AND f.Year = ?
"""


def _build_jp_payload(con, params):
    df_cls = con.execute(_JP_CLASSES_SQL, [params.drug_id, params.year]).df()
    df_agg = con.execute(_JP_AGG_SQL, [params.drug_id, params.year]).df()
    classes = df_to_records(df_cls)
    agg_list = df_to_records(df_agg)
    agg = agg_list[0] if agg_list else {}
    og_price = next(
        (c["median_price"] for c in classes if c.get("og_class") in ("先発品", "準先発品")),
        None,
    )
    ge_price = next(
        (c["median_price"] for c in classes if c.get("og_class") == "後発品 (Generic)"),
        None,
    )
    agg["og_generic_gap_pct"] = (
        round(((og_price - ge_price) / ge_price) * 100, 1)
        if og_price and ge_price and ge_price > 0
        else None
    )
    agg["has_generic_pct"] = (
        round((agg.get("total_has_generic", 0) / agg.get("total_records", 1)) * 100, 1)
        if agg.get("total_records", 0) > 0
        else None
    )
    return {"stats": agg, "classes": classes}


@bp.route("/api/country/JP/summary", methods=["GET"])
def get_jp_summary():
    return _summary_or_error(_build_jp_payload)


_KR_SPECS_SQL = """
SELECT COALESCE(d.KR_Ingredient_Spec, '—') as spec,
    COALESCE(d.KR_Ingredient_Name, '—') as ingredient_name,
    COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.KR_Weighted_Average_Price AS DOUBLE)) as median_wa_price,
    MIN(TRY_CAST(d.KR_Weighted_Average_Price AS DOUBLE)) as min_wa_price,
    MAX(TRY_CAST(d.KR_Weighted_Average_Price AS DOUBLE)) as max_wa_price
FROM Fact_Pricing f JOIN Detail_KR d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'KR' AND f.Year = ?
GROUP BY d.KR_Ingredient_Spec, d.KR_Ingredient_Name
ORDER BY median_wa_price DESC LIMIT 10
"""

_KR_AGG_SQL = """
SELECT COUNT(*) as total_records,
    COUNT(DISTINCT d.KR_Ingredient_Spec) as spec_count,
    MEDIAN(TRY_CAST(d.KR_Weighted_Average_Price AS DOUBLE)) as median_wa_price,
    MIN(TRY_CAST(d.KR_Weighted_Average_Price AS DOUBLE)) as min_wa_price,
    MAX(TRY_CAST(d.KR_Weighted_Average_Price AS DOUBLE)) as max_wa_price
FROM Fact_Pricing f JOIN Detail_KR d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'KR' AND f.Year = ?
"""


def _build_kr_payload(con, params):
    df_specs = con.execute(_KR_SPECS_SQL, [params.drug_id, params.year]).df()
    df_agg = con.execute(_KR_AGG_SQL, [params.drug_id, params.year]).df()
    agg_list = df_to_records(df_agg)
    agg = agg_list[0] if agg_list else {}
    mn = agg.get("min_wa_price")
    mx = agg.get("max_wa_price")
    agg["price_concentration"] = round(mx / mn, 1) if mn and mx and mn > 0 else None
    return {"stats": agg, "specs": df_to_records(df_specs)}


@bp.route("/api/country/KR/summary", methods=["GET"])
def get_kr_summary():
    return _summary_or_error(_build_kr_payload)


_TW_CLASS_SQL = """
SELECT COALESCE(d.TW_Drug_Classification, 'Unknown') as classification,
    COALESCE(d.TW_Compound_Type, '?') as compound_type,
    COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE)) as median_reimb_price,
    MIN(TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE)) as min_reimb_price,
    MAX(TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE)) as max_reimb_price
FROM Fact_Pricing f JOIN Detail_TW d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'TW' AND f.Year = ?
  AND TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) > 0
GROUP BY d.TW_Drug_Classification, d.TW_Compound_Type
ORDER BY median_reimb_price DESC LIMIT 10
"""

_TW_DOSAGE_SQL = """
SELECT COALESCE(d.TW_Dosage_Form, 'Unknown') as dosage_form, COUNT(*) as count,
    MEDIAN(TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE)) as median_price
FROM Fact_Pricing f JOIN Detail_TW d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'TW' AND f.Year = ?
  AND TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) > 0
GROUP BY d.TW_Dosage_Form ORDER BY count DESC LIMIT 8
"""

_TW_AGG_SQL = """
SELECT COUNT(*) as total_all_records,
    SUM(CASE WHEN TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) > 0 THEN 1 ELSE 0 END) as total_records,
    SUM(CASE WHEN TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) = 0 THEN 1 ELSE 0 END) as zero_price_count,
    MEDIAN(CASE WHEN TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) > 0
           THEN TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) END) as median_reimb_price,
    MIN(CASE WHEN TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) > 0
        THEN TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE) END) as min_reimb_price,
    MAX(TRY_CAST(d.TW_Reimbursement_Price AS DOUBLE)) as max_reimb_price,
    COUNT(DISTINCT d.TW_Supplier) as supplier_count,
    COUNT(DISTINCT d.TW_Manufacturer) as manufacturer_count
FROM Fact_Pricing f JOIN Detail_TW d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'TW' AND f.Year = ?
"""


def _build_tw_payload(con, params):
    df_cls = con.execute(_TW_CLASS_SQL, [params.drug_id, params.year]).df()
    df_dos = con.execute(_TW_DOSAGE_SQL, [params.drug_id, params.year]).df()
    df_agg = con.execute(_TW_AGG_SQL, [params.drug_id, params.year]).df()
    stats_list = df_to_records(df_agg)
    stats = stats_list[0] if stats_list else {}
    mn = stats.get("min_reimb_price")
    mx = stats.get("max_reimb_price")
    stats["price_spread"] = round(mx / mn, 1) if mn and mx and mn > 0 else None
    return {
        "stats": stats,
        "classifications": df_to_records(df_cls),
        "dosage_forms": df_to_records(df_dos),
    }


@bp.route("/api/country/TW/summary", methods=["GET"])
def get_tw_summary():
    return _summary_or_error(_build_tw_payload)


_US_HCPCS_SQL = """
SELECT COALESCE(d.US_code, 'Unknown') as hcpcs_code, COUNT(*) as record_count,
    MEDIAN(TRY_CAST(d.US_payment_limit AS DOUBLE)) as median_payment_limit,
    MIN(TRY_CAST(d.US_payment_limit AS DOUBLE)) as min_payment_limit,
    MAX(TRY_CAST(d.US_payment_limit AS DOUBLE)) as max_payment_limit,
    COUNT(DISTINCT d.US_ndc) as ndc_count,
    COUNT(DISTINCT d.US_labeler_name) as labeler_count
FROM Fact_Pricing f JOIN Detail_US d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'US' AND f.Year = ?
  AND TRY_CAST(d.US_payment_limit AS DOUBLE) > 0
GROUP BY d.US_code ORDER BY record_count DESC LIMIT 8
"""

_US_AGG_SQL = """
SELECT COUNT(*) as total_records,
    COUNT(DISTINCT d.US_code) as hcpcs_count,
    COUNT(DISTINCT d.US_labeler_name) as labeler_count,
    COUNT(DISTINCT d.US_ndc) as ndc_count,
    MEDIAN(TRY_CAST(d.US_co_insurance_percentage AS DOUBLE)) as median_coinsurance
FROM Fact_Pricing f JOIN Detail_US d ON f.detail_id = d.detail_id
WHERE f.Drug_ID = ? AND f.Country = 'US' AND f.Year = ?
"""


def _build_us_payload(con, params):
    df_hcpcs = con.execute(_US_HCPCS_SQL, [params.drug_id, params.year]).df()
    df_agg = con.execute(_US_AGG_SQL, [params.drug_id, params.year]).df()
    stats_list = df_to_records(df_agg)
    return {
        "stats": stats_list[0] if stats_list else {},
        "hcpcs_codes": df_to_records(df_hcpcs),
    }


@bp.route("/api/country/US/summary", methods=["GET"])
def get_us_summary():
    return _summary_or_error(_build_us_payload)


@bp.route("/api/country/CA_BC/summary", methods=["GET"])
def get_ca_bc_summary():
    """CA_BC was removed in V3; returned as empty for frontend compatibility."""
    try:
        params = SummaryParams(**request.args.to_dict())
    except ValidationError:
        # Fall back to defaults so this endpoint never 422s (it has no data anyway).
        drug_id = (request.args.get("drug_id") or "").strip()
        year = int(request.args.get("year", 2024) or 2024)
        params = type("_P", (), {"drug_id": drug_id, "year": year})()
    return jsonify(
        {
            "drug_id": params.drug_id,
            "year": params.year,
            "stats": {
                "total_records": 0,
                "note": "CA_BC data is not available in the V3 database.",
            },
            "plans": [],
        }
    )


# ─── Pivot Explorer ───────────────────────────────────────────────────────


@bp.route("/api/pivot/dimensions", methods=["GET"])
def api_pivot_dimensions():
    """Available pivot dimensions with their distinct values."""
    try:
        con = get_db()
        try:
            result: dict = {}
            for key, meta in PIVOT_DIMENSIONS.items():
                col = meta["col"]
                table = meta["table"]
                if table == "Dim_Drug":
                    q = (
                        f"SELECT DISTINCT COALESCE(CAST(Dim_Drug.{col} AS VARCHAR), 'Unknown') AS val "
                        f"FROM Fact_Pricing JOIN Dim_Drug ON Fact_Pricing.Drug_ID = Dim_Drug.Drug_ID "
                        f"WHERE Dim_Drug.{col} IS NOT NULL AND CAST(Dim_Drug.{col} AS VARCHAR) != '' "
                        f"ORDER BY val"
                    )
                else:
                    q = (
                        f"SELECT DISTINCT COALESCE(CAST({table}.{col} AS VARCHAR), 'Unknown') AS val "
                        f"FROM {table} "
                        f"WHERE {table}.{col} IS NOT NULL AND CAST({table}.{col} AS VARCHAR) != '' "
                        f"ORDER BY val"
                    )
                rows = con.execute(q).fetchall()
                result[key] = {"label": meta["label"], "values": [r[0] for r in rows]}
            return jsonify(
                {
                    "dimensions": result,
                    "metrics": {k: v["label"] for k, v in PIVOT_METRICS.items()},
                    "country_labels": COUNTRY_LABELS,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/pivot", methods=["GET"])
def api_pivot():
    """2D pivot aggregation over Fact_Pricing."""
    try:
        params = PivotParams(
            row_dim=request.args.get("row_dim", "Country"),
            col_dim=request.args.get("col_dim", "Drug_Type"),
            metric=request.args.get("metric", "count"),
            countries=request.args.get("countries", ""),
            year=(int(request.args.get("year")) if request.args.get("year") else None),
        )
    except (ValidationError, ValueError) as e:
        if isinstance(e, ValidationError):
            return validation_error_response(e)
        return jsonify({"error": "invalid year"}), 422

    # Whitelist row/col/metric — prevents SQL injection via identifiers
    if params.row_dim not in PIVOT_DIMENSIONS:
        return jsonify({"error": f"Invalid row_dim: {params.row_dim}"}), 400
    if params.col_dim not in PIVOT_DIMENSIONS:
        return jsonify({"error": f"Invalid col_dim: {params.col_dim}"}), 400
    if params.metric not in PIVOT_METRICS:
        return jsonify({"error": f"Invalid metric: {params.metric}"}), 400

    row_col = PIVOT_DIMENSIONS[params.row_dim]["col"]
    col_col = PIVOT_DIMENSIONS[params.col_dim]["col"]
    row_table = PIVOT_DIMENSIONS[params.row_dim]["table"]
    col_table = PIVOT_DIMENSIONS[params.col_dim]["table"]
    agg_sql = PIVOT_METRICS[params.metric]["sql"]

    where_parts = [
        f"{row_table}.{row_col} IS NOT NULL",
        f"{col_table}.{col_col} IS NOT NULL",
        f"CAST({row_table}.{row_col} AS VARCHAR) != ''",
        f"CAST({col_table}.{col_col} AS VARCHAR) != ''",
    ]
    query_params: list = []

    if params.countries:
        c_list = [c.strip() for c in params.countries.split(",") if c.strip()]
        if c_list:
            ph = ",".join(["?"] * len(c_list))
            where_parts.append(f"Fact_Pricing.Country IN ({ph})")
            query_params.extend(c_list)
    if params.year:
        where_parts.append("Fact_Pricing.Year = ?")
        query_params.append(params.year)

    where_sql = " AND ".join(where_parts)
    query_table = "Fact_Pricing"
    if row_table == "Dim_Drug" or col_table == "Dim_Drug":
        query_table = "Fact_Pricing JOIN Dim_Drug ON Fact_Pricing.Drug_ID = Dim_Drug.Drug_ID"

    try:
        con = get_db()
        try:
            query = (
                f"SELECT COALESCE(CAST({row_table}.{row_col} AS VARCHAR), 'Unknown') AS row_val, "
                f"COALESCE(CAST({col_table}.{col_col} AS VARCHAR), 'Unknown') AS col_val, "
                f"{agg_sql} AS agg_value "
                f"FROM {query_table} WHERE {where_sql} "
                f"GROUP BY row_val, col_val ORDER BY row_val, col_val"
            )
            df = con.execute(query, query_params).df()
            total = con.execute(
                f"SELECT COUNT(*) FROM {query_table} WHERE {where_sql}", query_params
            ).fetchone()[0]
            row_vals = sorted(df["row_val"].unique().tolist())
            col_vals = sorted(df["col_val"].unique().tolist())
            lookup: dict = {}
            for _, r in df.iterrows():
                lookup[(r["row_val"], r["col_val"])] = sanitize_nan(r["agg_value"])
            matrix = []
            for rv in row_vals:
                row_data = []
                for cv in col_vals:
                    val = lookup.get((rv, cv))
                    if val is not None and isinstance(val, float):
                        val = round(val, 4)
                    row_data.append(val)
                matrix.append(row_data)
            return jsonify(
                {
                    "row_dim": params.row_dim,
                    "col_dim": params.col_dim,
                    "metric": params.metric,
                    "metric_label": PIVOT_METRICS[params.metric]["label"],
                    "rows": row_vals,
                    "columns": col_vals,
                    "matrix": matrix,
                    "total": total,
                    "country_labels": COUNTRY_LABELS,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


# ─── Explorer Module ─────────────────────────────────────────────────────


@bp.route("/api/explorer/schema", methods=["GET"])
def api_explorer_schema():
    """Schema of the joined Fact + Detail data for a country."""
    try:
        params = ExplorerSchemaParams(country=request.args.get("country", "CN"))
    except ValidationError as e:
        return validation_error_response(e)
    country = params.country.strip().upper()
    if country not in COUNTRY_BRAND_COL:
        return jsonify({"error": f"Unknown country: {country}"}), 422
    table = f"Detail_{country}"
    try:
        con = get_db()
        try:
            fact_cols = [
                ("Drug_ID", "VARCHAR"),
                ("Year", "INTEGER"),
                ("Month", "INTEGER"),
                ("Unit_Price_Raw", "DOUBLE"),
                ("Price_Per_DDD", "DOUBLE"),
                ("Drug_Type", "VARCHAR"),
                ("Dosage_Form_Std", "VARCHAR"),
                ("Normalized_Spec_Value", "DOUBLE"),
                ("Normalized_Spec_Unit", "VARCHAR"),
                ("Pack_Size", "DOUBLE"),
            ]
            detail_rows = con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = ? AND column_name != 'detail_id' "
                "ORDER BY ordinal_position",
                [table],
            ).fetchall()
            detail_cols = [(r[0], r[1]) for r in detail_rows]
            total = con.execute(
                "SELECT COUNT(*) FROM Fact_Pricing WHERE Country = ?", [country]
            ).fetchone()[0]
            return jsonify(
                {
                    "country": country,
                    "country_label": COUNTRY_LABELS.get(country, country),
                    "fact_columns": [{"name": c[0], "type": c[1]} for c in fact_cols],
                    "detail_columns": [{"name": c[0], "type": c[1]} for c in detail_cols],
                    "total_rows": total,
                    "available_countries": [
                        {"code": k, "label": COUNTRY_LABELS.get(k, k)}
                        for k in sorted(COUNTRY_BRAND_COL.keys())
                    ],
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/explorer/browse", methods=["GET"])
def api_explorer_browse():
    """Paginated single-country data browsing (Fact + Detail + Dim_Drug)."""
    try:
        params = ExplorerBrowseParams(
            country=request.args.get("country", ""),
            page=int(request.args.get("page", 0)),
            page_size=int(request.args.get("page_size", 50)),
            sort_col=request.args.get("sort_col", "Unit_Price_Raw"),
            sort_dir=request.args.get("sort_dir", "desc"),
            search=request.args.get("search"),
            drug_type=request.args.get("drug_type"),
            dosage_form=request.args.get("dosage_form"),
            year=(int(request.args.get("year")) if request.args.get("year") else None),
        )
    except (ValidationError, ValueError) as e:
        if isinstance(e, ValidationError):
            return validation_error_response(e)
        return jsonify({"error": "invalid paging"}), 422

    country = params.country.strip().upper()
    if country not in COUNTRY_BRAND_COL:
        return jsonify({"error": f"Unknown country: {country}"}), 422
    sort_dir = params.sort_dir if params.sort_dir in ("asc", "desc") else "desc"

    table = f"Detail_{country}"
    try:
        con = get_db()
        try:
            detail_rows = con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = ? AND column_name != 'detail_id' "
                "ORDER BY ordinal_position",
                [table],
            ).fetchall()
            detail_col_names = [r[0] for r in detail_rows]
            detail_select = ", ".join([f'd."{c}"' for c in detail_col_names])

            where_parts = ["f.Country = ?"]
            sql_params: list = [country]
            if params.search:
                brand_col = COUNTRY_BRAND_COL[country][1]
                where_parts.append(f'(f.Drug_ID ILIKE ? OR d."{brand_col}" ILIKE ?)')
                sql_params.extend([f"%{params.search}%", f"%{params.search}%"])
            if params.drug_type:
                where_parts.append("f.Drug_Type = ?")
                sql_params.append(params.drug_type)
            if params.dosage_form:
                where_parts.append("dr.dosage_form_std = ?")
                sql_params.append(params.dosage_form)
            if params.year:
                where_parts.append("f.Year = ?")
                sql_params.append(params.year)
            where_sql = " AND ".join(where_parts)

            valid_cols = {
                "Drug_ID",
                "Year",
                "Month",
                "Unit_Price_Raw",
                "Price_Per_DDD",
                "Drug_Type",
                "dosage_form_std",
                "Normalized_Spec_Value",
                "Pack_Size",
            } | set(detail_col_names)
            sort_col = params.sort_col if params.sort_col in valid_cols else "Unit_Price_Raw"
            fact_col_set = {
                "Drug_ID",
                "Year",
                "Month",
                "Unit_Price_Raw",
                "Price_Per_DDD",
                "Drug_Type",
                "Normalized_Spec_Value",
                "Pack_Size",
            }
            sort_prefix = "f" if sort_col in fact_col_set else "d"
            if sort_col == "dosage_form_std":
                sort_prefix = "dr"

            count_q = (
                f"SELECT COUNT(*) FROM Fact_Pricing f "
                f"JOIN {table} d ON f.detail_id = d.detail_id "
                f"JOIN Dim_Drug dr ON f.Drug_ID = dr.Drug_ID "
                f"WHERE {where_sql}"
            )
            total_filtered = con.execute(count_q, sql_params).fetchone()[0]
            offset = params.page * params.page_size
            data_q = (
                "SELECT f.Drug_ID, f.Year, f.Month, f.Unit_Price_Raw, f.Price_Per_DDD, "
                "f.Drug_Type, dr.dosage_form_std, f.Normalized_Spec_Value, "
                "f.Normalized_Spec_Unit, f.Pack_Size"
                + (f", {detail_select}" if detail_select else "")
                + f" FROM Fact_Pricing f "
                f"JOIN {table} d ON f.detail_id = d.detail_id "
                f"JOIN Dim_Drug dr ON f.Drug_ID = dr.Drug_ID "
                f"WHERE {where_sql} "
                f'ORDER BY {sort_prefix}."{sort_col}" {sort_dir} NULLS LAST '
                f"LIMIT ? OFFSET ?"
            )
            params_q = sql_params + [params.page_size, offset]
            df = con.execute(data_q, params_q).df()
            rows = [sanitize_row(r) for r in df.to_dict(orient="records")]
            return jsonify(
                {
                    "country": country,
                    "page": params.page,
                    "page_size": params.page_size,
                    "total_filtered": total_filtered,
                    "total_pages": math.ceil(total_filtered / params.page_size)
                    if params.page_size > 0
                    else 0,
                    "sort_col": sort_col,
                    "sort_dir": sort_dir,
                    "data": rows,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/explorer/aggregate", methods=["GET"])
def api_explorer_aggregate():
    """Aggregate a single country's data by a Fact_Pricing dimension."""
    try:
        params = ExplorerAggregateParams(
            country=request.args.get("country", ""),
            group_by=request.args.get("group_by", "Drug_Type"),
            metric=request.args.get("metric", "count"),
            year=(int(request.args.get("year")) if request.args.get("year") else None),
        )
    except (ValidationError, ValueError) as e:
        if isinstance(e, ValidationError):
            return validation_error_response(e)
        return jsonify({"error": "invalid year"}), 422

    country = params.country.strip().upper()
    if country not in COUNTRY_BRAND_COL:
        return jsonify({"error": f"Unknown country: {country}"}), 422

    allowed_groups = {"Drug_Type", "Dosage_Form_Std", "Year", "Normalized_Spec_Unit"}
    if params.group_by not in allowed_groups:
        return jsonify({"error": f"Invalid group_by: {params.group_by}"}), 400
    metric_sql = {
        "count": "COUNT(*)",
        "avg_price": "AVG(Unit_Price_Raw)",
        "avg_ddd": "AVG(Price_Per_DDD)",
    }
    if params.metric not in metric_sql:
        return jsonify({"error": f"Invalid metric: {params.metric}"}), 400

    where_parts = [
        "Country = ?",
        f"{params.group_by} IS NOT NULL",
        f"CAST({params.group_by} AS VARCHAR) != ''",
    ]
    query_params: list = [country]
    if params.year:
        where_parts.append("Year = ?")
        query_params.append(params.year)
    where_sql = " AND ".join(where_parts)
    agg = metric_sql[params.metric]

    try:
        con = get_db()
        try:
            q = (
                f"SELECT COALESCE(CAST({params.group_by} AS VARCHAR), 'Unknown') AS label, "
                f"{agg} AS value "
                f"FROM Fact_Pricing "
                f"WHERE {where_sql} "
                f"GROUP BY label ORDER BY value DESC"
            )
            df = con.execute(q, query_params).df()
            total = con.execute(
                "SELECT COUNT(*) FROM Fact_Pricing WHERE Country = ?", [country]
            ).fetchone()[0]
            items = []
            for _, r in df.iterrows():
                val = sanitize_nan(r["value"])
                if val is not None and isinstance(val, float):
                    val = round(val, 4)
                items.append({"label": r["label"], "value": val})
            return jsonify(
                {
                    "country": country,
                    "group_by": params.group_by,
                    "metric": params.metric,
                    "total": total,
                    "items": items,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


# ─── 3D timeseries for the Explorer's Browse-tab surface chart ──────────────


@bp.route("/api/explorer/timeseries_3d", methods=["GET"])
def api_explorer_timeseries_3d():
    """Per-(Drug_ID, Year) comparable price grid for the 3D surface chart.

    Collapses multi-spec records via AVG(Price_Per_DDD); falls back to
    AVG(Unit_Price_Raw) when the DDD column is fully NULL in the slice
    (e.g. US Medicare ASP). Returns drugs sorted by their *initial-year*
    comparable price (descending), so the front-end y-axis order produces
    the requested "stair-stepping, then descending" surface.
    """
    try:
        params = ExplorerTimeseries3DParams(
            country=request.args.get("country", ""),
            search=request.args.get("search"),
            drug_type=request.args.get("drug_type"),
            year=(int(request.args.get("year")) if request.args.get("year") else None),
            limit=int(request.args.get("limit", 0) or 0),
        )
    except (ValidationError, ValueError) as e:
        if isinstance(e, ValidationError):
            return validation_error_response(e)
        return jsonify({"error": "invalid params"}), 422

    country = params.country.strip().upper()
    if country not in COUNTRY_BRAND_COL:
        return jsonify({"error": f"Unknown country: {country}"}), 422

    where_parts = ["f.Country = ?"]
    sql_params: list = [country]
    if params.drug_type:
        where_parts.append("f.Drug_Type = ?")
        sql_params.append(params.drug_type)
    if params.year:
        where_parts.append("f.Year = ?")
        sql_params.append(params.year)
    if params.search:
        # Match on Drug_ID + Dim_Drug display names (avoid joining Detail_XX,
        # which would otherwise multiply rows by every spec/SKU per drug).
        where_parts.append(
            "(f.Drug_ID ILIKE ? OR dr.generic_name_en ILIKE ? "
            "OR dr.generic_name_cn ILIKE ? OR dr.brand_name_global ILIKE ?)"
        )
        like = f"%{params.search}%"
        sql_params.extend([like, like, like, like])
    where_sql = " AND ".join(where_parts)

    # CTE: (Drug_ID, Year) grouped comparable price.
    # COALESCE keeps the column populated when a slice has Unit_Price_Raw but
    # no Price_Per_DDD; the metric flag below tells the frontend what it got.
    agg_cte = f"""
    WITH agg AS (
        SELECT f.Drug_ID, f.Year,
            COALESCE(AVG(f.Price_Per_DDD), AVG(f.Unit_Price_Raw)) AS price,
            MAX(f.Currency) AS currency,
            COUNT(*) AS record_count
        FROM Fact_Pricing f
        LEFT JOIN Dim_Drug dr ON f.Drug_ID = dr.Drug_ID
        WHERE {where_sql}
        GROUP BY f.Drug_ID, f.Year
        HAVING COALESCE(AVG(f.Price_Per_DDD), AVG(f.Unit_Price_Raw)) IS NOT NULL
    ),
    first_year AS (
        SELECT Drug_ID, MIN(Year) AS yr0 FROM agg GROUP BY Drug_ID
    ),
    init AS (
        SELECT a.Drug_ID, a.price AS init_price, a.Year AS init_year
        FROM agg a JOIN first_year f ON a.Drug_ID = f.Drug_ID AND a.Year = f.yr0
    ),
    ranked AS (
        SELECT Drug_ID, init_price, init_year,
            ROW_NUMBER() OVER (ORDER BY init_price DESC, Drug_ID) AS rank_idx
        FROM init
    )
    """

    final_q = (
        agg_cte
        + """
        SELECT a.Drug_ID, a.Year, a.price, a.currency, a.record_count,
            r.init_price, r.init_year, r.rank_idx,
            dr.generic_name_cn, dr.generic_name_en, dr.brand_name_global
        FROM agg a
        JOIN ranked r ON a.Drug_ID = r.Drug_ID
        LEFT JOIN Dim_Drug dr ON a.Drug_ID = dr.Drug_ID
        """
    )
    final_params = list(sql_params)
    if params.limit and params.limit > 0:
        final_q += " WHERE r.rank_idx <= ? "
        final_params.append(params.limit)
    final_q += " ORDER BY r.rank_idx, a.Year"

    # Also decide which metric label to surface: if any row in this country
    # slice actually has Price_Per_DDD, we call it "Price/DDD"; otherwise
    # the COALESCE fell back to Unit_Price_Raw country-wide.
    metric_probe = (
        "SELECT COUNT(Price_Per_DDD) AS ddd_n, COUNT(Unit_Price_Raw) AS raw_n "
        "FROM Fact_Pricing f LEFT JOIN Dim_Drug dr ON f.Drug_ID = dr.Drug_ID "
        f"WHERE {where_sql}"
    )

    try:
        con = get_db()
        try:
            df = con.execute(final_q, final_params).df()
            probe = con.execute(metric_probe, sql_params).fetchone()
            ddd_n = int(probe[0] or 0)
            metric_used = "Price_Per_DDD" if ddd_n > 0 else "Unit_Price_Raw"
            metric_label = (
                "Price per DDD (comparable)"
                if metric_used == "Price_Per_DDD"
                else "Unit price (raw)"
            )

            # Group into nested {drug, [{year, price}...]} shape.
            drugs_by_id: dict[str, dict] = {}
            ordered_ids: list[str] = []
            currency = None
            for _, row in df.iterrows():
                year_val = sanitize_nan(row.get("Year"))
                price_val = sanitize_nan(row.get("price"))
                # Rows with no Year (warehouse holds some undated facts) or no
                # price after COALESCE cannot land on the (x=year, z=price) grid.
                if year_val is None or price_val is None:
                    continue
                drug_id = row["Drug_ID"]
                if drug_id not in drugs_by_id:
                    cn = sanitize_nan(row.get("generic_name_cn"))
                    en = sanitize_nan(row.get("generic_name_en"))
                    brand = sanitize_nan(row.get("brand_name_global"))
                    label = cn or en or brand or drug_id
                    drugs_by_id[drug_id] = {
                        "drug_id": drug_id,
                        "label": label,
                        "generic_name_cn": cn,
                        "generic_name_en": en,
                        "initial_year": int(row["init_year"]),
                        "initial_price": round(float(row["init_price"]), 6),
                        "rank": int(row["rank_idx"]),
                        "points": [],
                    }
                    ordered_ids.append(drug_id)
                if currency is None:
                    cur = sanitize_nan(row.get("currency"))
                    if cur:
                        currency = cur
                drugs_by_id[drug_id]["points"].append(
                    {
                        "year": int(year_val),
                        "price": round(float(price_val), 6),
                        "record_count": int(row["record_count"]),
                    }
                )

            drugs = [drugs_by_id[i] for i in ordered_ids]
            year_min = min((p["year"] for d in drugs for p in d["points"]), default=None)
            year_max = max((p["year"] for d in drugs for p in d["points"]), default=None)

            return jsonify(
                {
                    "country": country,
                    "country_label": COUNTRY_LABELS.get(country, country),
                    "currency": currency,
                    "metric": metric_used,
                    "metric_label": metric_label,
                    "year_min": year_min,
                    "year_max": year_max,
                    "total_drugs": len(drugs),
                    "drugs": drugs,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()
