# Dashboard HTTP API (39 endpoints)

Endpoints live under `http://<host>:<port>/api/*`. Defaults: host `127.0.0.1`, port `5001` (override via `BOT003_DASHBOARD_HOST` / `BOT003_DASHBOARD_PORT`). Responses are JSON. Most endpoints are `GET`; `POST /api/pipeline/trigger` and `POST /api/export/cross-country` are the two write/action endpoints.

Blueprints live under `src/bot003/dashboard/routes/`:

| Blueprint | File | Endpoint count |
|---|---|---|
| `health` | `routes/health.py` | 1 |
| `drugs` | `routes/drugs.py` | 5 |
| `pricing` | `routes/pricing.py` | 9 |
| `compare` | `routes/compare.py` | 18 |
| `map` | `routes/map.py` | 1 |
| `archive` | `routes/archive.py` | 5 |
| **Total** |  | **39** |

## Security features

- **CORS allowlist.** `Flask-CORS` is initialised with `origins=SETTINGS.cors_origins`, which parses `BOT003_CORS_ORIGINS` (comma-separated). No wildcard; if unset, no `Access-Control-Allow-Origin` header is emitted.
- **Security headers on every response** (installed by `@app.after_request` in `dashboard/app.py`):
  - `Content-Security-Policy: default-src 'self'`
  - `X-Frame-Options: DENY`
  - `X-Content-Type-Options: nosniff`
- **Pydantic v2 input validation.** Every endpoint that takes query-string params defines a `BaseModel`; constructor failure returns **HTTP 422** with `{"error": [<pydantic errors>]}` via `_util.validation_error_response`.
- **Generic 500 on internal failure.** All route handlers wrap DB access in a `try/except` that returns `{"status": "error", "message": "internal error"}` with HTTP 500 — no exception message, no DB path, no stack trace leaks to the client.
- **Parameterised SQL everywhere.** User input is never f-stringed into SQL; where table/column names vary with input (e.g. `Detail_<COUNTRY>`, pivot dimensions) the values are checked against whitelists (`COUNTRY_BRAND_COL`, `PIVOT_DIMENSIONS`, `PIVOT_METRICS`) before use.
- **DB connection is read-only.** Every handler opens a fresh `duckdb.connect(..., read_only=True)` and closes in `finally`.

---

## health (1 endpoint)

### `GET /api/health`

DB connectivity probe. When `BOT003_EXPOSE_DB_METRICS=true` (default) it additionally returns row counts.

**Request:** no params

**Response (200):**
```json
{
  "status": "healthy",
  "metrics": {
    "fact_records": 10062769,
    "unique_drugs": 5690
  }
}
```

On DB failure returns 500 with `{"status": "error", "message": "internal error"}`.

---

## drugs (5 endpoints)

### `GET /api/search` — fuzzy two-phase drug search

- **Model:** `SearchParams { q: str(<=200) }`
- Phase 1 searches `Dim_Drug`; phase 2 chains into the six `Detail_*` tables with product/brand columns defined in `DETAIL_SEARCH_COLS` when phase 1 yields fewer than 10 hits.
- **Example:** `/api/search?q=digoxin`
- **Returns:** array of `{drug_id, generic_name_en, generic_name_cn, brand_name_global, atc_code, match_source, match_detail}`. Returns `[]` if `q.length < 2`.

### `GET /api/drug/<drug_id>` — drug metadata + per-country record counts

- **Path param:** `drug_id` (inline length check; 422 if >80 chars).
- **Example:** `/api/drug/DRUG0001`
- **Returns:** `{drug_id, generic_name_en, generic_name_cn, brand_name_global, atc_code, ddd, ddd_uom, manufacturer, country_counts: {<Country>: <count>}}` or 404 if unknown.

### `GET /api/metrics/absolute_timeline` — monthly median price timeline for one drug+country

- **Model:** `TimelineParams { drug_id: str(1..80), country: str(1..10) }`
- **Example:** `/api/metrics/absolute_timeline?drug_id=DRUG0001&country=CN`
- **Returns:** `{drug_id, country, price_metric: "Price_Per_DDD", series_basis, data: [{Year, Month, median_price, record_count, series_key, series_label, Normalized_Spec_Value, Normalized_Spec_Unit, Dosage_Form_Std, Route_Group, Comparable_Unit, Quote_Unit, Normalization_Strategy, Quote_Category}, ...]}`.
- **Semantics:** `median_price` is the median DDD-standardized price (`Price_Per_DDD`) for one comparable series. Series are split by strength/spec, dosage form, route, comparable unit, quote unit, normalization strategy, and quote category so oral tablets and injections are not merged into one line.

### `GET /api/atc_class` — drugs matching an ATC prefix

- **Model:** `AtcClassParams { prefix: str(3..20) }`
- **Example:** `/api/atc_class?prefix=C01A`
- **Returns:** `{prefix, count, drugs: [{Drug_ID, generic_name_en, generic_name_cn, atc_code, brand_name_global}, ...]}` (limit 50).

### `GET /api/class_comparison` — multi-drug × multi-country median price matrix

- **Model:** `ClassComparisonParams { drug: list[str] (1..15), year: int(1990..2100, default 2024) }` (consumes repeated `drug=` query params via `request.args.getlist`).
- **Example:** `/api/class_comparison?drug=DRUG0001&drug=DRUG0002&year=2024`
- **Returns:** `{year, rows: [{Drug_ID, generic_name_en, Country, Currency, median_price, record_count, min_price, max_price}, ...], available_years, currency_map, drug_count, country_count}`.

---

## pricing (9 endpoints)

### `GET /api/last_updated` — synthetic timestamp for frontend cache invalidation

- **Model:** none
- **Returns:** `{timestamp: "YYYY-MM-DD HH:MM"}`. Current time (legacy backend used to read a marker file; now a no-op).

### `GET /api/fx_rates` — all PBoC FX rates

- **Model:** none
- **Returns:** dictionary of rates as produced by `FXConverter.get_all_rates_for_api()`. Source CSV default: `<BOT001>/data/WASHED_DATA/003_PR.csv`, override via `BOT003_FX_CSV`.

### `GET /api/ppp_factors` — all World Bank PPP factors

- **Model:** none
- **Returns:** dictionary of factors as produced by `PPPAdjuster.get_all_factors_for_api()`. Source CSV default: `<BOT001>/data/WASHED_DATA/003_PPP.csv`, override via `BOT003_PPP_CSV`.

### `GET /api/filters` — cascading filter options for cross-country module

- **Model:** none formal; inline optional `drug` + repeated `country` from the query string.
- **Example:** `/api/filters?drug=DRUG0001&country=CN&country=US`
- **Returns:** `{drugs, countries, provinces, indications: [], brands, dosage_forms, route_groups: [], drug_types, country_labels}`. `indications` and `route_groups` are always empty (legacy holdovers kept for frontend compatibility).

### `GET /api/count` — pre-query record count

- **Model:** none formal. Consumes the shared `_build_where()` inputs: `drug`, repeated `country`, repeated `brand`, `spec_unit`, `dosage_form`, repeated `drug_type`, `is_liquid` (`"0"`/`"1"`), `analyze_combo` (`"true"`).
- **Returns:** `{count: <int>}`.

### `GET /api/pricing` — paginated pricing data grouped by country

- **Model:** `PagingParams { page: int(1..10000, default 1), per_page: int(1..500, default 30) }` for pagination; all filter knobs from `_build_where` + `opt` (repeated, e.g. `it_exf`, `uk_paf`) + repeated `province`.
- **Example:** `/api/pricing?drug=DRUG0001&country=CN&country=US&page=1&per_page=30`
- **Returns:** object keyed by country code → `{total, page, per_page, pages, label, rows: [...]}`. Each row is the merged `Fact_Pricing` + `Dim_Drug` + `Detail_<COUNTRY>` projection, NaN-sanitised.

### `GET /api/chart` — aggregated time-series for the cross-country chart

- **Model:** none formal. Consumes the same `_build_where` knobs + `opt` (`it_exf`, `uk_paf`), repeated `province`, `split_by_drug_type` (`"true"`).
- **Returns:** `{series: {<country-or-country+type>: [{period, median, p25, p75, min, max, count}, ...]}, currency_map, country_labels}`.

### `GET /api/cn_average` — CN province-averaged pricing time series

- **Model:** none formal. Consumes `drug`, repeated `brand`, repeated `province`, `analyze_combo`, repeated `drug_type`.
- **Returns:** `{series: [{period, median, p25, p75, min, max, count}, ...], currency}`.

### `POST /api/export/cross-country` — write the current comparator slice to XLSX

- **Model:** JSON body validated against `CrossCountryExportPayload` (see `src/bot003/dashboard/cross_country_export.py`). Includes `drugId`, `countries`, `brands`, `drugTypes`, `provinces`, `fxMode` (`raw|historical|latest|ppp`), `targetCurrency`, `itExf`, `ukPaf`, `analyzeCombo`, `splitByDrugType`, `showCnAvg`, `priceKindFilters`, `specUnit`, `dosageForm`, `routeGroup`, `quoteUnit`, `normalizationStrategy`. `drugId` is required (422 otherwise).
- **Side effect:** writes an XLSX file under `SETTINGS.evidence_export_dir` (default `./output/evidence_exports`, override via `BOT003_EVIDENCE_EXPORT_DIR`).
- **Returns:** `{status, file_name, file_path, exported_at, rows_exported, sheet_names}`.

---

## compare (18 endpoints)

### `GET /api/country/<country>/detail`

- **Path:** `country` (validated against `VALID_COUNTRIES = set(COUNTRY_BRAND_COL.keys())`, 400 if unknown).
- **Model:** `CountryDetailParams { drug_id: str(1..80), year: int(1990..2100, default 2024), limit: int(1..1000, default 200) }`
- **Example:** `/api/country/CN/detail?drug_id=DRUG0001&year=2024`
- **Returns:** `{drug_id, country, year, count, data: [...]}`. The data rows include core `Fact_Pricing` columns plus all non-`detail_id` columns of `Detail_<COUNTRY>` (column list discovered via `information_schema.columns`).

### Country summary endpoints (10)

Ten per-country summaries, each with `SummaryParams { drug_id: str(1..80), year: int(1990..2100, default 2024) }`. They all wrap country-specific SQL against `Detail_<COUNTRY>` joined against `Fact_Pricing`, and return a structured dict describing that country's pricing idiosyncrasies.

| Endpoint | Summary shape (top-level keys) |
|---|---|
| `GET /api/country/UK/tariff_summary` | `drug_id, year, categories` (Drug Tariff A/C/M medians + PAF-adjusted) |
| `GET /api/country/CN/summary` | `drug_id, year, stats, formations` (active/inactive + colour warnings + YoY + formation types) |
| `GET /api/country/DE/summary` | `drug_id, year, waterfall, levels` (pharmacy price waterfall + DE reimbursement levels) |
| `GET /api/country/IT/summary` | `drug_id, year, stats, price_types` (Ex-Factory vs Public markup, transparency-list count) |
| `GET /api/country/FR/summary` | `drug_id, year, total_records, total_boxes, rates` (reimbursement rates + effective %) |
| `GET /api/country/AU/summary` | `drug_id, year, supply_chain, programs` (PBS four-step supply-chain margin chain) |
| `GET /api/country/JP/summary` | `drug_id, year, stats, classes` (先発/準先発/後発 gap %) |
| `GET /api/country/KR/summary` | `drug_id, year, stats, specs` (weighted-average price concentration) |
| `GET /api/country/TW/summary` | `drug_id, year, stats, classifications, dosage_forms` (NHI reimbursement price + supplier/manufacturer count) |
| `GET /api/country/US/summary` | `drug_id, year, stats, hcpcs_codes` (CMS payment limits by HCPCS code) |

### `GET /api/country/CA_BC/summary`

- **Model:** `SummaryParams` (soft-validated — falls back to defaults on validation error for frontend compatibility; never 422s).
- Returns a sentinel empty payload since `CA_BC` was dropped in the V3 warehouse.

### `GET /api/pivot/dimensions` — available pivot dimensions + metrics

- **Model:** none
- **Returns:** `{dimensions: {Country: {label, values: [...]}, Drug_Type: {...}, dosage_form_std: {...}, Year: {...}, Normalized_Spec_Unit: {...}}, metrics: {count, avg_price, avg_ddd}, country_labels}`. Dimension and metric keys are whitelisted (`PIVOT_DIMENSIONS`, `PIVOT_METRICS`).

### `GET /api/pivot` — 2D pivot aggregation

- **Model:** `PivotParams { row_dim: str (default "Country"), col_dim: str (default "Drug_Type"), metric: str (default "count"), countries?: str (comma-separated), year?: int(1990..2100) }`
- Whitelists: `row_dim`/`col_dim` must be keys of `PIVOT_DIMENSIONS`; `metric` must be a key of `PIVOT_METRICS`. Non-whitelisted values return 400.
- **Example:** `/api/pivot?row_dim=Country&col_dim=Drug_Type&metric=avg_price&year=2024`
- **Returns:** `{row_dim, col_dim, metric, metric_label, rows, columns, matrix, total, country_labels}`.

### `GET /api/explorer/schema` — joined Fact+Detail schema for one country

- **Model:** `ExplorerSchemaParams { country: str(1..10) }`
- **Example:** `/api/explorer/schema?country=CN`
- **Returns:** `{country, country_label, fact_columns, detail_columns, total_rows, available_countries}`.

### `GET /api/explorer/browse` — paginated single-country row browser

- **Model:** `ExplorerBrowseParams { country: str(1..10), page: int(0..100000, default 0), page_size: int(1..200, default 50), sort_col: str(<=80, default "Unit_Price_Raw"), sort_dir: str (default "desc"), search?: str(<=200), drug_type?: str(<=40), dosage_form?: str(<=80), year?: int(1990..2100) }`
- `sort_col` is validated against a whitelist (core `Fact_Pricing` columns + all `Detail_<COUNTRY>` columns); `sort_dir` must be `asc` or `desc`.
- **Returns:** `{country, page, page_size, total_filtered, total_pages, sort_col, sort_dir, data: [...]}`.

### `GET /api/explorer/aggregate` — aggregate single-country data by a Fact_Pricing dimension

- **Model:** `ExplorerAggregateParams { country: str(1..10), group_by: str (default "Drug_Type"), metric: str (default "count"), year?: int(1990..2100) }`
- `group_by` whitelisted to `{Drug_Type, Dosage_Form_Std, Year, Normalized_Spec_Unit}`; `metric` whitelisted to `{count, avg_price, avg_ddd}`.
- **Returns:** `{country, group_by, metric, total, items: [{label, value}, ...]}`.

### `GET /api/explorer/timeseries_3d` — per-(Drug_ID, Year) comparable price grid for the 3D surface chart

- **Model:** `ExplorerTimeseries3DParams { country: str(1..10), search?: str(<=200), drug_type?: str(<=40), year?: int(1990..2100), limit?: int(0..200) }`
- Collapses multi-spec rows via `AVG(Price_Per_DDD)`, falling back to `AVG(Unit_Price_Raw)` when DDD is fully NULL in the slice (e.g. US Medicare ASP). Drugs sorted by initial-year comparable price descending, so the surface chart's y-axis renders the requested "stair-step then descend" shape.
- **Returns:** `{country, country_label, metric: "price_per_ddd"|"unit_price_raw", currency, drugs: [{drug_id, label, series: [{year, price, record_count}, ...]}, ...]}`.

---

## map (1 endpoint)

### `GET /api/country/CN/provinces` — province-level pricing breakdown

- **Model:** `ProvincesParams { drug_id: str(1..80), year: int(1990..2100, default 2024) }`
- **Example:** `/api/country/CN/provinces?drug_id=DRUG0001&year=2024`
- **Returns:** `{drug_id, year, provinces: [{province, record_count, median_price, min_price, max_price, active_count}, ...]}`, sorted by `median_price DESC`, filtering out blank/`'省份'` province strings.

---

## archive (5 endpoints)

The archive blueprint surfaces washed-CSV listings from `data/WASHED_DATA/` plus a pipeline dispatcher that wraps `backend/bot001/etl/dispatcher.py`. Consumed by `web/src/components/archive/ArchiveModule.tsx` and `PipelinePanel.tsx`.

### `GET /api/archive/files` — washed CSV listing

- **Model:** none
- **Returns:** `{files: [{country, filename, size_bytes, mtime, ...}, ...]}` for files under `data/WASHED_DATA/`.

### `GET /api/archive/download/<filename>` — stream a washed CSV

- **Model:** none; `<filename>` is validated against a whitelist of files under `data/WASHED_DATA/` to prevent path traversal.
- **Returns:** raw CSV bytes (`Content-Type: text/csv`).

### `GET /api/pipeline/status` — pipeline / ETL health snapshot

- **Model:** none
- **Returns:** `{status: "ok"|"offline", per_country: [{country, last_updated, ...}, ...]}`. Returns `status: "offline"` if the underlying data files are not reachable; the UI gracefully renders the offline state.

### `POST /api/pipeline/trigger` — spawn an ETL run

- **Model:** JSON body `{module?: str}` (optional single-module run); when omitted, runs the full dispatcher.
- **Returns:** `{status, message?, run_id?}`. `run_id` is the handle for `progress`.
- **Side effect:** spawns `python backend/bot001/etl/dispatcher.py` as a subprocess.

### `GET /api/pipeline/progress/<run_id>` — tail the run log

- **Model:** none; `<run_id>` is the value returned by `trigger`.
- **Returns:** `{status, finished, log_tail, ...}`. Polled by the frontend at ~3 s intervals while a run is active.
