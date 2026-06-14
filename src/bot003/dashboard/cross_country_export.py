"""XLSX evidence export for the Cross-Country Comparator."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, Field

from bot003.analytics.fx import FXConverter
from bot003.analytics.ppp import PPPAdjuster
from bot003.db.schema import COUNTRY_BRAND_COL, COUNTRY_LABELS

from ._util import fact_column_expr, sanitize_row
from .pricing_adjustments import it_public_fallback_condition, it_public_fallback_row

FxMode = Literal["raw", "historical", "latest", "ppp"]


class CrossCountryExportPayload(BaseModel):
    drugId: str | None = None
    drugLabel: str = ""
    countries: list[str] = Field(default_factory=list)
    brands: list[str] = Field(default_factory=list)
    drugTypes: list[str] = Field(default_factory=list)
    provinces: list[str] = Field(default_factory=list)
    fxMode: FxMode = "raw"
    targetCurrency: str = "USD"
    itExf: bool = False
    ukPaf: bool = False
    analyzeCombo: bool = False
    splitByDrugType: bool = False
    showCnAvg: bool = False
    priceKindFilters: list[str] = Field(default_factory=list)
    specUnit: str = ""
    dosageForm: str = ""
    routeGroup: str = ""
    quoteUnit: str = ""
    normalizationStrategy: str = ""


class ExportResult(BaseModel):
    status: str
    file_name: str
    file_path: str
    exported_at: str
    rows_exported: int
    sheet_names: list[str]


def _normalized_payload(payload: CrossCountryExportPayload) -> CrossCountryExportPayload:
    if payload.fxMode == "ppp" and payload.targetCurrency != "INTL":
        return payload.model_copy(update={"targetCurrency": "INTL"})
    return payload


MERGED_CORE_HEADERS = [
    "export_timestamp",
    "Drug_ID",
    "generic_name_en",
    "generic_name_cn",
    "brand_name_global",
    "manufacturer",
    "atc_code",
    "Country",
    "country_label",
    "Currency",
    "Year",
    "Month",
    "period",
    "Price_Raw_Source",
    "Unit_Price_Raw_Source",
    "Price_Raw_Adjusted_Native",
    "Unit_Price_Adjusted_Native",
    "Price_Export",
    "Unit_Price_Export",
    "fx_mode",
    "target_currency",
    "source_currency_for_conversion",
    "conversion_coefficient",
    "fx_source_rate_to_cny",
    "fx_target_rate_to_cny",
    "ppp_factor",
    "ppp_requested_year",
    "ppp_resolved_year",
    "ppp_fallback_applied",
    "ppp_fallback_reason",
    "conversion_status",
    "conversion_formula",
    "it_exf_applied",
    "uk_paf_multiplier",
    "Is_Combination",
    "Is_Liquid",
    "dosage_form_std",
    "Quote_Unit",
    "Normalization_Strategy",
    "Normalized_Spec_Value",
    "Normalized_Spec_Unit",
    "Pack_Size",
    "Match_Type",
    "Price_Per_DDD",
    "Drug_Type",
    "detail_id",
]

AUDIT_HEADERS = [
    "section",
    "key",
    "value",
    "country",
    "period",
    "year",
    "month",
    "source_currency",
    "target_currency",
    "factor_type",
    "factor_value",
    "rows_using",
    "formula",
    "source",
    "factor_year_used",
    "factor_fallback",
    "notes",
]


def write_cross_country_export(
    *,
    con,
    payload: CrossCountryExportPayload,
    where_sql: str,
    params: list[Any],
    export_dir: Path,
    exported_at: datetime | None = None,
) -> ExportResult:
    exported_at = exported_at or datetime.now()
    payload = _normalized_payload(payload)
    exported_at_iso = exported_at.isoformat(timespec="seconds")
    rows = _fetch_export_rows(con, payload, where_sql, params)
    fx_data = FXConverter().get_all_rates_for_api()
    ppp_data = PPPAdjuster().get_all_factors_for_api()

    merged_rows = [
        _build_merged_row(row, payload, exported_at_iso, fx_data, ppp_data) for row in rows
    ]
    audit_rows = _build_audit_rows(payload, exported_at_iso, merged_rows, fx_data, ppp_data)

    export_dir.mkdir(parents=True, exist_ok=True)
    file_name = _export_filename(payload, exported_at)
    out_path = _unique_path(export_dir / file_name)

    workbook = Workbook()
    merged_sheet = workbook.active
    merged_sheet.title = "merged_data"
    audit_sheet = workbook.create_sheet("conversion_audit")

    _write_table(merged_sheet, merged_rows, _merged_headers(merged_rows))
    _write_table(audit_sheet, audit_rows, AUDIT_HEADERS)

    workbook.save(out_path)
    return ExportResult(
        status="success",
        file_name=out_path.name,
        file_path=str(out_path),
        exported_at=exported_at_iso,
        rows_exported=len(merged_rows),
        sheet_names=workbook.sheetnames,
    )


def _fetch_export_rows(con, payload: CrossCountryExportPayload, where_sql: str, params: list[Any]):
    it_exf = payload.itExf
    uk_paf = payload.ukPaf

    opt_join = ""
    price_cases: list[str] = []
    uprice_cases: list[str] = []
    if it_exf:
        opt_join += " LEFT JOIN Detail_IT dit ON f.detail_id = dit.detail_id AND f.Country = 'IT'"
        it_public = it_public_fallback_condition("dit")
        price_cases.append(f"WHEN f.Country = 'IT' AND {it_public} THEN f.Price_Raw / 1.65")
        uprice_cases.append(f"WHEN f.Country = 'IT' AND {it_public} THEN f.Unit_Price_Raw / 1.65")
    if uk_paf:
        price_cases.append(
            "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category A%' THEN f.Price_Raw * 0.926 "
            "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category C%' THEN f.Price_Raw * 0.730 "
            "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category M%' THEN f.Price_Raw * 0.950"
        )
        uprice_cases.append(
            "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category A%' THEN f.Unit_Price_Raw * 0.926 "
            "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category C%' THEN f.Unit_Price_Raw * 0.730 "
            "WHEN f.Country = 'UK' AND f.UK_Tariff_Category LIKE '%Category M%' THEN f.Unit_Price_Raw * 0.950"
        )

    price_expr = "f.Price_Raw"
    uprice_expr = "f.Unit_Price_Raw"
    if price_cases:
        price_expr = "CASE " + " ".join(price_cases) + " ELSE f.Price_Raw END"
        uprice_expr = "CASE " + " ".join(uprice_cases) + " ELSE f.Unit_Price_Raw END"
    unit_adjusted_expr = f"({price_expr} / f.Pack_Size)" if payload.analyzeCombo else uprice_expr

    extra_join = ""
    extra_where = ""
    data_params = list(params)
    if payload.provinces:
        extra_join = " LEFT JOIN Detail_CN dc ON f.detail_id = dc.detail_id"
        prov_ph = ",".join(["?"] * len(payload.provinces))
        extra_where = f" AND (f.Country != 'CN' OR dc.CN_province IN ({prov_ph}))"
        data_params.extend(payload.provinces)

    quote_expr = fact_column_expr(con, "Quote_Unit", "'pack'")
    strategy_expr = fact_column_expr(
        con,
        "Normalization_Strategy",
        "'price_per_active_content'",
    )

    query = (
        f"SELECT f.Drug_ID, f.Country, f.Currency, f.Year, f.Month, "
        f"f.Price_Raw as Price_Raw_Source, "
        f"f.Unit_Price_Raw as Unit_Price_Raw_Source, "
        f"{price_expr} as Price_Raw_Adjusted_Native, "
        f"{unit_adjusted_expr} as Unit_Price_Adjusted_Native, "
        f"f.Is_Combination, f.Is_Liquid, d.dosage_form_std, "
        f"{quote_expr} as Quote_Unit, "
        f"{strategy_expr} as Normalization_Strategy, "
        f"TRY_CAST(f.Normalized_Spec_Value AS DOUBLE) as Normalized_Spec_Value, "
        f"f.Normalized_Spec_Unit, f.Pack_Size, f.Match_Type, f.detail_id, "
        f"f.UK_Tariff_Category, f.Price_Per_DDD, f.Drug_Type, "
        f"d.generic_name_en, d.generic_name_cn, d.brand_name_global, "
        f"d.manufacturer, d.atc_code, d.ddd, d.ddd_uom "
        f"FROM Fact_Pricing f "
        f"JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID "
        f"{opt_join}{extra_join} "
        f"WHERE {where_sql}{extra_where} "
        f"ORDER BY f.Country, f.Year, f.Month, f.detail_id"
    )
    rows = con.execute(query, data_params).fetchall()
    cols = [c[0] for c in con.description]
    base_rows = [sanitize_row(dict(zip(cols, row, strict=False))) for row in rows]
    return _merge_detail_rows(con, base_rows)


def _merge_detail_rows(con, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    detail_ids_by_country: dict[str, list[Any]] = {}
    for row in rows:
        country = row.get("Country")
        detail_id = row.get("detail_id")
        if country and detail_id is not None:
            detail_ids_by_country.setdefault(str(country), []).append(detail_id)

    detail_maps: dict[str, dict[Any, dict[str, Any]]] = {}
    for country, detail_ids in detail_ids_by_country.items():
        info = COUNTRY_BRAND_COL.get(country)
        if not info:
            continue
        unique_ids = list(dict.fromkeys(detail_ids))
        ph = ",".join(["?"] * len(unique_ids))
        detail_rows = con.execute(
            f"SELECT * FROM {info[0]} WHERE detail_id IN ({ph})", unique_ids
        ).fetchall()
        detail_cols = [c[0] for c in con.description]
        mapped: dict[Any, dict[str, Any]] = {}
        for detail_row in detail_rows:
            detail = sanitize_row(dict(zip(detail_cols, detail_row, strict=False)))
            detail_id = detail.pop("detail_id", None)
            if detail_id is not None:
                mapped[detail_id] = detail
        detail_maps[country] = mapped

    merged = []
    for row in rows:
        detail = detail_maps.get(str(row.get("Country")), {}).get(row.get("detail_id"), {})
        merged.append({**row, **detail})
    return merged


def _build_merged_row(
    row: dict[str, Any],
    payload: CrossCountryExportPayload,
    exported_at_iso: str,
    fx_data: dict[str, Any],
    ppp_data: dict[str, Any],
) -> dict[str, Any]:
    year = str(row.get("Year") or "").strip()
    month = str(row.get("Month") or "1").strip().zfill(2)
    period = f"{year}-{month}" if year else ""
    context = _conversion_context(row, payload, year, month, fx_data, ppp_data)

    unit_export = _apply_coefficient(row.get("Unit_Price_Adjusted_Native"), context)
    price_export = _apply_coefficient(row.get("Price_Raw_Adjusted_Native"), context)

    merged = dict(row)
    merged.update(
        {
            "export_timestamp": exported_at_iso,
            "country_label": COUNTRY_LABELS.get(str(row.get("Country")), str(row.get("Country"))),
            "period": period,
            "Price_Export": price_export,
            "Unit_Price_Export": unit_export,
            "fx_mode": payload.fxMode,
            "target_currency": payload.targetCurrency,
            **context,
            "it_exf_applied": _it_exf_applied(row, payload),
            "uk_paf_multiplier": _uk_paf_multiplier(row, payload),
        }
    )
    return merged


def _conversion_context(
    row: dict[str, Any],
    payload: CrossCountryExportPayload,
    year: str,
    month: str,
    fx_data: dict[str, Any],
    ppp_data: dict[str, Any],
) -> dict[str, Any]:
    country = str(row.get("Country") or "")
    currency = str(row.get("Currency") or "")
    source_currency = fx_data.get("country_currency", {}).get(country) or currency
    period = f"{year}-{month}" if year else ""

    if payload.fxMode == "raw":
        return {
            "source_currency_for_conversion": source_currency,
            "conversion_coefficient": 1.0,
            "fx_source_rate_to_cny": None,
            "fx_target_rate_to_cny": None,
            "ppp_factor": None,
            "conversion_status": "raw_no_conversion",
            "conversion_formula": "native amount",
        }

    if payload.fxMode == "ppp":
        meta = _resolve_ppp_factor(ppp_data, country, year)
        factor = meta["factor"] if meta else None
        coefficient = (1 / factor) if factor else None
        return {
            "source_currency_for_conversion": source_currency,
            "conversion_coefficient": coefficient,
            "fx_source_rate_to_cny": None,
            "fx_target_rate_to_cny": None,
            "ppp_factor": factor,
            "ppp_requested_year": meta["requested_year"] if meta else (year or None),
            "ppp_resolved_year": meta["resolved_year"] if meta else None,
            "ppp_fallback_applied": meta["fallback_applied"] if meta else False,
            "ppp_fallback_reason": (meta["fallback_reason"] if meta else "missing_country_or_year"),
            "conversion_status": "converted" if coefficient is not None else "missing_ppp_factor",
            "conversion_formula": "native amount / PPP factor",
        }

    latest = fx_data.get("latest") or {}
    monthly = fx_data.get("monthly_rates") or {}
    rates = latest if payload.fxMode == "latest" else monthly.get(period) or latest
    src_rate = 1.0 if source_currency == "CNY" else rates.get(source_currency)
    target_currency = payload.targetCurrency
    tgt_rate = 1.0 if target_currency == "CNY" else rates.get(target_currency)

    if source_currency == target_currency:
        coefficient = 1.0
        status = "same_currency"
    elif src_rate is None or tgt_rate in (None, 0):
        coefficient = None
        status = "missing_fx_rate"
    else:
        coefficient = src_rate / tgt_rate
        status = "converted"

    return {
        "source_currency_for_conversion": source_currency,
        "conversion_coefficient": coefficient,
        "fx_source_rate_to_cny": src_rate,
        "fx_target_rate_to_cny": tgt_rate,
        "ppp_factor": None,
        "conversion_status": status,
        "conversion_formula": "native amount * source_rate_to_cny / target_rate_to_cny",
    }


def _apply_coefficient(amount: Any, context: dict[str, Any]) -> float | None:
    if amount is None:
        return None
    coefficient = context.get("conversion_coefficient")
    if coefficient is None:
        return None
    return round(float(amount) * float(coefficient), 10)


def _resolve_ppp_factor(ppp_data: dict[str, Any], country: str, year: str) -> dict[str, Any] | None:
    """Resolve PPP factor with fallback metadata.

    Returns dict {factor, requested_year, resolved_year, fallback_applied,
    fallback_reason} or None when no factor is available for that country.
    """
    data = ppp_data.get(country) or {}
    if not data and country == "US_NADAC":
        data = ppp_data.get("US") or {}
    requested = str(year).strip()
    if not data or not requested:
        return None
    if requested in data:
        return {
            "factor": data[requested],
            "requested_year": requested,
            "resolved_year": requested,
            "fallback_applied": False,
            "fallback_reason": None,
        }
    available = sorted(str(y) for y in data)
    if requested < available[0]:
        return {
            "factor": data[available[0]],
            "requested_year": requested,
            "resolved_year": available[0],
            "fallback_applied": True,
            "fallback_reason": "year_below_cache_min",
        }
    if requested > available[-1]:
        return {
            "factor": data[available[-1]],
            "requested_year": requested,
            "resolved_year": available[-1],
            "fallback_applied": True,
            "fallback_reason": "year_above_cache_max",
        }
    import bisect

    idx = bisect.bisect_left(available, requested)
    resolved = available[max(0, idx - 1)]
    return {
        "factor": data[resolved],
        "requested_year": requested,
        "resolved_year": resolved,
        "fallback_applied": True,
        "fallback_reason": "year_within_cache_gap",
    }


def _it_exf_applied(row: dict[str, Any], payload: CrossCountryExportPayload) -> bool:
    return bool(payload.itExf and row.get("Country") == "IT" and it_public_fallback_row(row))


def _uk_paf_multiplier(row: dict[str, Any], payload: CrossCountryExportPayload) -> float | None:
    if not payload.ukPaf or row.get("Country") != "UK":
        return None
    category = str(row.get("UK_Tariff_Category") or "")
    if "Category A" in category:
        return 0.926
    if "Category C" in category:
        return 0.730
    if "Category M" in category:
        return 0.950
    return None


def _build_audit_rows(
    payload: CrossCountryExportPayload,
    exported_at_iso: str,
    merged_rows: list[dict[str, Any]],
    fx_data: dict[str, Any],
    ppp_data: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rows.extend(
        [
            _audit("export_metadata", "export_timestamp", exported_at_iso),
            _audit("export_metadata", "row_count", len(merged_rows)),
            _audit("export_metadata", "sheet_1", "merged_data"),
            _audit("export_metadata", "sheet_2", "conversion_audit"),
        ]
    )

    for key, value in payload.model_dump().items():
        rows.append(_audit("filter_state", key, _json_value(value)))

    usage_counter: Counter[tuple[Any, ...]] = Counter()
    for row in merged_rows:
        key = (
            row.get("Country"),
            row.get("period"),
            row.get("Year"),
            row.get("Month"),
            row.get("source_currency_for_conversion"),
            row.get("target_currency"),
            row.get("fx_mode"),
            row.get("conversion_coefficient"),
            row.get("fx_source_rate_to_cny"),
            row.get("fx_target_rate_to_cny"),
            row.get("ppp_factor"),
            row.get("ppp_resolved_year"),
            row.get("ppp_fallback_applied"),
            row.get("ppp_fallback_reason"),
            row.get("conversion_status"),
            row.get("conversion_formula"),
        )
        usage_counter[key] += 1

    used_periods = set()
    used_years_by_country: set[tuple[str, str]] = set()
    used_currencies = set()
    for key, count in sorted(
        usage_counter.items(),
        key=lambda kv: tuple("" if v is None else str(v) for v in kv[0]),
    ):
        (
            country,
            period,
            year,
            month,
            source_currency,
            target_currency,
            fx_mode,
            coefficient,
            src_rate,
            tgt_rate,
            ppp_factor,
            ppp_resolved_year,
            ppp_fallback_applied,
            ppp_fallback_reason,
            status,
            formula,
        ) = key
        used_periods.add(period)
        if country and year:
            used_years_by_country.add((str(country), str(year)))
        if source_currency:
            used_currencies.add(str(source_currency))
        if target_currency:
            used_currencies.add(str(target_currency))
        rows.append(
            _audit(
                "conversion_used",
                str(fx_mode),
                coefficient,
                country=country,
                period=period,
                year=year,
                month=month,
                source_currency=source_currency,
                target_currency=target_currency,
                factor_type="coefficient",
                factor_value=coefficient,
                rows_using=count,
                formula=formula,
                source="derived_from_frontend_conversion_contract",
                notes=str(status),
            )
        )
        if src_rate is not None:
            rows.append(
                _audit(
                    "conversion_used",
                    "fx_source_rate_to_cny",
                    src_rate,
                    country=country,
                    period=period,
                    year=year,
                    month=month,
                    source_currency=source_currency,
                    target_currency=target_currency,
                    factor_type="fx_rate",
                    factor_value=src_rate,
                    rows_using=count,
                    formula="1 source currency = rate CNY",
                    source="003_PR.csv normalized API cache",
                )
            )
        if tgt_rate is not None:
            rows.append(
                _audit(
                    "conversion_used",
                    "fx_target_rate_to_cny",
                    tgt_rate,
                    country=country,
                    period=period,
                    year=year,
                    month=month,
                    source_currency=source_currency,
                    target_currency=target_currency,
                    factor_type="fx_rate",
                    factor_value=tgt_rate,
                    rows_using=count,
                    formula="1 target currency = rate CNY",
                    source="003_PR.csv normalized API cache",
                )
            )
        if ppp_factor is not None:
            rows.append(
                _audit(
                    "conversion_used",
                    "ppp_factor",
                    ppp_factor,
                    country=country,
                    period=period,
                    year=year,
                    month=month,
                    source_currency=source_currency,
                    target_currency=target_currency,
                    factor_type="ppp_factor",
                    factor_value=ppp_factor,
                    rows_using=count,
                    formula="LCU per international dollar",
                    source="003_PPP.csv normalized API cache",
                    factor_year_used=ppp_resolved_year,
                    factor_fallback=ppp_fallback_reason if ppp_fallback_applied else None,
                )
            )

    monthly_rates = fx_data.get("monthly_rates") or {}
    latest_rates = fx_data.get("latest") or {}
    for period in sorted(p for p in used_periods if p):
        period_rates = monthly_rates.get(str(period)) or {}
        if not period_rates:
            rows.append(
                _audit("fx_raw_monthly", "missing_period", None, period=period, source="003_PR.csv")
            )
        for currency in sorted(used_currencies):
            rows.append(
                _audit(
                    "fx_raw_monthly",
                    currency,
                    period_rates.get(currency),
                    period=period,
                    source_currency=currency,
                    factor_type="fx_rate",
                    factor_value=period_rates.get(currency),
                    formula="1 currency = rate CNY",
                    source="003_PR.csv normalized API cache",
                )
            )

    for currency in sorted(used_currencies):
        rows.append(
            _audit(
                "fx_raw_latest",
                currency,
                latest_rates.get(currency),
                source_currency=currency,
                factor_type="fx_rate",
                factor_value=latest_rates.get(currency),
                formula="1 currency = rate CNY",
                source="003_PR.csv normalized API cache",
            )
        )

    for country, year in sorted(used_years_by_country):
        factor = (ppp_data.get(country) or {}).get(year)
        rows.append(
            _audit(
                "ppp_raw_yearly",
                country,
                factor,
                country=country,
                year=year,
                factor_type="ppp_factor",
                factor_value=factor,
                formula="LCU per international dollar",
                source="003_PPP.csv normalized API cache",
            )
        )

    return rows


def _audit(
    section: str,
    key: str,
    value: Any,
    *,
    country: Any = None,
    period: Any = None,
    year: Any = None,
    month: Any = None,
    source_currency: Any = None,
    target_currency: Any = None,
    factor_type: Any = None,
    factor_value: Any = None,
    rows_using: Any = None,
    formula: Any = None,
    source: Any = None,
    factor_year_used: Any = None,
    factor_fallback: Any = None,
    notes: Any = None,
) -> dict[str, Any]:
    return {
        "section": section,
        "key": key,
        "value": value,
        "country": country,
        "period": period,
        "year": year,
        "month": month,
        "source_currency": source_currency,
        "target_currency": target_currency,
        "factor_type": factor_type,
        "factor_value": factor_value,
        "rows_using": rows_using,
        "formula": formula,
        "source": source,
        "factor_year_used": factor_year_used,
        "factor_fallback": factor_fallback,
        "notes": notes,
    }


def _json_value(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def _export_filename(payload: CrossCountryExportPayload, exported_at: datetime) -> str:
    drug_id = _safe_slug(payload.drugId or "unknown_drug")
    fx_mode = _safe_slug(payload.fxMode)
    target_currency = _safe_slug(payload.targetCurrency or "native")
    timestamp = exported_at.strftime("%Y%m%d_%H%M%S")
    return f"D2_BOT003_cross_country_{drug_id}_{fx_mode}_{target_currency}_{timestamp}.xlsx"


def _safe_slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    cleaned = cleaned.strip("._-")
    return cleaned[:80] or "value"


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for idx in range(1, 1000):
        candidate = path.with_name(f"{stem}_{idx:03d}{suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"Could not allocate unique export path for {path}")


def _merged_headers(rows: list[dict[str, Any]]) -> list[str]:
    seen = set(MERGED_CORE_HEADERS)
    extra_headers = sorted({key for row in rows for key in row if key not in seen})
    return MERGED_CORE_HEADERS + extra_headers


def _write_table(sheet: Worksheet, rows: list[dict[str, Any]], headers: list[str]) -> None:
    sheet.append(headers)
    for row in rows:
        sheet.append([_excel_value(row.get(header)) for header in headers])
    sheet.freeze_panes = "A2"
    for idx, header in enumerate(headers, start=1):
        width = min(max(len(str(header)) + 2, 12), 42)
        sheet.column_dimensions[sheet.cell(row=1, column=idx).column_letter].width = width
    sheet.auto_filter.ref = sheet.dimensions


def _excel_value(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value
