# Global Pharma Atlas

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)

**An open-source full stack for cross-country drug-price intelligence:** a pharmaceutical
pricing data pipeline, an interactive visualization dashboard, a policy stakeholder
graph, and a policy-research agent — in one repository.

Global Pharma Atlas scrapes publicly available government drug-price data from a dozen
countries, resolves it into a unified DuckDB warehouse, and serves it through an MCP
server, a Flask API, and a React dashboard. Two adjacent services round out the stack: a
policy stakeholder graph (issues, solutions, actors) and a research-agent chat server for
pharmaceutical-policy questions.

> Copyright (C) 2026 lamarwang. Licensed under AGPL-3.0-or-later — see [License](#license).

---

## What's included

The repository is a single-repo monorepo composed of five modules, plus a React web shell
that ties them together in the browser.

| Module | Path | What it does |
|---|---|---|
| **bot001** | `backend/bot001/` | Per-country scrapers + raw→washed CSV ETL. Country dispatchers (CMS, NHI, AIFA, KR-HIRA, ...) write cleaned price CSVs to the data lake. |
| **bot002** | `backend/bot002/` | Entity resolution + DuckDB warehouse builder. A 9-tool MCP server runs the `sync → resolve → price → merge → parity-check` pipeline over a 14-table DuckDB schema. |
| **bot003** | `src/bot003/` | The read-only query + visualization core. A 19-tool MCP server, a 39-endpoint Flask API, and the analytics/chart libraries. This is the active service the dashboard talks to. |
| **bot050** | `backend/bot050/` | Policy stakeholder-graph service. FastAPI + DuckDB graph store with issue/solution exports and graph post-processing. |
| **bot100** | `backend/bot100/` | Policy-research agent. A chat/tool server with a tool registry, multi-provider LLM routing, and a read-only bridge to the bot050 graph. |
| **web** | `web/` | React 19 + TypeScript + Vite single-page app. The browser shell that consumes the bot003 API plus the embedded bot050 and bot100 APIs. |

> **Why `bot003` sits at the repo root** (`src/bot003/`) while the others live under `backend/`:
> bot003 is the umbrella module — it owns the data lake (`data/`) and the full-stack lifecycle
> (`ops/`), and it is the service the dashboard actually queries. See
> [Repository layout](docs/architecture.md#repository-layout) for the full directory map.

### The pipeline at a glance

```
backend/bot001/  →  backend/bot002/  →  data/04_warehouse/master_database_v3.duckdb  →  src/bot003/
(scrape + wash)     (resolve + build)    (canonical DuckDB warehouse)                    (read-only query + viz)
```

The bot003 core is a **pure read-only service**: every warehouse connection is opened
`read_only=True`. Within `src/bot003/` there is no LLM, no message bus, and no autonomous
agent loop — those capabilities live in the adjacent bot100 service.

---

## Architecture

```
External: agents (MCP) · scripts (HTTP) · browser users
               │                 │                │
         stdio JSON-RPC      HTTP JSON       HTTP static+JSON
               │                 │                │
         ┌─────▼───────┐   ┌─────▼──────┐   ┌─────▼──────┐
         │ MCP server  │   │ Flask API  │   │ React SPA  │
         │ 19 tools    │   │ 39 /api/*  │   │ Vite build │
         └─────────────┘   └────────────┘   └─────┬──────┘
                                                  │ also fetches
                                          ┌───────┴───────┐
                                          │               │
                                    ┌─────▼─────┐   ┌─────▼─────┐
                                    │ bot050    │   │ bot100    │
                                    │ FastAPI   │   │ chat svr  │
                                    │ :8050     │   │ :8100     │
                                    └───────────┘   └───────────┘
                 shared: src/bot003/{analytics,viz,db,dashboard}/
                 backed by: data/04_warehouse/master_database_v3.duckdb
                                          ▲
                          built by:  backend/bot002/  (9 MCP tools)
                                          ▲
                          fed by:    backend/bot001/  (per-country scrapers)
                                          ▲
                          source:    data/WASHED_DATA/  (cleaned CSVs)
```

The web shell at `:5173` fans out to three independent backends on first paint: the bot003
Flask API (`:5001`) for pricing data, bot050 (`:8050`) for the policy graph, and bot100
(`:8100`) for the research chat agent. Each service owns its own data store and process;
the shell is the only cross-cutting consumer. Full design and invariants are in
[`docs/architecture.md`](docs/architecture.md).

### Interfaces

- **MCP server** (`bot003-pharma-viz`, MCP protocol `2024-11-05`, stdio JSON-RPC). 19 tools:
  3 DB queries, 8 policy-analysis charts, 2 geo heatmaps, 2 animated charts, 3 CSV stats
  utilities, 1 dashboard generator. See [`docs/mcp-tools.md`](docs/mcp-tools.md).
- **Flask backend** (default `http://127.0.0.1:5001`). 39 `/api/*` endpoints across 6
  blueprints (`health`, `drugs`, `pricing`, `compare`, `map`, `archive`) for drug search,
  pricing panels, pivot/Explorer analysis, per-country summaries, map data, and ETL
  pipeline access. See [`docs/dashboard-api.md`](docs/dashboard-api.md).
- **React / Vite frontend** (`web/`). TypeScript + React 19 SPA. `npm run dev` →
  `http://localhost:5173`.

---

## Quick start

> **Boot convention — starting the stack means launching all 4 services.**
> The web shell at `:5173` fans out to bot050 (`/api/scenes`, `/api/agent/models`) and
> bot100 (`/api/bot100/*`) on first paint. Booting only the Flask + Vite pair leaves the
> embedded scene/agent panels empty and the browser console full of 502s. Launch all four
> together unless you explicitly want a narrower scope.

### Prerequisites

The three Python services intentionally use **separate virtual environments** with
different interpreter versions:

| Service | Python | Env location |
|---|---|---|
| bot003 (Flask + MCP) | 3.14 (3.11+ works; CI targets 3.11) | `.venv` |
| bot050 (policy graph) | 3.11 | `backend/bot050/.venv` |
| bot100 (research agent) | 3.11 | `backend/bot100/venv` |

You also need Node.js 20+ and `npm` for the frontend, and `screen` if you use the `ops/`
lifecycle scripts.

### One-time setup

```bash
# bot003 core (Flask + MCP)
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # defaults resolve to in-repo paths; edit only if needed

# frontend
cd web && npm install && cd ..

# bot050 policy graph (its own venv)
cd backend/bot050 && uv sync --extra dev && cd ../..
# or: python3.11 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"

# bot100 research agent (its own venv)
cd backend/bot100 && python3.11 -m venv venv && source venv/bin/activate
pip install -r requirements.txt && cd ../..
```

> **Secrets / API keys.** Only bot100's research path needs LLM provider keys (and an
> optional web-search key); the rest of the stack runs without any secrets. Copy each
> service's `.env.example` to `.env` and fill the keys you actually use. Real `.env` files
> are gitignored, and a `gitleaks` pre-commit hook blocks accidental key commits. See
> [SECURITY.md](SECURITY.md) for the full posture.

### Start the full stack (recommended)

The long-running local deployment entrypoint is `ops/`. It starts all four services in
detached `screen` sessions so the stack survives shell exit.

```bash
ops/doctor.sh                 # prerequisite and port check
ops/start_all.sh              # starts bot003-flask, bot003-vite, bot050-api, bot100-chat
ops/health_check.sh --wait 60
```

Open `http://localhost:5173` after all four checks pass. Use `ops/stop_all.sh` or
`ops/restart_all.sh` for controlled lifecycle management.

### Manual start (4 terminals)

```bash
# 1. bot003 Flask backend → http://127.0.0.1:5001
source .venv/bin/activate && python -m bot003.dashboard.app

# 2. bot003 React/Vite frontend → http://localhost:5173
cd web && npm run dev

# 3. bot050 FastAPI (policy graph) → http://127.0.0.1:8050
cd backend/bot050 && source .venv/bin/activate
uvicorn bot050.api.main:create_app --factory --host 127.0.0.1 --port 8050

# 4. bot100 chat server (research agent) → http://127.0.0.1:8100
cd backend/bot100 && source venv/bin/activate
export BOT100_HOME="$PWD" PYTHONPATH="$PWD/src"   # sandbox guard requires both
uvicorn bot100.server.chat_server:app --host 127.0.0.1 --port 8100
```

### Health-check the full stack

```bash
curl http://127.0.0.1:5001/api/health         # → {"status":"healthy", "fact_records": ...}
curl http://127.0.0.1:5173/                    # → 200 (ops health check uses IPv4)
curl http://127.0.0.1:8050/api/health          # → {"status":"ok", "service":"bot050", ...}
curl http://127.0.0.1:8100/api/bot100/health   # → {"ok":true, "active_provider": ...}
```

`ops/health_check.sh --wait 60` automates the same checks. If a port (5001 / 5173 / 8050 /
8100) is already bound, prefer killing the leftover process over picking a new port — the
frontend, MCP wiring, and bot100 sandbox config all hardcode these defaults.

For Claude Code / MCP-client wiring, see
[`docs/claude-code-integration.md`](docs/claude-code-integration.md).

---

## Data not included

**The data lake under `data/` (~100 GB of CSVs, DuckDB, and parquet) is gitignored and is
not distributed with this repository.** This includes the canonical warehouse
`data/04_warehouse/master_database_v3.duckdb` (tens of millions of pricing rows across
~5,690 unique drugs), the raw and washed per-country CSVs, and all intermediate staging
artifacts.

The underlying data comes from **public government drug-price sources** — for example the
U.S. CMS (Medicare ASP and Medicaid NADAC), Taiwan/Korea NHI and KR-HIRA, Italy's AIFA,
and the equivalent national pricing portals for the other supported countries (CN, DE, FR,
UK, JP, AU).

To rebuild the data lake from scratch:

1. Run the **bot001** scrapers to fetch and wash per-country price data into
   `data/RAW_DATA/` and `data/WASHED_DATA/` (`python backend/bot001/etl/dispatcher.py <module>`).
2. Run the **bot002** ETL pipeline to resolve entities and build the DuckDB warehouse
   (`python -m bot002.mcp`, then the `sync → resolve → price → merge` tool sequence).
3. Point bot003 at the resulting `data/04_warehouse/master_database_v3.duckdb` (the default
   path, overridable via `BOT002_DB_PATH`).

See [`docs/deployment.md`](docs/deployment.md) for the data-dependency details and
[`docs/architecture.md`](docs/architecture.md) for the warehouse schema.

---

## Legal / data sources

Global Pharma Atlas is provided for **research and educational use only.**

- The bot001 scrapers target **publicly available government data sources.** This project
  does **not** redistribute any raw or processed policy data — the data lake is gitignored
  and you build it yourself.
- **You are responsible for complying with each data source's Terms of Service, robots
  policy, and rate limits** when running the scrapers. Review and respect the access rules
  of every portal you crawl.
- Pricing data, entity resolution, and any analysis derived from this project are provided
  **as-is, without warranty.** Do not treat the output as authoritative pricing,
  regulatory, or clinical guidance.

---

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — system design + invariants
- [`docs/mcp-tools.md`](docs/mcp-tools.md) — 19 MCP tool reference with JSON examples
- [`docs/dashboard-api.md`](docs/dashboard-api.md) — 39 Flask `/api/*` endpoints catalogued
- [`docs/deployment.md`](docs/deployment.md) — full-stack local deployment, ops scripts, production notes, data deps
- [`docs/claude-code-integration.md`](docs/claude-code-integration.md) — MCP config snippet + verification + troubleshooting
- [`docs/e2e-smoke.md`](docs/e2e-smoke.md) — four-service smoke procedure
- [`docs/specs/`](docs/specs/) — design specs (architecture, migration, contracts)

## Tests

```bash
# bot003 core
pytest tests/ -v
```

The root bot003 suite covers the config + DB layer, `analytics/` (fx / ppp / its_did /
stats), `viz/` (policy charts, animated, smoke), four integration groups (MCP stdio, MCP
registry + security, Flask health + CORS, route-level smoke), and the `ops/` deployment
contract test. It uses `tests/fixtures/tiny_warehouse.duckdb`, so most tests run without
the full bot002 database. bot050 and bot100 have their own suites — run them from their
service directories. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full test matrix.

## Known limitations

- **`US_NADAC` (Medicaid acquisition cost) is ingested as a sibling country code to `US`.**
  The pipeline mirrors the standard country flow: `sync → resolve → price → merge` populate
  `Detail_US_NADAC` (NDC-grain schema) and `Fact_Pricing` rows tagged `Country='US_NADAC'`.
  Drug IDs are shared with the Medicare ASP slice, so a drug present in both renders as two
  lines on the same chart (Medicare ASP at `Country='US'` vs Medicaid NADAC at
  `Country='US_NADAC'`). Volume-weighted match rate is ~68.5% — brand-only NADAC names
  without an INN dictionary entry land in `UNMAPPED`.
- **FX and PPP CSV dependency.** `/api/fx_rates` and `/api/ppp_factors` default to
  `data/WASHED_DATA/003_PR.csv` and `data/WASHED_DATA/003_PPP.csv`. The backend boots fine
  without them, but those two endpoints return 500 if the CSVs are missing. Override via
  `BOT003_FX_CSV` / `BOT003_PPP_CSV`.
- **`npm audit` flags a few transitive-dependency vulnerabilities.** Tracked for dependency
  hardening; CI fails only on high/critical findings.
- **`.venv` may be a symlink on external volumes.** Python's venv hard-links the interpreter,
  which some external/network filesystems reject. On a fresh checkout on an internal disk,
  `python3 -m venv .venv` works normally. See [`docs/deployment.md`](docs/deployment.md) for
  the workaround.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, test matrix, commit conventions, and PR flow, and
[SECURITY.md](SECURITY.md) for vulnerability reporting and the secret-handling posture.

## License

Global Pharma Atlas is licensed under the **GNU Affero General Public License v3.0 or
later (AGPL-3.0-or-later)**. The full license text is in [LICENSE](LICENSE).

Copyright (C) 2026 lamarwang.

This program is free software: you can redistribute it and/or modify it under the terms of
the GNU Affero General Public License as published by the Free Software Foundation, either
version 3 of the License, or (at your option) any later version. It is distributed in the
hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU AGPL for more details.

Because the AGPL covers network use, if you run a modified version of this software as a
network service, you must make the modified source available to its users.
