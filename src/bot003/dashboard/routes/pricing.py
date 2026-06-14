"""Pricing / filtering / chart / FX+PPP endpoints.

Migrated from pharma_workspace/backend/app.py.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime

from flask import Blueprint, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from bot003.analytics.fx import FXConverter
from bot003.analytics.ppp import PPPAdjuster
from bot003.config import SETTINGS
from bot003.dashboard._auth import require_write_token
from bot003.dashboard.cross_country_export import (
    CrossCountryExportPayload,
    write_cross_country_export,
)
from bot003.dashboard.price_semantics import countries_for_price_kinds
from bot003.dashboard.pricing_adjustments import it_public_fallback_condition
from bot003.db import get_db
from bot003.db.schema import COUNTRY_BRAND_COL, COUNTRY_LABELS

from .._util import (
    fact_column_expr,
    internal_error_response,
    sanitize_row,
    validation_error_response,
)

bp = Blueprint("pricing", __name__)

# FX / PPP singletons (lazy).
_fx: FXConverter | None = None
_ppp: PPPAdjuster | None = None


def _fx_singleton() -> FXConverter:
    global _fx
    if _fx is None:
        _fx = FXConverter()
    return _fx


def _ppp_singleton() -> PPPAdjuster:
    global _ppp
    if _ppp is None:
        _ppp = PPPAdjuster()
    return _ppp


# ─── pydantic models ─────────────────────────────────────────────────────


class PagingParams(BaseModel):
    """Validate the pagination + optimization knobs for /api/pricing."""

    page: int = Field(default=1, ge=1, le=10_000)
    per_page: int = Field(default=30, ge=1, le=500)


class _PayloadArgs:
    """Small adapter so export JSON can reuse the existing query filter builder."""

    def __init__(self, payload: CrossCountryExportPayload):
        self._values: dict[str, list[str]] = {
            "drug": [payload.drugId or ""],
            "country": payload.countries,
            "brand": payload.brands,
            "drug_type": payload.drugTypes,
            "province": payload.provinces,
            "price_kind": payload.priceKindFilters,
            "spec_unit": [payload.specUnit],
            "dosage_form": [payload.dosageForm],
            "route_group": [payload.routeGroup],
            "quote_unit": [getattr(payload, "quoteUnit", "")],
            "normalization_strategy": [getattr(payload, "normalizationStrategy", "")],
            "analyze_combo": ["true" if payload.analyzeCombo else "false"],
        }

    def get(self, key: str, default=None):
        values = self._values.get(key)
        if not values:
            return default
        return values[0]

    def getlist(self, key: str):
        return [value for value in self._values.get(key, []) if value not in (None, "")]


# ─── simple endpoints ────────────────────────────────────────────────────


@bp.route("/api/last_updated", methods=["GET"])
def get_last_updated():
    """Return a synthetic timestamp (used to invalidate the frontend cache).

    Legacy backed this to a file on disk; we return current time because the
    real invalidation signal now lives in BOT001's update_log.
    """
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    return jsonify({"timestamp": ts})


@bp.route("/api/fx_rates", methods=["GET"])
def api_fx_rates():
    """All FX rates for frontend caching."""
    try:
        return jsonify(_fx_singleton().get_all_rates_for_api())
    except Exception:
        return internal_error_response()


@bp.route("/api/ppp_factors", methods=["GET"])
def api_ppp_factors():
    """All PPP factors for frontend caching."""
    try:
        return jsonify(_ppp_singleton().get_all_factors_for_api())
    except Exception:
        return internal_error_response()


# ─── shared WHERE-clause builder ─────────────────────────────────────────


def _build_where(args):
    """Build shared WHERE clause + params from Flask request args.

    Returns (where_sql, params_list, need_drug_join, drug_id, countries, analyze_combo).
    All placeholders use ? for DuckDB. User input is never f-stringed into SQL.
    """
    parts = ["f.Drug_ID != 'UNMAPPED'", "f.Year IS NOT NULL"]
    params: list = []
    need_drug_join = False

    drug_id = (args.get("drug") or "").strip() or None
    countries = args.getlist("country")
    brands = args.getlist("brand")
    spec_unit = (args.get("spec_unit") or "").strip() or None
    dosage_form = (args.get("dosage_form") or "").strip() or None
    route_group = (args.get("route_group") or "").strip() or None
    quote_unit = (args.get("quote_unit") or "").strip() or None
    normalization_strategy = (args.get("normalization_strategy") or "").strip() or None
    price_kinds = args.getlist("price_kind")
    drug_types = args.getlist("drug_type")
    is_liquid_raw = (args.get("is_liquid") or "").strip()
    analyze_combo = (args.get("analyze_combo") or "").lower() == "true"

    if drug_id:
        parts.append("f.Drug_ID = ?")
        params.append(drug_id)
    if countries:
        ph = ",".join(["?"] * len(countries))
        parts.append(f"f.Country IN ({ph})")
        params.extend(countries)
    price_kind_countries = countries_for_price_kinds(price_kinds)
    if (
        price_kinds
        and price_kind_countries is None
        and any(kind not in ("支付基准", "出厂价", "零售价", "挂网价") for kind in price_kinds)
    ):
        parts.append("1 = 0")
    elif price_kind_countries is not None:
        if not price_kind_countries:
            parts.append("1 = 0")
        else:
            ph = ",".join(["?"] * len(price_kind_countries))
            parts.append(f"f.Country IN ({ph})")
            params.extend(price_kind_countries)
    if brands:
        need_drug_join = True
        brand_conds = []
        for b in brands:
            brand_conds.append("d.brand_name_global ILIKE ?")
            params.append(f"%{b}%")
        parts.append(f"({' OR '.join(brand_conds)})")
    if spec_unit:
        parts.append("f.Normalized_Spec_Unit = ?")
        params.append(spec_unit)
    if dosage_form:
        need_drug_join = True
        parts.append("d.dosage_form_std = ?")
        params.append(dosage_form)
    if route_group:
        parts.append("f.Route_Group = ?")
        params.append(route_group)
    if quote_unit:
        parts.append("COALESCE(f.Quote_Unit, 'pack') = ?")
        params.append(quote_unit)
    if normalization_strategy:
        parts.append("COALESCE(f.Normalization_Strategy, 'price_per_active_content') = ?")
        params.append(normalization_strategy)
    if is_liquid_raw in ("0", "1"):
        parts.append("f.Is_Liquid = ?")
        params.append(is_liquid_raw)
    if drug_types:
        ph = ",".join(["?"] * len(drug_types))
        parts.append(f"COALESCE(f.Drug_Type, 'Unknown') IN ({ph})")
        params.extend(drug_types)

    if not analyze_combo:
        parts.extend(
            [
                "(f.Is_Combination IS NULL OR CAST(f.Is_Combination AS VARCHAR) "
                "IN ('0','N','n','false'))",
                "f.Unit_Price_Raw IS NOT NULL",
                "f.Unit_Price_Raw > 0",
            ]
        )
    else:
        parts.extend(
            [
                "CAST(f.Is_Combination AS VARCHAR) IN ('1','Y','y','true')",
                "f.Price_Raw IS NOT NULL",
                "f.Price_Raw > 0",
                "f.Pack_Size IS NOT NULL",
                "f.Pack_Size > 0",
            ]
        )
    return " AND ".join(parts), params, need_drug_join, drug_id, countries, analyze_combo


def _get_detail_rows(con, country: str, detail_ids: list) -> dict:
    """Fetch detail table rows by detail_id. Table chosen from whitelist."""
    if not detail_ids:
        return {}
    info = COUNTRY_BRAND_COL.get(country)
    if not info:
        return {}
    table_name = info[0]  # whitelist-derived, safe for direct interpolation
    ph = ",".join(["?"] * len(detail_ids))
    rows = con.execute(
        f"SELECT * FROM {table_name} WHERE detail_id IN ({ph})", detail_ids
    ).fetchall()
    cols = [c[0] for c in con.description]
    result: dict = {}
    for r in rows:
        d = dict(zip(cols, r, strict=False))
        did = d.pop("detail_id", None)
        if did is not None:
            result[did] = sanitize_row(d)
    return result


def _pricing_basis_label(row: dict) -> str:
    parts = [
        str(row.get("Quote_Unit") or "pack"),
        str(row.get("Normalization_Strategy") or "price_per_active_content"),
        str(row.get("Normalized_Spec_Unit") or ""),
        str(row.get("Dosage_Form_Std") or ""),
        str(row.get("Route_Group") or ""),
    ]
    return "/".join(part for part in parts if part)


# ─── endpoints ───────────────────────────────────────────────────────────


@bp.route("/api/filters", methods=["GET"])
def api_filters():
    """Cascading filter options for Cross-Country module."""
    try:
        con = get_db()
        try:
            drug_id = (request.args.get("drug") or "").strip() or None
            countries = request.args.getlist("country")

            fp = ["f.Drug_ID != 'UNMAPPED'"]
            prm: list = []
            if drug_id:
                fp.append("f.Drug_ID = ?")
                prm.append(drug_id)
            if countries:
                ph = ",".join(["?"] * len(countries))
                fp.append(f"f.Country IN ({ph})")
                prm.extend(countries)
            base_w = " AND ".join(fp)

            drug_rows = con.execute(
                f"""
                SELECT DISTINCT f.Drug_ID, d.generic_name_en, d.generic_name_cn,
                       d.brand_name_global
                FROM Fact_Pricing f
                JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID
                WHERE {base_w}
                ORDER BY f.Drug_ID LIMIT 500
                """,
                prm,
            ).fetchall()
            cols = [c[0] for c in con.description]
            drugs = [dict(zip(cols, r, strict=False)) for r in drug_rows]

            cp = ["Drug_ID != 'UNMAPPED'"]
            cprm: list = []
            if drug_id:
                cp.append("Drug_ID = ?")
                cprm.append(drug_id)
            c_w = " AND ".join(cp)
            country_rows = con.execute(
                f"""
                SELECT DISTINCT Country, COUNT(*) as cnt
                FROM Fact_Pricing WHERE {c_w}
                GROUP BY Country ORDER BY cnt DESC
                """,
                cprm,
            ).fetchall()
            avail_countries = [{"Country": r[0], "cnt": r[1]} for r in country_rows]

            prov_parts = [
                "dc.CN_province IS NOT NULL",
                "dc.CN_province != ''",
                "dc.CN_province != '省份'",
            ]
            prov_prm: list = []
            if drug_id:
                prov_parts.append("f.Drug_ID = ?")
                prov_prm.append(drug_id)
            prov_w = " AND ".join(prov_parts)
            prov_rows = con.execute(
                f"""
                SELECT DISTINCT dc.CN_province
                FROM Detail_CN dc
                JOIN Fact_Pricing f ON dc.detail_id = f.detail_id
                WHERE {prov_w} ORDER BY dc.CN_province
                """,
                prov_prm,
            ).fetchall()
            provinces = [r[0] for r in prov_rows]

            brand_rows = con.execute(
                f"""
                SELECT DISTINCT d.brand_name_global
                FROM Dim_Drug d
                JOIN Fact_Pricing f ON d.Drug_ID = f.Drug_ID
                WHERE {base_w} AND d.brand_name_global IS NOT NULL
                  AND d.brand_name_global != ''
                ORDER BY d.brand_name_global LIMIT 300
                """,
                prm,
            ).fetchall()
            brands_list = [r[0] for r in brand_rows]

            form_rows = con.execute(
                """
                SELECT DISTINCT dosage_form_std FROM Dim_Drug
                WHERE dosage_form_std IS NOT NULL AND CAST(dosage_form_std AS VARCHAR) != ''
                ORDER BY dosage_form_std
                """
            ).fetchall()
            dosage_forms = [r[0] for r in form_rows]

            dt_rows = con.execute(
                f"""
                SELECT COALESCE(CAST(f.Drug_Type AS VARCHAR), 'Unknown') as dt, COUNT(*) as cnt
                FROM Fact_Pricing f WHERE {base_w}
                GROUP BY COALESCE(CAST(f.Drug_Type AS VARCHAR), 'Unknown')
                """,
                prm,
            ).fetchall()
            drug_types = [{"name": r[0], "count": r[1]} for r in dt_rows]

            return jsonify(
                {
                    "drugs": drugs,
                    "countries": avail_countries,
                    "provinces": provinces,
                    "indications": [],
                    "brands": brands_list,
                    "dosage_forms": dosage_forms,
                    "route_groups": [],
                    "drug_types": drug_types,
                    "country_labels": COUNTRY_LABELS,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/count", methods=["GET"])
def api_count():
    """Pre-query record count."""
    try:
        con = get_db()
        try:
            where_sql, params, need_join, *_ = _build_where(request.args)
            join_sql = "JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID" if need_join else ""
            q = f"SELECT COUNT(*) FROM Fact_Pricing f {join_sql} WHERE {where_sql}"
            count = con.execute(q, params).fetchone()[0]
            return jsonify({"count": count})
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/pricing", methods=["GET"])
def api_pricing():
    """Paginated pricing data grouped by country."""
    try:
        paging = PagingParams(
            page=int(request.args.get("page", 1)),
            per_page=int(request.args.get("per_page", 30)),
        )
    except (ValidationError, ValueError) as e:
        if isinstance(e, ValidationError):
            return validation_error_response(e)
        return jsonify({"error": "invalid paging"}), 422

    try:
        con = get_db()
        try:
            where_sql, params, _need_join, _drug, _cf, analyze_combo = _build_where(request.args)
            optimizations = request.args.getlist("opt")
            provinces = request.args.getlist("province")
            it_exf = "it_exf" in optimizations
            uk_paf = "uk_paf" in optimizations

            join_sql = "JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID"
            count_q = (
                f"SELECT f.Country, COUNT(*) as total "
                f"FROM Fact_Pricing f {join_sql} WHERE {where_sql} "
                f"GROUP BY f.Country ORDER BY total DESC"
            )
            country_counts = {r[0]: r[1] for r in con.execute(count_q, params).fetchall()}

            result: dict = {}
            for country, total in country_counts.items():
                offset = (paging.page - 1) * paging.per_page
                data_params = list(params)

                extra_join = ""
                extra_where = ""
                if country == "CN" and provinces:
                    extra_join = " JOIN Detail_CN dc ON f.detail_id = dc.detail_id"
                    prov_ph = ",".join(["?"] * len(provinces))
                    extra_where = f" AND dc.CN_province IN ({prov_ph})"
                    data_params.extend(provinces)

                # Optimization joins & price expressions.
                # ALL code below is derived from hardcoded optimization flags
                # (it_exf / uk_paf), NOT from user input, so f-string is safe.
                opt_join = ""
                price_cases: list[str] = []
                uprice_cases: list[str] = []
                if it_exf and country == "IT":
                    opt_join += " LEFT JOIN Detail_IT dit ON f.detail_id = dit.detail_id"
                    it_public = it_public_fallback_condition("dit")
                    price_cases.append(f"WHEN {it_public} THEN f.Price_Raw / 1.65")
                    uprice_cases.append(f"WHEN {it_public} THEN f.Unit_Price_Raw / 1.65")
                if uk_paf and country == "UK":
                    price_cases.append(
                        "WHEN f.UK_Tariff_Category LIKE '%Category A%' THEN f.Price_Raw * 0.926 "
                        "WHEN f.UK_Tariff_Category LIKE '%Category C%' THEN f.Price_Raw * 0.730 "
                        "WHEN f.UK_Tariff_Category LIKE '%Category M%' THEN f.Price_Raw * 0.950"
                    )
                    uprice_cases.append(
                        "WHEN f.UK_Tariff_Category LIKE '%Category A%' THEN f.Unit_Price_Raw * 0.926 "
                        "WHEN f.UK_Tariff_Category LIKE '%Category C%' THEN f.Unit_Price_Raw * 0.730 "
                        "WHEN f.UK_Tariff_Category LIKE '%Category M%' THEN f.Unit_Price_Raw * 0.950"
                    )

                price_expr = "f.Price_Raw"
                uprice_expr = "f.Unit_Price_Raw"
                quote_expr = fact_column_expr(con, "Quote_Unit", "'pack'")
                strategy_expr = fact_column_expr(
                    con,
                    "Normalization_Strategy",
                    "'price_per_active_content'",
                )
                if price_cases:
                    price_expr = "CASE " + " ".join(price_cases) + " ELSE f.Price_Raw END"
                    uprice_expr = "CASE " + " ".join(uprice_cases) + " ELSE f.Unit_Price_Raw END"
                uprice_final = f"({price_expr} / f.Pack_Size)" if analyze_combo else uprice_expr

                data_q = (
                    f"SELECT f.Drug_ID, f.Country, f.Currency, f.Year, f.Month, "
                    f"{price_expr} as Price_Raw, "
                    f"{uprice_final} as Unit_Price_Raw, "
                    f"f.Is_Combination, f.Is_Liquid, d.dosage_form_std, "
                    f"TRY_CAST(f.Normalized_Spec_Value AS DOUBLE) as Normalized_Spec_Value, "
                    f"f.Normalized_Spec_Unit, f.Pack_Size, f.Match_Type, f.detail_id, "
                    f"{quote_expr} as Quote_Unit, "
                    f"{strategy_expr} as Normalization_Strategy, "
                    f"f.UK_Tariff_Category, f.Price_Per_DDD, f.Drug_Type, "
                    f"d.generic_name_en, d.generic_name_cn, d.brand_name_global, "
                    f"d.manufacturer, d.atc_code, d.ddd, d.ddd_uom "
                    f"FROM Fact_Pricing f "
                    f"JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID "
                    f"{opt_join}{extra_join} "
                    f"WHERE {where_sql} AND f.Country = ?{extra_where} "
                    f"ORDER BY f.Year DESC, f.Month DESC LIMIT ? OFFSET ?"
                )
                data_params_final = data_params + [country, paging.per_page, offset]
                rows = con.execute(data_q, data_params_final).fetchall()
                cols = [c[0] for c in con.description]

                detail_ids = [dict(zip(cols, r, strict=False)).get("detail_id") for r in rows]
                detail_map = _get_detail_rows(con, country, detail_ids)

                result[country] = {
                    "total": total,
                    "page": paging.page,
                    "per_page": paging.per_page,
                    "pages": (total + paging.per_page - 1) // paging.per_page,
                    "label": COUNTRY_LABELS.get(country, country),
                    "rows": [
                        {
                            **sanitize_row(dict(zip(cols, r, strict=False))),
                            **(
                                detail_map.get(
                                    dict(zip(cols, r, strict=False)).get("detail_id"), {}
                                )
                            ),
                        }
                        for r in rows
                    ],
                }
            return jsonify(result)
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/export/cross-country", methods=["POST"])
@require_write_token
def api_export_cross_country():
    """Export the current Cross-Country Comparator result set to evidence XLSX."""
    try:
        payload = CrossCountryExportPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as e:
        return validation_error_response(e)

    if not (payload.drugId or "").strip():
        return jsonify({"status": "error", "message": "drugId is required"}), 422

    try:
        con = get_db()
        try:
            args = _PayloadArgs(payload)
            where_sql, params, *_ = _build_where(args)
            result = write_cross_country_export(
                con=con,
                payload=payload,
                where_sql=where_sql,
                params=params,
                export_dir=SETTINGS.evidence_export_dir,
            )
            return jsonify(result.model_dump())
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/chart", methods=["GET"])
def api_chart():
    """Aggregated time-series for cross-country chart."""
    try:
        con = get_db()
        try:
            where_sql, params, _need, _drug, _cf, analyze_combo = _build_where(request.args)
            optimizations = request.args.getlist("opt")
            provinces = request.args.getlist("province")
            split_by_drug_type = (request.args.get("split_by_drug_type") or "").lower() == "true"
            it_exf = "it_exf" in optimizations
            uk_paf = "uk_paf" in optimizations

            opt_joins = ""
            price_cases: list[str] = []
            uprice_cases: list[str] = []
            if it_exf:
                opt_joins += (
                    " LEFT JOIN Detail_IT dit ON f.detail_id = dit.detail_id AND f.Country = 'IT'"
                )
                it_public = it_public_fallback_condition("dit")
                price_cases.append(f"WHEN f.Country = 'IT' AND {it_public} THEN f.Price_Raw / 1.65")
                uprice_cases.append(
                    f"WHEN f.Country = 'IT' AND {it_public} THEN f.Unit_Price_Raw / 1.65"
                )
            if uk_paf:
                price_cases.append(
                    "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category A%' "
                    "THEN f.Price_Raw * 0.926 "
                    "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category C%' "
                    "THEN f.Price_Raw * 0.730 "
                    "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category M%' "
                    "THEN f.Price_Raw * 0.950"
                )
                uprice_cases.append(
                    "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category A%' "
                    "THEN f.Unit_Price_Raw * 0.926 "
                    "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category C%' "
                    "THEN f.Unit_Price_Raw * 0.730 "
                    "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category M%' "
                    "THEN f.Unit_Price_Raw * 0.950"
                )
            adjusted_price_expr = "f.Price_Raw"
            adjusted_uprice_expr = "f.Unit_Price_Raw"
            if price_cases:
                adjusted_price_expr = "CASE " + " ".join(price_cases) + " ELSE f.Price_Raw END"
                adjusted_uprice_expr = (
                    "CASE " + " ".join(uprice_cases) + " ELSE f.Unit_Price_Raw END"
                )
            price_expr = (
                f"({adjusted_price_expr} / f.Pack_Size)" if analyze_combo else adjusted_uprice_expr
            )
            quote_expr = fact_column_expr(con, "Quote_Unit", "'pack'")
            strategy_expr = fact_column_expr(
                con,
                "Normalization_Strategy",
                "'price_per_active_content'",
            )

            extra_join = ""
            extra_where = ""
            if provinces:
                extra_join = " LEFT JOIN Detail_CN dc ON f.detail_id = dc.detail_id"
                prov_ph = ",".join(["?"] * len(provinces))
                extra_where = f" AND (f.Country != 'CN' OR dc.CN_province IN ({prov_ph}))"
                params = list(params) + list(provinces)

            dt_col = ", f.Drug_Type" if split_by_drug_type else ""
            raw_q = (
                f"SELECT f.Country, f.Currency, f.Year, f.Month, "
                f"{price_expr} as Unit_Price_Raw{dt_col}, "
                f"{quote_expr} as Quote_Unit, "
                f"{strategy_expr} as Normalization_Strategy, "
                f"COALESCE(f.Normalized_Spec_Unit, '') as Normalized_Spec_Unit, "
                f"COALESCE(f.Dosage_Form_Std, '') as Dosage_Form_Std, "
                f"COALESCE(f.Route_Group, '') as Route_Group "
                f"FROM Fact_Pricing f "
                f"JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID "
                f"{opt_joins}{extra_join} "
                f"WHERE {where_sql}{extra_where} "
                f"ORDER BY f.Country, f.Year, f.Month"
            )
            rows = con.execute(raw_q, params).fetchall()
            col_names = [c[0] for c in con.description]

            raw_points: list[tuple[str, str, str, object]] = []
            bases_by_key: dict[str, set[str]] = defaultdict(set)
            currency_map: dict = {}
            for r in rows:
                rd = dict(zip(col_names, r, strict=False))
                raw_year = rd["Year"]
                raw_month = rd["Month"]
                if not raw_year or not str(raw_year).strip().isdigit():
                    continue
                month = (
                    str(raw_month).strip().zfill(2)
                    if raw_month and str(raw_month).strip().isdigit()
                    else "01"
                )
                year = str(raw_year).strip()
                if split_by_drug_type:
                    dt = rd.get("Drug_Type", "Unknown")
                    dt_label = "Originator" if dt == "Originator" else "Non-Originator"
                    base_key = f"{rd['Country']} - {dt_label}"
                else:
                    base_key = rd["Country"]
                basis = _pricing_basis_label(rd)
                bases_by_key[base_key].add(basis)
                raw_points.append((base_key, basis, f"{year}-{month}", rd["Unit_Price_Raw"]))
                currency_map[base_key] = rd["Currency"]

            buckets: dict = defaultdict(list)
            for base_key, basis, period, value in raw_points:
                country_key = (
                    f"{base_key} · {basis}"
                    if len(bases_by_key.get(base_key, set())) > 1
                    else base_key
                )
                year, month = period.split("-", 1)
                buckets[(country_key, year, month)].append(value)
                currency_map[country_key] = currency_map.get(base_key)

            series: dict = defaultdict(list)
            for (country, year, month), values in sorted(
                buckets.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])
            ):
                period = f"{year}-{month}"
                vals = [v for v in values if v is not None]
                if not vals:
                    continue
                n = len(vals)
                sv = sorted(vals)
                med = statistics.median(sv)
                p25 = sv[max(0, n // 4 - 1)] if n >= 4 else sv[0]
                p75 = sv[min(n - 1, 3 * n // 4)] if n >= 4 else sv[-1]
                series[country].append(
                    {
                        "period": period,
                        "median": round(med, 6),
                        "p25": round(p25, 6),
                        "p75": round(p75, 6),
                        "min": round(sv[0], 6),
                        "max": round(sv[-1], 6),
                        "count": n,
                    }
                )
            return jsonify(
                {
                    "series": dict(series),
                    "currency_map": currency_map,
                    "country_labels": COUNTRY_LABELS,
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()


@bp.route("/api/cn_average", methods=["GET"])
def api_cn_average():
    """CN province-averaged pricing data."""
    try:
        con = get_db()
        try:
            drug_id = (request.args.get("drug") or "").strip() or None
            brands = request.args.getlist("brand")
            provinces = request.args.getlist("province")
            price_kinds = request.args.getlist("price_kind")
            analyze_combo = (request.args.get("analyze_combo") or "").lower() == "true"
            drug_types = request.args.getlist("drug_type")
            spec_unit = (request.args.get("spec_unit") or "").strip() or None
            dosage_form = (request.args.get("dosage_form") or "").strip() or None
            route_group = (request.args.get("route_group") or "").strip() or None

            price_kind_countries = countries_for_price_kinds(price_kinds)
            if price_kind_countries is not None and "CN" not in price_kind_countries:
                return jsonify({"series": [], "currency": "CNY"})

            wp = ["f.Drug_ID != 'UNMAPPED'", "f.Country = 'CN'"]
            prm: list = []
            if not analyze_combo:
                wp.extend(
                    [
                        "(f.Is_Combination IS NULL OR CAST(f.Is_Combination AS VARCHAR) "
                        "IN ('0','N','n','false'))",
                        "f.Unit_Price_Raw IS NOT NULL",
                        "f.Unit_Price_Raw > 0",
                    ]
                )
                base_price = "f.Unit_Price_Raw"
            else:
                wp.extend(
                    [
                        "CAST(f.Is_Combination AS VARCHAR) IN ('1','Y','y','true')",
                        "f.Price_Raw IS NOT NULL",
                        "f.Price_Raw > 0",
                        "f.Pack_Size IS NOT NULL",
                        "f.Pack_Size > 0",
                    ]
                )
                base_price = "(f.Price_Raw / f.Pack_Size)"

            if drug_id:
                wp.append("f.Drug_ID = ?")
                prm.append(drug_id)
            if brands:
                for b in brands:
                    wp.append("d.brand_name_global ILIKE ?")
                    prm.append(f"%{b}%")
            if drug_types:
                ph = ",".join(["?"] * len(drug_types))
                wp.append(f"COALESCE(f.Drug_Type, 'Unknown') IN ({ph})")
                prm.extend(drug_types)
            if spec_unit:
                wp.append("f.Normalized_Spec_Unit = ?")
                prm.append(spec_unit)
            if dosage_form:
                wp.append("d.dosage_form_std = ?")
                prm.append(dosage_form)
            if route_group:
                wp.append("f.Route_Group = ?")
                prm.append(route_group)

            extra_join = ""
            extra_where = ""
            if provinces:
                extra_join = " JOIN Detail_CN dc ON f.detail_id = dc.detail_id"
                prov_ph = ",".join(["?"] * len(provinces))
                extra_where = f" AND dc.CN_province IN ({prov_ph})"
                prm.extend(provinces)

            w = " AND ".join(wp)
            q = (
                f"SELECT f.Year, f.Month, "
                f"AVG({base_price}) as avg_price, "
                f"MIN({base_price}) as min_price, "
                f"MAX({base_price}) as max_price, "
                f"COUNT(*) as cnt, f.Currency "
                f"FROM Fact_Pricing f "
                f"JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID "
                f"{extra_join} "
                f"WHERE {w}{extra_where} "
                f"  AND f.Year IS NOT NULL "
                f"  AND TRY_CAST(f.Year AS INTEGER) IS NOT NULL "
                f"GROUP BY f.Year, f.Month, f.Currency "
                f"ORDER BY f.Year, f.Month"
            )
            rows = con.execute(q, prm).fetchall()
            cols = [c[0] for c in con.description]
            result: list = []
            currency = "CNY"
            for r in rows:
                d = dict(zip(cols, r, strict=False))
                raw_year = d["Year"]
                raw_month = d["Month"]
                if not raw_year or not str(raw_year).strip().isdigit():
                    continue
                month = (
                    str(raw_month).strip().zfill(2)
                    if raw_month and str(raw_month).strip().isdigit()
                    else "01"
                )
                period = f"{str(raw_year).strip()}-{month}"
                result.append(
                    {
                        "period": period,
                        "median": round(d["avg_price"], 6),
                        "p25": round(d["min_price"], 6),
                        "p75": round(d["max_price"], 6),
                        "min": round(d["min_price"], 6),
                        "max": round(d["max_price"], 6),
                        "count": d["cnt"],
                    }
                )
                currency = d["Currency"] or "CNY"
            return jsonify({"series": result, "currency": currency})
        finally:
            con.close()
    except Exception:
        return internal_error_response()
