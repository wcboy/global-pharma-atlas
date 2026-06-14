# Deployment

BOT003 is deployed locally as a **four-service visual project stack**:

| Service | Port | Role | Runtime directory |
|---|---:|---|---|
| BOT003 Flask API | 5001 | Drug-price warehouse API and dashboard backend | `.` |
| BOT003 Vite web shell | 5173 | React visual interface | `web/` |
| BOT050 FastAPI | 8050 | Policy graph and issue/solution API | `backend/bot050/` |
| BOT100 chat server | 8100 | Research-agent chat and tool-call API | `backend/bot100/` |

The browser entrypoint is `http://localhost:5173`. The web shell calls BOT003,
BOT050, and BOT100, so all four services must be available for a complete visual
deployment.

## Local Long-Running Deployment

Use `ops/` for normal local deployment. The scripts read
`ops/service_manifest.json`, which is the single source of truth for service
ports, working directories, `screen` session names, start commands, and health
checks.

```bash
cd /path/to/BOT003
ops/doctor.sh
ops/start_all.sh
ops/health_check.sh --wait 60
```

Open `http://localhost:5173` after every service reports `OK`.

Lifecycle commands:

```bash
ops/start_all.sh
ops/stop_all.sh
ops/restart_all.sh
ops/health_check.sh --wait 60
```

`ops/start_all.sh` does not kill unrelated processes. If a required port is
already listening, the script reports the conflict and skips that service. Known
legacy `screen` names can be listed as `screen_aliases` in the manifest, so
`ops/stop_all.sh` can retire older local sessions during a controlled restart.
Use `lsof -nP -iTCP:5001,5173,8050,8100 -sTCP:LISTEN` to identify leftovers
before a manual cleanup.

## One-Time Setup

BOT003, BOT050, and BOT100 intentionally use separate Python environments.

```bash
cd /path/to/BOT003
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env

cd web
npm install
```

BOT050:

```bash
cd /path/to/BOT003/backend/bot050
uv sync --extra dev
```

BOT100:

```bash
cd /path/to/BOT003/backend/bot100
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Do not put real API keys in repository files. Keep secrets in each service's
local `.env` file.

## Manual Start

Manual startup is useful when debugging a single service. For normal operation,
prefer the `ops/` scripts.

```bash
# BOT003 Flask API
cd /path/to/BOT003
source .venv/bin/activate
python -m bot003.dashboard.app

# BOT003 Vite web shell
cd /path/to/BOT003/web
npm run dev

# BOT050 API
cd /path/to/BOT003/backend/bot050
source .venv/bin/activate
uvicorn bot050.api.main:create_app --factory --host 127.0.0.1 --port 8050

# BOT100 chat server
cd /path/to/BOT003/backend/bot100
source venv/bin/activate
BOT100_HOME="$PWD" PYTHONPATH="$PWD/src" \
  uvicorn server.chat_server:app --host 127.0.0.1 --port 8100
```

## Health Checks

```bash
curl http://127.0.0.1:5001/api/health
curl http://127.0.0.1:5173/
curl http://127.0.0.1:8050/api/health
curl http://127.0.0.1:8100/api/bot100/health
```

The browser entrypoint remains `http://localhost:5173`, but the ops health check
uses `http://127.0.0.1:5173/` because Python may resolve `localhost` to `::1`
first while the current Vite process listens on IPv4. `ops/health_check.sh
--wait 60` performs the same checks and returns non-zero if any service remains
unavailable.

## Environment Variables

Root BOT003 variables are documented in `.env.example`:

| Var | Purpose | Default |
|---|---|---|
| `BOT002_DB_PATH` | DuckDB warehouse path | `./data/04_warehouse/master_database_v3.duckdb` |
| `BOT001_ROOT` | BOT001 ETL module root | `./backend/bot001` |
| `BOT001_PYTHON` | Optional BOT001 dispatcher interpreter | `backend/bot001/.venv/bin/python3` or `python3` |
| `BOT003_DASHBOARD_HOST` | Flask bind host | `127.0.0.1` |
| `BOT003_DASHBOARD_PORT` | Flask bind port | `5001` |
| `BOT003_CORS_ORIGINS` | CORS allowlist | `http://localhost:5173` |
| `BOT003_OUTPUT_DIR` | MCP/dashboard output directory | `./output` |
| `BOT003_LOG_DIR` | BOT003 log directory | `./logs` |
| `BOT003_EXPOSE_DB_METRICS` | Include warehouse metrics in `/api/health` | `true` |
| `BOT003_PIPELINE_ENABLED` | Enable POST pipeline trigger endpoints | `true` |

Frontend override variables belong in `web/.env.local` when needed:

| Var | Purpose | Default |
|---|---|---|
| `VITE_API_BASE` | BOT003 Flask API base. Empty means same-origin `/api` through Vite proxy | empty |
| `VITE_BOT050_API_URL` | BOT050 API base URL | `http://localhost:8050` |
| `VITE_BOT100_API_URL` | BOT100 API base URL | `http://localhost:8100` |
| `VITE_CANVAS_ENGINE` | BOT050 graph renderer override | code default |

## Data Dependencies

The canonical data lake stays under `data/` and is intentionally gitignored.
The main runtime dependency is:

```text
data/04_warehouse/master_database_v3.duckdb
```

BOT003 opens the DuckDB warehouse read-only. FX and PPP endpoints read
`data/WASHED_DATA/003_PR.csv` and `data/WASHED_DATA/003_PPP.csv`. Missing FX/PPP
CSV files affect only those endpoints; the core API can still boot.

BOT050 keeps its graph store under `backend/bot050/data/`. BOT100 keeps local
research state under `backend/bot100/data/`, `memory/`, `projects/`, `logs/`,
and `tasks/`. These service-local state directories are not deployment entry
points; use `ops/` for lifecycle control.

## Tests

Root BOT003 tests:

```bash
cd /path/to/BOT003
source .venv/bin/activate
pytest tests/ -v
```

Deployment contract only:

```bash
pytest tests/unit/test_ops_deployment.py -q
bash -n ops/*.sh
```

Frontend checks:

```bash
cd /path/to/BOT003/web
npm run typecheck
npm run test
npm run build
```

BOT050 and BOT100 have their own test suites and should be run from their
service directories when changes touch those services.

## Production Notes

For a single-machine demo or workstation deployment, detached `screen` sessions
are the expected process supervisor. For a server deployment, translate
`ops/service_manifest.json` into `systemd`, `supervisor`, Docker Compose, or
another supervisor without changing service ports.

Recommended production shape:

1. Build the frontend with `npm run build` in `web/`.
2. Serve `web/dist/` through nginx or caddy.
3. Proxy `/api/*` for BOT003 Flask to port 5001 when using same-origin API
   calls.
4. Expose or proxy BOT050 and BOT100 according to the web environment variables.
5. Keep real `.env` files outside git and set public CORS origins explicitly.

## `.venv` Symlink Caveat

On this workstation, `BOT003/.venv/` may be a symlink to an internal-disk venv
because the external volume can reject Python venv hard links. Fresh checkouts on
APFS/ext4 can create `.venv` normally. If a fresh external-volume checkout hits
venv creation errors, create the venv on an internal disk and symlink it back to
`BOT003/.venv`.
