# Architecture

BOT003 core is a **read-only service layer** on top of BOT002's pharmaceutical
pricing warehouse. It exposes three external interfaces (MCP stdio, Flask HTTP,
React SPA) that share one Python package (`src/bot003/`). The complete local
visual stack also runs BOT050 and BOT100 as adjacent embedded services; their
lifecycle is documented in `docs/deployment.md` and controlled by `ops/`.
Within `src/bot003/` itself there is no internal LLM, no Telegram bot, and no
autonomous agent loop.

## Repository layout

This is a single-repo monorepo. One detail surprises newcomers: **bot003 lives at the
repository root** (`src/bot003/`, `tests/`, `ops/`, `scripts/`, `data/`), while the other
four modules live under `backend/`. This is deliberate, not disorganization — bot003 is
both *a* module and *the* umbrella project. It owns the data lake (`data/`), the
full-stack lifecycle (`ops/`), and the read-only query layer the dashboard actually talks
to; the other four are services it composes.

```
global-pharma-atlas/
├── src/bot003/         # bot003 core — the umbrella module (query + viz + MCP + Flask)
├── web/                # React shell (consumes bot003, embeds bot050/bot100)
├── ops/                # full-stack lifecycle scripts (start/stop/health/restart)
├── data/               # the data lake (gitignored; ~100 GB, not shipped)
├── tests/              # bot003 core tests
├── docs/               # architecture, API, deployment, specs
└── backend/
    ├── bot001/         # scrapers + raw→washed ETL
    ├── bot002/         # entity resolution + DuckDB warehouse builder
    ├── bot050/         # policy stakeholder-graph service (FastAPI)
    └── bot100/         # policy-research agent (chat/tool server)
```

### Module map

| Codename | Role | Path | Port | Install |
|---|---|---|---|---|
| bot001 | Scrapers + raw→washed ETL | `backend/bot001/` | — (MCP stdio) | `requirements.txt` |
| bot002 | Entity resolution + warehouse build | `backend/bot002/` | — (MCP stdio) | `pyproject.toml` |
| bot003 | Read-only query + viz core | `src/bot003/` (repo root) | 5001 (Flask) | `pyproject.toml` |
| bot050 | Policy stakeholder graph | `backend/bot050/` | 8050 (FastAPI) | `pyproject.toml` |
| bot100 | Policy-research agent | `backend/bot100/` | 8100 (chat server) | `pyproject.toml` |
| web | React 19 + Vite shell | `web/` | 5173 (Vite) | `npm` |

The `bot0NN` names are historical internal codenames; the public module names in the
[README module table](../README.md#whats-included) map one-to-one onto them. Renaming the
directories would churn load-bearing import paths and configuration, so the codenames stay
and this table is the canonical mapping.

## System overview

```
         ┌──────────────────────────────────────────────────┐
         │                  External Clients                │
         │  Claude Code · other Agents · browser users      │
         └──────┬──────────────┬───────────────┬────────────┘
                │ stdio        │ HTTP          │ HTTP
                │ JSON-RPC     │ JSON          │ static + JSON
         ┌──────▼──────┐ ┌─────▼─────┐  ┌──────▼──────┐
         │ MCP Server  │ │ Flask API │  │ React SPA   │
         │ 19 tools    │ │ 39 /api/* │  │ (Vite build)│
         └──────┬──────┘ └─────┬─────┘  └──────┬──────┘
                │              │               │ also fetches
                │              │       ┌───────┴───────┐
                │              │       │               │
                │              │ ┌─────▼─────┐  ┌──────▼──────┐
                │              │ │ BOT050    │  │ BOT100      │
                │              │ │ FastAPI   │  │ chat server │
                │              │ │ :8050     │  │ :8100       │
                │              │ └───────────┘  └─────────────┘
                │              │
                └──────┬───────┘
                       │
              ┌────────▼──────┐
              │ src/bot003/   │
              │ analytics+viz │
              └───────┬───────┘
                      │
                     ┌─────────▼─────────┐
                     │ src/bot003/db/    │
                     └─────────┬─────────┘
                               │ read-only
                     ┌─────────▼─────────┐
                     │  BOT002 warehouse │
                     │  master_db_v3     │
                     └───────────────────┘
```

The web shell at `:5173` fans out to three independent backends (Flask :5001 for pricing
data, BOT050 :8050 for the policy graph, BOT100 :8100 for the research chat agent).
Each service owns its own data store and process; the shell is the only cross-cutting
consumer. See `docs/deployment.md` for lifecycle and `CLAUDE.md` § "Start BOT003" for
the "all four together" boot convention.

## Key invariants

- **Read-only warehouse.** Every connection uses `duckdb.connect(path, read_only=True)`. BOT003 never writes to the BOT002 database.
- **`analytics/` and `viz/` are pure libraries.** No network, no global state, no `os.environ` access, no filesystem writes outside paths explicitly passed in.
- **`config.py` is the only env reader.** All other modules receive their configuration via the `SETTINGS` dataclass. Changing an env var requires no code change anywhere else.
- **Frontend never speaks MCP and never connects to DuckDB directly.** The React SPA consumes Flask `/api/*` (BOT003 pricing layer) plus the embedded BOT050 (`:8050/api/*`) and BOT100 (`:8100/api/bot100/*`) HTTP surfaces. All three backends bind to `127.0.0.1`; no DuckDB driver runs in the browser.
- **Everything stripped.** LLM invocation, Telegram, ticket consumption, agent identity, internal memory, web search, ngrok tunnels, generic PDF tooling, and the generic chart skills are all gone.
- **Filesystem writes are sandboxed.** MCP tools write outputs only under `SETTINGS.output_dir/` (subdirs `charts/`, `maps/`, `anim/`, `dashboards/`). Input `data_path` arguments must resolve under `SETTINGS.data_search_dirs` (output dir + `tests/fixtures/`).
- **SQL from users passes a SELECT/CTE-only gate.** `query_bot002_db` runs every input through `sqlglot`, rejecting `INSERT`/`UPDATE`/`DELETE`/`DROP`/`CREATE`/`ALTER`/`ATTACH`/`DETACH`/`COPY`/`EXPORT`/`IMPORT`/`PRAGMA` at parse time and walking the AST for forbidden node types.

## Layer walkthrough

**External clients.** Three consumers: (1) Claude Code spawns the MCP server as a subprocess and talks line-delimited JSON-RPC over stdio; (2) other agents or scripts can hit the Flask HTTP API directly; (3) a human opens the Vite-built React SPA in a browser, which fetches `/api/*` over HTTPS/localhost.

**MCP server (`src/bot003/mcp/`).** `server.py` implements the minimal MCP 2024-11-05 surface: `initialize`, `tools/list`, `tools/call`. It reads stdin line by line, dispatches to `tools.py::call_tool`, and writes JSON-RPC responses to stdout. Anything non-RPC (banner, errors, log lines) goes to stderr or `logs/mcp_server.log` so the RPC channel stays clean. The `REGISTRY` in `tools.py` holds exactly 19 tool definitions (enforced by an `assert`) — each entry pairs a JSON input schema with a handler that calls into `db/`, `analytics/`, or `viz/`.

**Flask backend (`src/bot003/dashboard/`).** `app.py` is a thin factory that installs CORS from `SETTINGS.cors_origins` (explicit allowlist, no wildcard), attaches three security headers to every response (`Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`), then registers six blueprints (`health`, `drugs`, `pricing`, `compare`, `map`, `archive`) that together expose 39 `/api/*` endpoints. All query-string input is validated via pydantic v2 models; validation failures return 422 with structured error info. Internal exceptions return a generic 500 that never leaks paths or stack traces. The `archive` blueprint exposes a read-only listing of `data/WASHED_DATA/` plus a write surface (`POST /api/pipeline/trigger`) that spawns `backend/bot001/etl/dispatcher.py` as a subprocess and tails its log; that write surface is the only Flask path that mutates anything on disk.

**React SPA (`web/`).** A Vite + React 19 + TypeScript project. The dev server runs at `http://localhost:5173` and proxies/fetches `/api/*` from the Flask backend (default `http://127.0.0.1:5001`). `npm run build` emits static assets under `web/dist/` for production deployment behind a reverse proxy.

**Analytics (`src/bot003/analytics/`).** Pure Python modules: `fx.py` (FX conversion from PBoC daily rates, reads `003_PR.csv`), `ppp.py` (World Bank PPP adjustment, reads `003_PPP.csv`), `its_did.py` (interrupted time-series and difference-in-differences math), `stats.py` (CSV analysis, pivot, t-test/correlation/chi-square). None of these read env directly; FX/PPP paths are overridable via `BOT003_FX_CSV` / `BOT003_PPP_CSV` but fall back to constants.

**Viz (`src/bot003/viz/`).** `policy_charts.py` (eight policy-analysis chart generators: ITS, DID, forest, Sankey, radar, funnel, waterfall, Lorenz), `geo_map.py` (China provinces and world choropleth — matplotlib + bundled GeoJSON, no Plotly CDN dependency), `animated.py` (animated time-series GIFs and bar races via imageio + pillow), `dashboard.py` (layout-driven HTML dashboard assembler). The Kaleido renderer is used for static PNG export of Plotly Sankey diagrams.

**DB layer (`src/bot003/db/`).** `connection.py` resolves the warehouse path from `SETTINGS.bot002_db_path` (default `../BOT002/data/04_warehouse/master_database_v3.duckdb`, overridable via `BOT002_DB_PATH`) and returns a fresh read-only connection; callers close. `schema.py` holds the `COUNTRY_BRAND_COL` whitelist (maps country codes to `Detail_<COUNTRY>` tables + brand columns, used to build safe dynamic SQL) and `COUNTRY_LABELS` (display names). `queries.py` defines `list_drugs`, `get_pricing_panel`, and `run_safe_query` (the SELECT/CTE-only SQL gate with a `MAX_ROWS = 50_000` cap).

**BOT002 warehouse.** A DuckDB v3 file produced by BOT001's ETL pipeline. Contains `Fact_Pricing` (~10M rows), `Dim_Drug` (~5.7K rows), and one `Detail_<COUNTRY>` table per supported country (CN, DE, FR, IT, UK, JP, KR, TW, US, AU). BOT003 treats this file as an immutable external resource; schema assumptions are documented in `db/schema.py` and tested in `tests/unit/test_db_queries.py`.
