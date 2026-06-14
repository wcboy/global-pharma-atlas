# Contributing to Global Pharma Atlas

Thanks for your interest in contributing. This is an AGPL-3.0-or-later project; by
submitting a contribution you agree it will be distributed under the same license.

This is a single-repo monorepo with three independent Python services and a React
frontend. The most important thing to understand up front: **each Python service uses its
own virtual environment with its own interpreter version.** Do not share one `.venv`
across services.

## Development environment

### Python services

| Service | Path | Python | Env | Install |
|---|---|---|---|---|
| bot003 (Flask + MCP core) | `.` | 3.14 (3.11+ works; CI targets 3.11) | `.venv` | `pip install -e ".[dev]"` |
| bot050 (policy graph) | `backend/bot050/` | 3.11 | `.venv` | `uv sync --extra dev` (or `pip install -e ".[dev]"`) |
| bot100 (research agent) | `backend/bot100/` | 3.11 | `venv` | `pip install -r requirements.txt` |

bot001 (`backend/bot001/`) has no `pyproject.toml` — its tests run on the bot003
environment.

```bash
# bot003 core
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env

# bot050
cd backend/bot050 && uv sync --extra dev && cd ../..

# bot100
cd backend/bot100 && python3.11 -m venv venv && source venv/bin/activate
pip install -r requirements.txt && cd ../..
```

### Frontend

```bash
cd web
npm install
```

Node.js 20+ is required (CI uses Node 20).

### Pre-commit hooks

Install the hooks once after cloning. They run `gitleaks` (secret scanning) plus
formatting/lint checks before each commit:

```bash
pip install pre-commit   # if not already from ".[dev]"
pre-commit install
```

## Running tests

CI runs four independent jobs (see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).
Reproduce them locally before opening a PR:

### 1. bot003 core (Flask routes / MCP / analytics / viz / db)

```bash
source .venv/bin/activate
ruff check src tests
ruff format --check src tests
BOT002_DB_PATH=tests/fixtures/tiny_warehouse.duckdb pytest tests/ -v --tb=short
```

Tests use the bundled `tests/fixtures/tiny_warehouse.duckdb`, so you do **not** need the
full ~100 GB data lake to run them.

### 2. bot001 ETL

```bash
source .venv/bin/activate          # bot001 runs on the bot003 env
cd backend/bot001
BOT002_DB_PATH="$(git rev-parse --show-toplevel)/tests/fixtures/tiny_warehouse.duckdb" \
  pytest tests/ -v --tb=short
```

### 3. bot050 policy graph

```bash
cd backend/bot050 && source .venv/bin/activate
ruff check src tests
pytest tests/ -v --tb=short
```

### 4. Frontend

```bash
cd web
npm run lint
npm run typecheck
npm test -- --run
npm run build
npm audit --audit-level=high
```

bot100 has its own test suite; run it from `backend/bot100/` when your change touches that
service.

## Code style

- **Python:** [ruff](https://docs.astral.sh/ruff/) for linting **and** formatting
  (`ruff check` + `ruff format`). Each service has its own ruff config in its
  `pyproject.toml` — line length 100, double-quoted strings. Run `ruff format` before
  committing; CI checks formatting with `--check`.
- **Imports:** prefer relative imports within a package
  (`from .config import SETTINGS`).
- **TypeScript / React:** ESLint via `npm run lint`, type-checked with `npm run typecheck`.
- Match the existing style of the file you're editing. Keep changes surgical — don't
  reformat or refactor unrelated code in the same PR.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<optional scope>): <subject>
```

Common types: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `perf`, `ci`. Examples:

```
feat(bot003): add Lorenz-curve chart generator
fix(bot050): guard against empty issue export
docs: document the US_NADAC sibling-country ingestion
chore(web): bump vite to 5.4
```

Keep each commit focused. Before committing, confirm your changes are within the scope of
the PR and that no secrets are staged (the `gitleaks` hook enforces this).

## Pull request flow

1. Fork the repo and create a feature branch off `main`
   (`git checkout -b feat/my-change`).
2. Make your change with accompanying tests where applicable.
3. Run the relevant CI jobs locally (see above) and confirm they pass.
4. Push and open a PR against `main` with a clear description of **what** changed and
   **why**.
5. CI must be green before review. Address review feedback with follow-up commits on the
   same branch.

## Security

Never commit a real `.env` file or any API key. Secrets belong only in your local `.env`,
which is gitignored; `.env.example` files hold placeholders only. If you discover a
security vulnerability, follow the reporting process in [SECURITY.md](SECURITY.md) rather
than opening a public issue.
