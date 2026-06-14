# MCP Tools Reference (19 tools)

| Field | Value |
|---|---|
| Server name | `bot003-pharma-viz` |
| Version | `2.0.0` |
| Protocol | MCP `2024-11-05` |
| Transport | stdio (line-delimited JSON-RPC) |
| Launch command | `python -m bot003.mcp.server` |
| Registered tools | 19 (asserted at import time in `src/bot003/mcp/tools.py`) |

stdout is reserved for JSON-RPC. The startup banner and all logs go to stderr and `logs/mcp_server.log`. For wiring from Claude Code see `claude-code-integration.md`.

## Common conventions

- `output_filename` is optional on every chart/map tool. If omitted a default is used (e.g. `its.png`, `sankey.html`). All output paths are sandboxed under `<output_dir>/<subdir>/` — `charts/`, `maps/`, `anim/`, or `dashboards/`. Filenames must match `^[a-zA-Z0-9_\-./]+$` and the extension must be one of `.png .jpg .html .csv .gif .mp4 .pdf`. Path traversal is rejected.
- `data_path` arguments must resolve under one of `SETTINGS.data_search_dirs` (the configured output dir or `tests/fixtures/`). Arbitrary filesystem paths are rejected.
- All tool calls return a JSON object. On success the body is tool-specific (examples below). On failure the body is `{"error": "<message>", "error_type": "<ExceptionName>"}`.

---

## DB Query (3 tools)

### `query_bot002_db`

Run a read-only SQL query against the BOT002 warehouse.

**Input:**
```json
{
  "sql": "SELECT Drug_ID, generic_name_en FROM Dim_Drug WHERE atc_code LIKE 'C01%' LIMIT 10",
  "limit": 100
}
```

**Output:**
```json
{
  "rows": [
    {"Drug_ID": "DRUG0001", "generic_name_en": "Digoxin"}
  ],
  "row_count": 1,
  "truncated": false
}
```

**Security contract (enforced in `db/queries.py::run_safe_query`):**

- **SELECT/CTE/UNION only.** The SQL is parsed by `sqlglot` (duckdb dialect); the root must be `Select`, `Union`, `Subquery`, or `With`. Every node in the tree is walked and rejected if it is `Insert`, `Update`, `Delete`, `Drop`, `Create`, `Alter`, `Pragma`, or `Command`.
- **Statement-prefix guard.** Surface keywords `ATTACH`, `DETACH`, `COPY`, `EXPORT`, `IMPORT`, `PRAGMA` are rejected before parsing.
- **Row cap: 50,000.** `MAX_ROWS = 50_000`. If the caller passes `limit > 50000` it is clamped. If the SQL omits `LIMIT` one is appended. If the resultset exceeds 50k, the response is truncated and `truncated: true`.
- **Result-size cap.** Rows are fetched with `fetchmany(MAX_ROWS + 1)` so a single oversized query cannot explode memory.
- **Timeout.** The caller / process supervisor enforces a ~10 s wall clock; individual queries that exceed it fail with a timeout error surfaced as `error`.
- **Connection is read-only.** Even if the SQL were mutation-shaped, DuckDB would reject it — the above checks exist to fail fast and return clean error messages.

### `list_drugs`

Search `Dim_Drug` with optional keyword (matches `generic_name_en` via `ILIKE`) / ATC code / country filters.

**Input:**
```json
{
  "keyword": "digoxin",
  "atc_code": "C01AA05",
  "country": "CN",
  "limit": 100
}
```

All fields are optional; `limit` defaults to 100.

**Output:**
```json
{
  "drugs": [
    {
      "drug_id": "DRUG0001",
      "generic_name_en": "Digoxin",
      "generic_name_cn": "地高辛",
      "brand_name_global": "Lanoxin",
      "manufacturer": "GSK",
      "atc_code": "C01AA05"
    }
  ]
}
```

### `get_pricing_panel`

Return `Fact_Pricing` rows for one drug across a list of countries. `Drug_ID` in the warehouse is a VARCHAR; pass it as a string. Currency + PPP adjustment flags are accepted today but the current implementation returns raw rows — FX/PPP math lives in `analytics/` and is applied by callers.

**Input:**
```json
{
  "drug_id": "DRUG0001",
  "countries": ["CN", "US", "DE"],
  "currency": "USD",
  "apply_ppp": false
}
```

**Output:**
```json
{
  "panel": [
    {
      "Drug_ID": "DRUG0001",
      "Country": "CN",
      "Year": 2024,
      "Month": 3,
      "Unit_Price_Raw": 0.12,
      "Currency": "CNY"
    }
  ]
}
```

---

## Policy Analysis Charts (8 tools)

All eight tools accept an optional `output_filename` and write under `<output_dir>/charts/`. They return `{"path": "<abs path>", ...}` on success.

### `generate_its_chart`

Interrupted Time-Series (ITS) chart from a CSV. The `intervention_index` is the zero-based row index where the intervention begins.

**Input:**
```json
{
  "data_path": "/abs/path/tests/fixtures/its_sample.csv",
  "time_col": "month",
  "outcome_col": "price",
  "intervention_index": 24,
  "output_filename": "digoxin_its.png"
}
```

**Output:**
```json
{ "path": "/abs/output/charts/digoxin_its.png" }
```

### `generate_did_chart`

Difference-in-Differences chart. `treatment_col` and `post_col` must be 0/1 in the CSV.

**Input:**
```json
{
  "data_path": "/abs/path/did_sample.csv",
  "treatment_col": "treated",
  "post_col": "post_policy",
  "outcome_col": "unit_price",
  "output_filename": "did.png"
}
```

### `generate_forest_plot`

Forest plot for meta-analysis. `studies` is an array of `{"name", "mean", "lower", "upper"}`.

**Input:**
```json
{
  "studies": [
    {"name": "RCT 2019", "mean": 0.85, "lower": 0.70, "upper": 1.03},
    {"name": "RCT 2021", "mean": 0.91, "lower": 0.82, "upper": 1.01}
  ],
  "output_filename": "meta_forest.png"
}
```

### `generate_sankey`

Sankey diagram. `format` is `"html"` (default, interactive) or `"png"` (uses Kaleido for static export).

**Input:**
```json
{
  "nodes": ["Manufacturer", "Wholesaler", "Pharmacy", "Patient"],
  "links": [
    {"source": 0, "target": 1, "value": 100},
    {"source": 1, "target": 2, "value": 95}
  ],
  "format": "png",
  "output_filename": "supply_chain.png"
}
```

### `generate_radar_chart`

Radar chart. `series` is an array of `{"name": str, "values": [num, ...]}` with the same length as `categories`.

**Input:**
```json
{
  "categories": ["Price", "Access", "Innovation", "Generic Share"],
  "series": [
    {"name": "CN", "values": [8, 9, 6, 7]},
    {"name": "US", "values": [3, 7, 10, 9]}
  ],
  "output_filename": "radar.png"
}
```

### `generate_funnel_chart`

Funnel chart. `stages` is an array of `{"label": str, "value": num}`.

**Input:**
```json
{
  "stages": [
    {"label": "Approved", "value": 120},
    {"label": "Listed", "value": 98},
    {"label": "Reimbursed", "value": 64}
  ]
}
```

### `generate_waterfall`

Waterfall chart. Lengths of `categories` and `values` must match; negative values render as decrements.

**Input:**
```json
{
  "categories": ["Ex-factory", "Margin", "VAT", "Retail"],
  "values": [10.0, 2.5, 1.3, 13.8],
  "output_filename": "waterfall.png"
}
```

### `generate_lorenz_curve`

Lorenz curve with Gini coefficient. Returns the Gini in the response body alongside the output path.

**Input:**
```json
{
  "values": [1.2, 3.4, 5.6, 7.8, 9.0, 42.0],
  "label": "Drug price distribution 2024",
  "output_filename": "lorenz.png"
}
```

**Output:**
```json
{ "path": "/abs/output/charts/lorenz.png", "gini": 0.42 }
```

---

## Geo Maps (2 tools)

Both use matplotlib + bundled GeoJSON. No external CDN dependency. Output directory: `<output_dir>/maps/`.

### `generate_china_map`

China province heatmap. `province_data` is an object mapping Chinese province name to metric value (e.g. `{"北京": 12.3, "上海": 11.1}`).

**Input:**
```json
{
  "province_data": {"北京": 12.3, "上海": 11.1, "广东": 9.5},
  "metric_label": "Median unit price (CNY)",
  "output_filename": "cn_price.png"
}
```

### `generate_world_map`

Country-level world heatmap. `country_data` maps ISO country code (or warehouse code like `UK`) to a numeric value.

**Input:**
```json
{
  "country_data": {"CN": 0.12, "US": 2.45, "DE": 1.10, "JP": 0.80},
  "metric_label": "Unit price (USD)",
  "output_filename": "world_price.png"
}
```

---

## Animated (2 tools)

Output directory: `<output_dir>/anim/`. Default format is GIF.

### `generate_animated_chart`

Animated time-series chart from a CSV.

**Input:**
```json
{
  "data_path": "/abs/path/timeseries.csv",
  "time_col": "month",
  "value_col": "price",
  "series_col": "country",
  "output_filename": "price_over_time.gif"
}
```

### `generate_bar_race`

Bar-race chart. `top_n` controls how many entities render per frame.

**Input:**
```json
{
  "data_path": "/abs/path/pricing_by_country.csv",
  "time_col": "year",
  "entity_col": "country",
  "value_col": "median_price",
  "top_n": 10,
  "output_filename": "race.gif"
}
```

---

## Stats Utilities (3 tools)

### `analyze_csv`

Structure overview of a CSV: dtypes, row count, head, null counts.

**Input:**
```json
{ "path": "/abs/path/my.csv", "head_rows": 5 }
```

### `pivot_table`

pandas-style pivot aggregation.

**Input:**
```json
{
  "path": "/abs/path/pricing.csv",
  "index": "country",
  "columns": "year",
  "values": "unit_price",
  "aggfunc": "mean"
}
```

### `statistical_test`

Runs one of `t-test`, `corr`, `chi2` on the given columns.

**Input:**
```json
{
  "path": "/abs/path/cohort.csv",
  "test_type": "t-test",
  "cols": ["price_before", "price_after"]
}
```

---

## Dashboard (1 tool)

### `generate_dashboard`

Assemble a multi-panel HTML dashboard from a CSV + layout spec. Output under `<output_dir>/dashboards/`.

**Input:**
```json
{
  "data_path": "/abs/path/pricing.csv",
  "layout": [
    {"type": "line", "x": "year", "y": "unit_price", "title": "Price over time"},
    {"type": "bar", "x": "country", "y": "median_price", "title": "Cross-country median"}
  ],
  "title": "Drug X dashboard 2020-2024",
  "output_filename": "drug_x.html"
}
```
