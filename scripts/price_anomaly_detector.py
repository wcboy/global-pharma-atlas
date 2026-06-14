"""Detect suspicious comparable-unit-price time series in the warehouse.

The detector intentionally flags candidates for manual review. It does not try
to prove that a price is wrong; the goal is to collect country/drug pairs where
specification parsing or price normalization deserves closer inspection.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

import duckdb

from bot003.config import SETTINGS
from bot003.db.schema import COUNTRY_BRAND_COL


SIMPLE_MULTIPLES = (2.0, 3.0, 4.0, 5.0, 10.0, 20.0, 50.0, 100.0)
UNMAPPED_DRUG_IDS = (
    "UNMAPPED",
    "TCM_UNMAPPED",
    "COMBO_UNMAPPED",
    "DEVICE_UNMAPPED",
    "VACCINE_UNMAPPED",
)


@dataclass(frozen=True)
class AnomalyThresholds:
    """Tunable heuristics for suspicious price movement."""

    jump_factor: float = 8.0
    range_ratio: float = 8.0
    oscillation_min_factor: float = 1.8
    oscillation_min_changes: int = 4
    oscillation_alternation_share: float = 0.8
    multiple_tolerance: float = 0.08
    min_periods: int = 4


@dataclass(frozen=True)
class SeriesPoint:
    country: str
    drug_id: str
    currency: str
    year: int
    month: int
    median_unit_price: float
    min_unit_price: float | None = None
    max_unit_price: float | None = None
    avg_unit_price: float | None = None
    row_count: int = 0
    detail_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def period(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def period_index(self) -> int:
        return self.year * 12 + self.month


@dataclass(frozen=True)
class SeriesAnomaly:
    country: str
    drug_id: str
    currency: str
    anomaly_types: list[str]
    n_periods: int
    first_period: str
    last_period: str
    min_median_unit_price: float
    max_median_unit_price: float
    median_of_medians: float
    range_ratio: float
    max_jump_factor: float
    oscillation_score: float
    multiple_factors: list[float]
    transition_events: list[dict[str, Any]]
    severity_score: float


@dataclass(frozen=True)
class ScanResult:
    output_dir: Path
    timestamp: str
    monthly_rows: int
    suspect_series: int
    suspect_transitions: int
    detail_catalog_rows: int
    raw_observation_rows: int
    files: dict[str, str]


def detect_series_anomalies(
    points: Sequence[SeriesPoint],
    thresholds: AnomalyThresholds | None = None,
) -> SeriesAnomaly | None:
    """Return anomaly metadata for one country/drug/currency series if suspicious."""

    thresholds = thresholds or AnomalyThresholds()
    clean_points = sorted(
        [point for point in points if _is_positive_number(point.median_unit_price)],
        key=lambda point: point.period_index,
    )
    if len(clean_points) < 2:
        return None

    prices = [point.median_unit_price for point in clean_points]
    range_ratio = max(prices) / min(prices)
    transitions, max_jump_factor = _detect_transition_jumps(clean_points, thresholds)
    oscillation_score = _oscillation_score(clean_points, thresholds)
    multiple_factors = _detect_multiple_price_levels(prices, thresholds)

    anomaly_types: list[str] = []
    if transitions:
        anomaly_types.append("extreme_jump")
    if range_ratio >= thresholds.range_ratio:
        anomaly_types.append("wide_range")
    if len(clean_points) >= thresholds.min_periods and oscillation_score > 0:
        anomaly_types.append("regular_oscillation")
    if multiple_factors:
        anomaly_types.append("multiple_price_levels")

    if not anomaly_types:
        return None

    severity_score = max([range_ratio, max_jump_factor, *multiple_factors, 1.0])
    return SeriesAnomaly(
        country=clean_points[0].country,
        drug_id=clean_points[0].drug_id,
        currency=clean_points[0].currency,
        anomaly_types=anomaly_types,
        n_periods=len(clean_points),
        first_period=clean_points[0].period,
        last_period=clean_points[-1].period,
        min_median_unit_price=min(prices),
        max_median_unit_price=max(prices),
        median_of_medians=statistics.median(prices),
        range_ratio=range_ratio,
        max_jump_factor=max_jump_factor,
        oscillation_score=oscillation_score,
        multiple_factors=multiple_factors,
        transition_events=transitions,
        severity_score=severity_score,
    )


def scan_warehouse(
    *,
    db_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    countries: Sequence[str] | None = None,
    drug_ids: Sequence[str] | None = None,
    thresholds: AnomalyThresholds | None = None,
    include_detail_catalog: bool = True,
    include_raw_observations: bool = False,
    exclude_unmapped: bool = True,
    exclude_combinations: bool = True,
    timestamp: str | None = None,
) -> ScanResult:
    """Run the full warehouse scan and write CSV artifacts."""

    thresholds = thresholds or AnomalyThresholds()
    db_path = Path(db_path or SETTINGS.bot002_db_path)
    timestamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    root_output_dir = Path(output_dir or SETTINGS.output_dir / "price_anomaly_scans")
    run_dir = root_output_dir / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        monthly_rows = fetch_monthly_series(
            con,
            countries=countries,
            drug_ids=drug_ids,
            exclude_unmapped=exclude_unmapped,
            exclude_combinations=exclude_combinations,
        )
        monthly_path = run_dir / f"unit_price_monthly_all_{timestamp}.csv"
        _write_csv(monthly_path, monthly_rows)

        suspect_rows, transition_rows, suspect_keys = build_suspect_tables(
            monthly_rows,
            thresholds=thresholds,
        )
        suspect_path = run_dir / f"unit_price_suspect_series_{timestamp}.csv"
        transitions_path = run_dir / f"unit_price_suspect_transitions_{timestamp}.csv"
        _write_csv(suspect_path, suspect_rows)
        _write_csv(transitions_path, transition_rows)

        files = {
            "monthly_unit_price": str(monthly_path),
            "suspect_series": str(suspect_path),
            "suspect_transitions": str(transitions_path),
        }
        detail_catalog_rows = 0
        raw_observation_rows = 0
        if include_detail_catalog and suspect_keys:
            catalog_files, detail_catalog_rows = write_suspect_detail_catalogs(
                con,
                run_dir=run_dir,
                timestamp=timestamp,
                suspect_keys=suspect_keys,
            )
            files.update(catalog_files)
        if include_raw_observations and suspect_keys:
            observation_files, raw_observation_rows = write_suspect_observations(
                con,
                run_dir=run_dir,
                timestamp=timestamp,
                suspect_keys=suspect_keys,
            )
            files.update(observation_files)

        manifest_path = run_dir / f"scan_manifest_{timestamp}.json"
        manifest = {
            "timestamp": timestamp,
            "db_path": str(db_path),
            "output_dir": str(run_dir),
            "countries": list(countries or []),
            "drug_ids": list(drug_ids or []),
            "exclude_unmapped": exclude_unmapped,
            "exclude_combinations": exclude_combinations,
            "thresholds": asdict(thresholds),
            "counts": {
                "monthly_rows": len(monthly_rows),
                "suspect_series": len(suspect_rows),
                "suspect_transitions": len(transition_rows),
                "detail_catalog_rows": detail_catalog_rows,
                "raw_observation_rows": raw_observation_rows,
            },
            "files": files,
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        files["manifest"] = str(manifest_path)
        return ScanResult(
            output_dir=run_dir,
            timestamp=timestamp,
            monthly_rows=len(monthly_rows),
            suspect_series=len(suspect_rows),
            suspect_transitions=len(transition_rows),
            detail_catalog_rows=detail_catalog_rows,
            raw_observation_rows=raw_observation_rows,
            files=files,
        )
    finally:
        con.close()


def fetch_monthly_series(
    con: duckdb.DuckDBPyConnection,
    *,
    countries: Sequence[str] | None = None,
    drug_ids: Sequence[str] | None = None,
    exclude_unmapped: bool = True,
    exclude_combinations: bool = True,
) -> list[dict[str, Any]]:
    """Return monthly median comparable-unit-price rows for all selected series."""

    where_parts = [
        "f.Unit_Price_Raw IS NOT NULL",
        "f.Unit_Price_Raw > 0",
        "f.Year IS NOT NULL",
    ]
    params: list[Any] = []
    if exclude_unmapped:
        where_parts.append(f"f.Drug_ID NOT IN ({_placeholders(UNMAPPED_DRUG_IDS)})")
        params.extend(UNMAPPED_DRUG_IDS)
    fact_cols = {row[1] for row in con.execute("PRAGMA table_info('Fact_Pricing')").fetchall()}
    if exclude_combinations and "Is_Combination" in fact_cols:
        where_parts.append(
            "(f.Is_Combination IS NULL OR CAST(f.Is_Combination AS VARCHAR) "
            "IN ('0','N','n','false'))"
        )
    if countries:
        where_parts.append(f"f.Country IN ({_placeholders(countries)})")
        params.extend(countries)
    if drug_ids:
        where_parts.append(f"f.Drug_ID IN ({_placeholders(drug_ids)})")
        params.extend(drug_ids)
    quote_expr = _fact_column_expr(con, "Quote_Unit", "'pack'")
    strategy_expr = _fact_column_expr(
        con,
        "Normalization_Strategy",
        "'price_per_active_content'",
    )
    quote_category_expr = _fact_column_expr(con, "Quote_Category", "''")
    comparable_unit_expr = _fact_column_expr(con, "Comparable_Unit", "''")
    comparable_scope_expr = _fact_column_expr(con, "Comparable_Scope", "''")
    country_pipeline_expr = _fact_column_expr(con, "Country_Pipeline", "''")

    query = f"""
        SELECT
            f.Country,
            f.Drug_ID,
            COALESCE(f.Currency, '') AS Currency,
            d.generic_name_en,
            d.generic_name_cn,
            d.brand_name_global,
            d.manufacturer,
            d.atc_code,
            f.Year,
            COALESCE(f.Month, 1) AS Month,
            printf('%04d-%02d', f.Year, COALESCE(f.Month, 1)) AS period,
            {quote_expr} AS quote_units,
            {strategy_expr} AS normalization_strategies,
            {quote_category_expr} AS quote_categories,
            {comparable_unit_expr} AS comparable_units,
            {comparable_scope_expr} AS comparable_scopes,
            {country_pipeline_expr} AS country_pipelines,
            COALESCE(f.Normalized_Spec_Unit, '') AS spec_units,
            COALESCE(f.Drug_Type, '') AS drug_types,
            COALESCE(f.Dosage_Form_Std, '') AS dosage_forms,
            COALESCE(f.Route_Group, '') AS route_groups,
            MEDIAN(f.Unit_Price_Raw) AS median_unit_price,
            MIN(f.Unit_Price_Raw) AS min_unit_price,
            MAX(f.Unit_Price_Raw) AS max_unit_price,
            AVG(f.Unit_Price_Raw) AS avg_unit_price,
            STDDEV_SAMP(f.Unit_Price_Raw) AS stddev_unit_price,
            COUNT(*) AS row_count,
            COUNT(DISTINCT f.detail_id) AS detail_count,
            SUM(CASE WHEN f.Is_Master_Fallback = 1 THEN 1 ELSE 0 END) AS fallback_row_count,
            MIN(f.Normalized_Spec_Value) AS min_spec_value,
            MAX(f.Normalized_Spec_Value) AS max_spec_value,
            STRING_AGG(DISTINCT COALESCE(f.Match_Type, ''), '|') AS match_types,
            COUNT(DISTINCT COALESCE(f.Normalized_Spec_Unit, '')) AS spec_unit_count,
            COUNT(DISTINCT {quote_expr}) AS quote_unit_count,
            COUNT(DISTINCT {strategy_expr}) AS normalization_strategy_count,
            COUNT(DISTINCT COALESCE(f.Drug_Type, '')) AS drug_type_count,
            COUNT(DISTINCT COALESCE(f.Dosage_Form_Std, '')) AS dosage_form_count,
            COUNT(DISTINCT COALESCE(f.Route_Group, '')) AS route_group_count
        FROM Fact_Pricing f
        JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID
        WHERE {" AND ".join(where_parts)}
        GROUP BY
            f.Country, f.Drug_ID, COALESCE(f.Currency, ''),
            d.generic_name_en, d.generic_name_cn, d.brand_name_global,
            d.manufacturer, d.atc_code, f.Year, COALESCE(f.Month, 1),
            {quote_expr},
            {strategy_expr},
            {quote_category_expr},
            {comparable_unit_expr},
            {comparable_scope_expr},
            {country_pipeline_expr},
            COALESCE(f.Normalized_Spec_Unit, ''), COALESCE(f.Drug_Type, ''),
            COALESCE(f.Dosage_Form_Std, ''), COALESCE(f.Route_Group, '')
        ORDER BY
            f.Country, f.Drug_ID, COALESCE(f.Currency, ''),
            quote_units,
            normalization_strategies,
            quote_categories,
            comparable_units,
            comparable_scopes,
            country_pipelines,
            spec_units, drug_types,
            dosage_forms, route_groups,
            f.Year, COALESCE(f.Month, 1)
    """
    rows = con.execute(query, params).fetchall()
    columns = [column[0] for column in con.description]
    return [_sanitize_row(dict(zip(columns, row))) for row in rows]


def _fact_column_expr(con: duckdb.DuckDBPyConnection, column: str, fallback_sql: str) -> str:
    cols = {row[1] for row in con.execute("PRAGMA table_info('Fact_Pricing')").fetchall()}
    if column in cols:
        return f"COALESCE(f.{column}, {fallback_sql})"
    return fallback_sql


def build_suspect_tables(
    monthly_rows: Sequence[dict[str, Any]],
    *,
    thresholds: AnomalyThresholds | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[tuple[str, str]]]:
    thresholds = thresholds or AnomalyThresholds()
    grouped: dict[tuple[str, str, str], list[SeriesPoint]] = defaultdict(list)
    for row in monthly_rows:
        point = _point_from_monthly_row(row)
        grouped[(point.country, point.drug_id, point.currency, _series_basis(row))].append(point)

    suspect_rows: list[dict[str, Any]] = []
    transition_rows: list[dict[str, Any]] = []
    suspect_keys: set[tuple[str, str]] = set()

    for key, points in grouped.items():
        anomaly = detect_series_anomalies(points, thresholds)
        if anomaly is None:
            continue
        suspect_keys.add((key[0], key[1]))
        sorted_points = sorted(points, key=lambda point: point.period_index)
        suspect_rows.append(_build_suspect_row(anomaly, sorted_points))
        for event in anomaly.transition_events:
            transition_rows.append(_build_transition_row(anomaly, sorted_points[0], event))

    suspect_rows.sort(key=lambda row: (-row["severity_score"], row["Country"], row["Drug_ID"]))
    transition_rows.sort(key=lambda row: (-row["jump_factor"], row["Country"], row["Drug_ID"]))
    return suspect_rows, transition_rows, suspect_keys


def write_suspect_observations(
    con: duckdb.DuckDBPyConnection,
    *,
    run_dir: Path,
    timestamp: str,
    suspect_keys: set[tuple[str, str]],
) -> tuple[dict[str, str], int]:
    keys_by_country: dict[str, list[str]] = defaultdict(list)
    for country, drug_id in sorted(suspect_keys):
        keys_by_country[country].append(drug_id)

    files: dict[str, str] = {}
    total_rows = 0
    for country, drug_ids in keys_by_country.items():
        output_path = run_dir / f"unit_price_suspect_observations_{country}_{timestamp}.csv"
        rows_written = _write_country_observations(con, output_path, country, drug_ids)
        if rows_written:
            files[f"suspect_observations_{country}"] = str(output_path)
            total_rows += rows_written
    return files, total_rows


def write_suspect_detail_catalogs(
    con: duckdb.DuckDBPyConnection,
    *,
    run_dir: Path,
    timestamp: str,
    suspect_keys: set[tuple[str, str]],
) -> tuple[dict[str, str], int]:
    keys_by_country: dict[str, list[str]] = defaultdict(list)
    for country, drug_id in sorted(suspect_keys):
        keys_by_country[country].append(drug_id)

    files: dict[str, str] = {}
    total_rows = 0
    for country, drug_ids in keys_by_country.items():
        output_path = run_dir / f"unit_price_suspect_detail_catalog_{country}_{timestamp}.csv"
        rows_written = _write_country_detail_catalog(con, output_path, country, drug_ids)
        if rows_written:
            files[f"suspect_detail_catalog_{country}"] = str(output_path)
            total_rows += rows_written
    return files, total_rows


def _detect_transition_jumps(
    points: Sequence[SeriesPoint],
    thresholds: AnomalyThresholds,
) -> tuple[list[dict[str, Any]], float]:
    events: list[dict[str, Any]] = []
    max_jump_factor = 1.0
    for previous, current in zip(points, points[1:]):
        ratio = current.median_unit_price / previous.median_unit_price
        jump_factor = max(ratio, 1.0 / ratio)
        max_jump_factor = max(max_jump_factor, jump_factor)
        if jump_factor < thresholds.jump_factor:
            continue
        events.append(
            {
                "from_period": previous.period,
                "to_period": current.period,
                "from_median_unit_price": previous.median_unit_price,
                "to_median_unit_price": current.median_unit_price,
                "ratio_to_previous": ratio,
                "jump_factor": jump_factor,
                "direction": "up" if ratio > 1 else "down",
            }
        )
    return events, max_jump_factor


def _oscillation_score(points: Sequence[SeriesPoint], thresholds: AnomalyThresholds) -> float:
    signs: list[int] = []
    factors: list[float] = []
    for previous, current in zip(points, points[1:]):
        ratio = current.median_unit_price / previous.median_unit_price
        factor = max(ratio, 1.0 / ratio)
        if factor < thresholds.oscillation_min_factor:
            continue
        signs.append(1 if ratio > 1 else -1)
        factors.append(factor)

    if len(signs) < thresholds.oscillation_min_changes:
        return 0.0
    alternations = sum(1 for left, right in zip(signs, signs[1:]) if left != right)
    alternation_share = alternations / (len(signs) - 1)
    if alternation_share < thresholds.oscillation_alternation_share:
        return 0.0
    return alternation_share * statistics.median(factors)


def _detect_multiple_price_levels(
    prices: Sequence[float],
    thresholds: AnomalyThresholds,
) -> list[float]:
    levels = _cluster_price_levels(prices, tolerance=thresholds.multiple_tolerance)
    if len(levels) < 2:
        return []

    factors: set[float] = set()
    sorted_levels = sorted(level for level, _count in levels)
    for index, lower in enumerate(sorted_levels):
        for higher in sorted_levels[index + 1 :]:
            ratio = higher / lower
            for simple in SIMPLE_MULTIPLES:
                if abs(ratio - simple) / simple <= thresholds.multiple_tolerance:
                    factors.add(simple)
    return sorted(factors)


def _cluster_price_levels(prices: Sequence[float], *, tolerance: float) -> list[tuple[float, int]]:
    clusters: list[list[float]] = []
    for price in sorted(prices):
        if not clusters:
            clusters.append([price])
            continue
        representative = statistics.mean(clusters[-1])
        if abs(price - representative) / representative <= tolerance:
            clusters[-1].append(price)
        else:
            clusters.append([price])
    return [(statistics.median(cluster), len(cluster)) for cluster in clusters]


def _point_from_monthly_row(row: dict[str, Any]) -> SeriesPoint:
    return SeriesPoint(
        country=str(row["Country"]),
        drug_id=str(row["Drug_ID"]),
        currency=str(row.get("Currency") or ""),
        year=int(row["Year"]),
        month=int(row["Month"] or 1),
        median_unit_price=float(row["median_unit_price"]),
        min_unit_price=_optional_float(row.get("min_unit_price")),
        max_unit_price=_optional_float(row.get("max_unit_price")),
        avg_unit_price=_optional_float(row.get("avg_unit_price")),
        row_count=int(row.get("row_count") or 0),
        detail_count=int(row.get("detail_count") or 0),
        metadata=row,
    )


def _series_basis(row: dict[str, Any]) -> str:
    return "|".join(
        str(row.get(key) or "")
        for key in (
            "quote_units",
            "normalization_strategies",
            "quote_categories",
            "comparable_units",
            "comparable_scopes",
            "country_pipelines",
            "spec_units",
            "drug_types",
            "dosage_forms",
            "route_groups",
        )
    )


def _build_suspect_row(anomaly: SeriesAnomaly, points: Sequence[SeriesPoint]) -> dict[str, Any]:
    first = points[0].metadata
    return {
        "Country": anomaly.country,
        "Drug_ID": anomaly.drug_id,
        "Currency": anomaly.currency,
        "generic_name_en": first.get("generic_name_en"),
        "generic_name_cn": first.get("generic_name_cn"),
        "brand_name_global": first.get("brand_name_global"),
        "manufacturer": first.get("manufacturer"),
        "atc_code": first.get("atc_code"),
        "anomaly_types": "|".join(anomaly.anomaly_types),
        "severity_score": _round_float(anomaly.severity_score),
        "n_periods": anomaly.n_periods,
        "first_period": anomaly.first_period,
        "last_period": anomaly.last_period,
        "row_count_total": sum(point.row_count for point in points),
        "max_detail_count_month": max(point.detail_count for point in points),
        "min_median_unit_price": _round_float(anomaly.min_median_unit_price),
        "max_median_unit_price": _round_float(anomaly.max_median_unit_price),
        "median_of_medians": _round_float(anomaly.median_of_medians),
        "range_ratio": _round_float(anomaly.range_ratio),
        "max_jump_factor": _round_float(anomaly.max_jump_factor),
        "oscillation_score": _round_float(anomaly.oscillation_score),
        "multiple_factors": "|".join(_format_float(factor) for factor in anomaly.multiple_factors),
        "spec_units": _merge_pipe_metadata(points, "spec_units"),
        "quote_units": _merge_pipe_metadata(points, "quote_units"),
        "normalization_strategies": _merge_pipe_metadata(points, "normalization_strategies"),
        "quote_categories": _merge_pipe_metadata(points, "quote_categories"),
        "comparable_units": _merge_pipe_metadata(points, "comparable_units"),
        "comparable_scopes": _merge_pipe_metadata(points, "comparable_scopes"),
        "country_pipelines": _merge_pipe_metadata(points, "country_pipelines"),
        "min_spec_value": _round_float(_min_metadata(points, "min_spec_value")),
        "max_spec_value": _round_float(_max_metadata(points, "max_spec_value")),
        "fallback_row_count": sum(
            int(point.metadata.get("fallback_row_count") or 0) for point in points
        ),
        "match_types": _merge_pipe_metadata(points, "match_types"),
        "drug_types": _merge_pipe_metadata(points, "drug_types"),
        "dosage_forms": _merge_pipe_metadata(points, "dosage_forms"),
        "route_groups": _merge_pipe_metadata(points, "route_groups"),
        "series_values": ";".join(
            f"{point.period}={_format_float(point.median_unit_price)}" for point in points
        ),
    }


def _build_transition_row(
    anomaly: SeriesAnomaly,
    first_point: SeriesPoint,
    event: dict[str, Any],
) -> dict[str, Any]:
    metadata = first_point.metadata
    return {
        "Country": anomaly.country,
        "Drug_ID": anomaly.drug_id,
        "Currency": anomaly.currency,
        "generic_name_en": metadata.get("generic_name_en"),
        "brand_name_global": metadata.get("brand_name_global"),
        "anomaly_types": "|".join(anomaly.anomaly_types),
        "from_period": event["from_period"],
        "to_period": event["to_period"],
        "from_median_unit_price": _round_float(event["from_median_unit_price"]),
        "to_median_unit_price": _round_float(event["to_median_unit_price"]),
        "ratio_to_previous": _round_float(event["ratio_to_previous"]),
        "jump_factor": _round_float(event["jump_factor"]),
        "direction": event["direction"],
    }


def _write_country_observations(
    con: duckdb.DuckDBPyConnection,
    output_path: Path,
    country: str,
    drug_ids: Sequence[str],
) -> int:
    detail_info = COUNTRY_BRAND_COL.get(country)
    detail_table = detail_info[0] if detail_info else None
    fact_cols = _table_columns(con, "Fact_Pricing")
    drug_cols = [col for col in _table_columns(con, "Dim_Drug") if col not in {"Drug_ID"}]
    select_parts = [f'f."{col}" AS "{col}"' for col in fact_cols]
    select_parts.extend(f'd."{col}" AS "drug__{col}"' for col in drug_cols)
    join_sql = "JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID"
    if detail_table:
        detail_cols = _table_columns(con, detail_table)
        select_parts.extend(f'detail."{col}" AS "detail__{col}"' for col in detail_cols)
        join_sql += f" LEFT JOIN {detail_table} detail ON f.detail_id = detail.detail_id"

    rows_written = 0
    writer: csv.DictWriter[str] | None = None
    handle = output_path.open("w", encoding="utf-8-sig", newline="")
    try:
        for chunk in _chunks(sorted(set(drug_ids)), 400):
            params = [country, *chunk]
            query = f"""
                SELECT {", ".join(select_parts)}
                FROM Fact_Pricing f
                {join_sql}
                WHERE f.Country = ?
                  AND f.Drug_ID IN ({_placeholders(chunk)})
                  AND f.Unit_Price_Raw IS NOT NULL
                  AND f.Unit_Price_Raw > 0
                ORDER BY f.Drug_ID, f.Year, f.Month, f.detail_id
            """
            rows = con.execute(query, params).fetchall()
            columns = [column[0] for column in con.description]
            if writer is None:
                writer = csv.DictWriter(handle, fieldnames=columns)
                writer.writeheader()
            for row in rows:
                writer.writerow(_sanitize_row(dict(zip(columns, row))))
            rows_written += len(rows)
    finally:
        handle.close()

    if rows_written == 0:
        output_path.unlink(missing_ok=True)
    return rows_written


def _write_country_detail_catalog(
    con: duckdb.DuckDBPyConnection,
    output_path: Path,
    country: str,
    drug_ids: Sequence[str],
) -> int:
    detail_info = COUNTRY_BRAND_COL.get(country)
    detail_table = detail_info[0] if detail_info else None
    quote_expr = _fact_column_expr(con, "Quote_Unit", "'pack'")
    strategy_expr = _fact_column_expr(
        con,
        "Normalization_Strategy",
        "'price_per_active_content'",
    )
    quote_category_expr = _fact_column_expr(con, "Quote_Category", "''")
    comparable_unit_expr = _fact_column_expr(con, "Comparable_Unit", "''")
    comparable_scope_expr = _fact_column_expr(con, "Comparable_Scope", "''")
    country_pipeline_expr = _fact_column_expr(con, "Country_Pipeline", "''")
    pricing_evidence_expr = _fact_column_expr(con, "Pricing_Evidence", "''")
    resolver_evidence_expr = _fact_column_expr(con, "Resolver_Evidence", "''")
    resolver_block_expr = _fact_column_expr(con, "Resolver_Block_Reason", "''")
    drug_cols = [col for col in _table_columns(con, "Dim_Drug") if col not in {"Drug_ID"}]
    select_parts = [
        'f.Country AS "Country"',
        'f.Drug_ID AS "Drug_ID"',
        'f.detail_id AS "detail_id"',
        "COUNT(*) AS fact_row_count",
        "MIN(printf('%04d-%02d', f.Year, COALESCE(f.Month, 1))) AS first_period",
        "MAX(printf('%04d-%02d', f.Year, COALESCE(f.Month, 1))) AS last_period",
        "MIN(f.Unit_Price_Raw) AS min_unit_price_raw",
        "MEDIAN(f.Unit_Price_Raw) AS median_unit_price_raw",
        "MAX(f.Unit_Price_Raw) AS max_unit_price_raw",
        "MIN(f.Price_Raw) AS min_price_raw",
        "MEDIAN(f.Price_Raw) AS median_price_raw",
        "MAX(f.Price_Raw) AS max_price_raw",
        "MIN(f.Normalized_Spec_Value) AS min_normalized_spec_value",
        "MEDIAN(f.Normalized_Spec_Value) AS median_normalized_spec_value",
        "MAX(f.Normalized_Spec_Value) AS max_normalized_spec_value",
        "STRING_AGG(DISTINCT COALESCE(f.Currency, ''), '|') AS currencies",
        f"STRING_AGG(DISTINCT {quote_expr}, '|') AS quote_units",
        f"STRING_AGG(DISTINCT {strategy_expr}, '|') AS normalization_strategies",
        f"STRING_AGG(DISTINCT {quote_category_expr}, '|') AS quote_categories",
        f"STRING_AGG(DISTINCT {comparable_unit_expr}, '|') AS comparable_units",
        f"STRING_AGG(DISTINCT {comparable_scope_expr}, '|') AS comparable_scopes",
        f"STRING_AGG(DISTINCT {country_pipeline_expr}, '|') AS country_pipelines",
        f"STRING_AGG(DISTINCT {pricing_evidence_expr}, '|') AS pricing_evidence",
        f"STRING_AGG(DISTINCT {resolver_evidence_expr}, '|') AS resolver_evidence",
        f"STRING_AGG(DISTINCT {resolver_block_expr}, '|') AS resolver_block_reasons",
        "STRING_AGG(DISTINCT COALESCE(f.Normalized_Spec_Unit, ''), '|') AS spec_units",
        "STRING_AGG(DISTINCT COALESCE(f.Match_Type, ''), '|') AS match_types",
        "STRING_AGG(DISTINCT COALESCE(f.Drug_Type, ''), '|') AS drug_types",
        "STRING_AGG(DISTINCT COALESCE(f.Dosage_Form_Std, ''), '|') AS dosage_forms",
        "STRING_AGG(DISTINCT COALESCE(f.Route_Group, ''), '|') AS route_groups",
        "SUM(CASE WHEN f.Is_Master_Fallback = 1 THEN 1 ELSE 0 END) AS fallback_row_count",
    ]
    group_parts = ["f.Country", "f.Drug_ID", "f.detail_id"]
    select_parts.extend(f'd."{col}" AS "drug__{col}"' for col in drug_cols)
    group_parts.extend(f'd."{col}"' for col in drug_cols)

    join_sql = "JOIN Dim_Drug d ON f.Drug_ID = d.Drug_ID"
    if detail_table:
        detail_cols = _table_columns(con, detail_table)
        select_parts.extend(f'detail."{col}" AS "detail__{col}"' for col in detail_cols)
        group_parts.extend(f'detail."{col}"' for col in detail_cols)
        join_sql += f" LEFT JOIN {detail_table} detail ON f.detail_id = detail.detail_id"

    rows_written = 0
    writer: csv.DictWriter[str] | None = None
    handle = output_path.open("w", encoding="utf-8-sig", newline="")
    try:
        for chunk in _chunks(sorted(set(drug_ids)), 400):
            params = [country, *chunk]
            query = f"""
                SELECT {", ".join(select_parts)}
                FROM Fact_Pricing f
                {join_sql}
                WHERE f.Country = ?
                  AND f.Drug_ID IN ({_placeholders(chunk)})
                  AND f.Unit_Price_Raw IS NOT NULL
                  AND f.Unit_Price_Raw > 0
                GROUP BY {", ".join(group_parts)}
                ORDER BY f.Drug_ID, f.detail_id
            """
            rows = con.execute(query, params).fetchall()
            columns = [column[0] for column in con.description]
            if writer is None:
                writer = csv.DictWriter(handle, fieldnames=columns)
                writer.writeheader()
            for row in rows:
                writer.writerow(_sanitize_row(dict(zip(columns, row))))
            rows_written += len(rows)
    finally:
        handle.close()

    if rows_written == 0:
        output_path.unlink(missing_ok=True)
    return rows_written


def _write_csv(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if fieldnames:
            writer.writeheader()
            writer.writerows(rows)


def _table_columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    return [row[1] for row in con.execute(f"PRAGMA table_info('{table}')").fetchall()]


def _chunks(values: Sequence[str], size: int) -> Iterable[Sequence[str]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def _placeholders(values: Sequence[Any]) -> str:
    return ",".join(["?"] * len(values))


def _is_positive_number(value: Any) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and number > 0


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def _round_float(value: Any) -> float | None:
    if value is None:
        return None
    return round(float(value), 8)


def _format_float(value: float) -> str:
    return f"{value:.8g}"


def _sanitize_row(row: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for key, value in row.items():
        if value is None:
            sanitized[key] = ""
        elif isinstance(value, float):
            sanitized[key] = _round_float(value)
        else:
            sanitized[key] = value
    return sanitized


def _merge_pipe_metadata(points: Sequence[SeriesPoint], key: str) -> str:
    values: set[str] = set()
    for point in points:
        raw_value = str(point.metadata.get(key) or "")
        values.update(part for part in raw_value.split("|") if part)
    return "|".join(sorted(values))


def _min_metadata(points: Sequence[SeriesPoint], key: str) -> float | None:
    values = [
        float(point.metadata[key]) for point in points if point.metadata.get(key) not in (None, "")
    ]
    return min(values) if values else None


def _max_metadata(points: Sequence[SeriesPoint], key: str) -> float | None:
    values = [
        float(point.metadata[key]) for point in points if point.metadata.get(key) not in (None, "")
    ]
    return max(values) if values else None


def _parse_csv_arg(values: Sequence[str] | None) -> list[str]:
    parsed: list[str] = []
    for value in values or []:
        parsed.extend(part.strip() for part in value.split(",") if part.strip())
    return parsed


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scan BOT003 comparable unit prices for suspicious country/drug series."
    )
    parser.add_argument("--db-path", default=SETTINGS.bot002_db_path)
    parser.add_argument("--output-dir", default=str(SETTINGS.output_dir / "price_anomaly_scans"))
    parser.add_argument("--countries", nargs="*", help="Country codes, comma-separated or spaced.")
    parser.add_argument("--drug-ids", nargs="*", help="Drug_ID values, comma-separated or spaced.")
    parser.add_argument(
        "--skip-detail-catalog",
        action="store_true",
        help="Skip compact source-detail catalog files for suspect country/drug pairs.",
    )
    parser.add_argument(
        "--include-raw-observations",
        action="store_true",
        help="Also export every raw Fact_Pricing row for suspect country/drug pairs.",
    )
    parser.add_argument(
        "--include-unmapped",
        action="store_true",
        help="Include pseudo Drug_ID groups such as UNMAPPED for resolver diagnostics.",
    )
    parser.add_argument(
        "--include-combinations",
        action="store_true",
        help="Include combination products that are not comparable on a single active-content denominator.",
    )
    parser.add_argument(
        "--skip-observations",
        action="store_true",
        help="Compatibility alias: skip detail catalog and raw observation exports.",
    )
    parser.add_argument("--jump-factor", type=float, default=AnomalyThresholds.jump_factor)
    parser.add_argument("--range-ratio", type=float, default=AnomalyThresholds.range_ratio)
    parser.add_argument(
        "--oscillation-min-factor",
        type=float,
        default=AnomalyThresholds.oscillation_min_factor,
    )
    parser.add_argument("--min-periods", type=int, default=AnomalyThresholds.min_periods)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    thresholds = AnomalyThresholds(
        jump_factor=args.jump_factor,
        range_ratio=args.range_ratio,
        oscillation_min_factor=args.oscillation_min_factor,
        min_periods=args.min_periods,
    )
    result = scan_warehouse(
        db_path=args.db_path,
        output_dir=args.output_dir,
        countries=_parse_csv_arg(args.countries),
        drug_ids=_parse_csv_arg(args.drug_ids),
        thresholds=thresholds,
        include_detail_catalog=not (args.skip_detail_catalog or args.skip_observations),
        include_raw_observations=args.include_raw_observations and not args.skip_observations,
        exclude_unmapped=not args.include_unmapped,
        exclude_combinations=not args.include_combinations,
    )
    print(json.dumps(asdict(result), ensure_ascii=False, indent=2, default=str))
    return 0
