# BOT050 — Policy Graph

Policy knowledge-graph editor for qualitative policy research. Provides
a React Flow canvas (frontend npm package `@bot050/ui`) backed by a
FastAPI service with DuckDB persistence and LLM-driven entity extraction.

> **Status:** MVP implemented locally through M11 scope. Manual editing,
> LLM scene initialization, single-document extraction, preview, and merge
> flows are available in standalone mode. BOT003 embedding remains post-MVP.

## Quickstart

### Backend

```bash
# One-time setup
uv sync --extra dev

# Run the dev server
uv run uvicorn bot050.api.main:create_app --factory --reload --port 8050
```

Then visit `http://localhost:8050/api/health` (returns `{"status":"ok",...}`)
or `http://localhost:8050/docs` (Swagger UI).

### Frontend

```bash
cd frontend
npm install
npm run dev          # → http://localhost:5174
```

### MVP smoke test

1. Start backend and frontend as above.
2. Open `http://localhost:5174`.
3. Create a scene in the left sidebar.
4. Test manual editing: add an entity, select it, edit its label in the right sidebar.
5. Test scene init: enter a prompt such as `商业保险支付链路中的主体和资金流` in the canvas scene-initialization box, choose `d2`, then merge the preview.
6. Test document extraction: upload `data/samples/mvp-commercial-insurance.md` from the right sidebar, choose `d2`, then merge the preview.

### Tests

```bash
# Backend
uv run pytest
uv run mypy backend/src
uv run ruff check backend/src

# Frontend
cd frontend
npm test
npm run typecheck
npm run gen:types
npm run build:lib
```

## Project Layout

```
backend/src/bot050/      Python source
  config.py              Settings (env-var driven)
  api/main.py            FastAPI app entry
frontend/                @bot050/ui — React component package
  src/PolicyGraphPanel   top-level export
  src/main.tsx           standalone dev entry (:5174)
  src/index.ts           library public API
docs/superpowers/        spec + per-milestone plans
data/                    DuckDB (gitignored)
tests/backend/           pytest
```

## Configuration

All env vars are prefixed `BOT050_`:

| Variable | Default | Purpose |
|---|---|---|
| `BOT050_DB_PATH` | `./data/graph.duckdb` | DuckDB file location |
| `BOT050_HTTP_PORT` | `8050` | API port |
| `BOT050_LLM_PROVIDER` | `glm` | One of `glm` / `claude` (`claude` uses the Anthropic Messages API envelope) |
| `BOT050_LLM_MODEL` | provider default | Optional provider model override, e.g. `claude-opus-4-7` |
| `BOT050_LLM_BASE_URL` | (none) | LLM provider base URL |
| `BOT050_LLM_API_KEY` | (none) | LLM provider API key |
| `BOT050_AGENT_PROVIDER` | `BOT050_LLM_PROVIDER` | Optional chat-panel provider override, e.g. `openai` |
| `BOT050_AGENT_MODEL` | `BOT050_LLM_MODEL` | Optional chat-panel model override, e.g. `gpt-5.5` |
| `BOT050_OPENAI_BASE_URL` | (none) | OpenAI Responses-compatible base URL |
| `OPENAI_API_KEY` | (none) | OpenAI-compatible API key alias for the chat panel |
| `BOT050_OPENAI_REASONING_EFFORT` | `xhigh` | Responses reasoning effort for OpenAI-compatible chat models |
| `BOT050_OPENAI_DISABLE_RESPONSE_STORAGE` | `true` | Sends `store: false` for Responses calls |
| `ANTHROPIC_BASE_URL` | (none) | Claude-compatible alias for `BOT050_LLM_BASE_URL` |
| `ANTHROPIC_AUTH_TOKEN` | (none) | Claude-compatible alias for `BOT050_LLM_API_KEY` |
| `BOT050_LLM_MAX_CONCURRENCY` | `5` | Concurrent chunk extractions in Map-Reduce |

The graph assistant supports multimodal turns when the selected provider does.
Image attachments uploaded or pasted into the chat panel are inlined into the
current model request as vision input; text/PDF/DOCX attachments continue to use
the `list_attachments` + `read_attachment` tool path.

## Issue / Solution Export

`GET /api/issues/export` renders a scene's落地问题与解决方案 as **docx**,
**pdf**, or **csv**. Citation indices (`^[N]`) are allocated by first
appearance across the scene; the bibliography section / `source_files`
column resolves each `doc_id` back to its original filename via the
`documents` and `attachments` tables.

```bash
# Whole scene → docx
curl -OJ "http://localhost:8050/api/issues/export?scene_id=SID&format=docx"

# Selective issues → csv (Excel-friendly, UTF-8 BOM)
curl -OJ "http://localhost:8050/api/issues/export?scene_id=SID&format=csv&issue_ids=a,b,c"

# PDF (rendered from the same docx via LibreOffice)
curl -OJ "http://localhost:8050/api/issues/export?scene_id=SID&format=pdf"
```

Runtime prerequisites (returns `503` with a typed `error_code` when missing):

- **docx** export is generated directly with `python-docx`.
- `soffice` (or `libreoffice`) on `PATH` for **pdf** (docx → pdf step)

PDF export is converted from the same Word layout so the editable docx and
PDF stay visually aligned.

## Roadmap

See `docs/superpowers/plans/` for plan files; each plan ships
independently testable software. Current cursor: **MVP complete locally**.
Remaining post-MVP work starts with BOT003 embedding (M10) and future D/E
problem/solution layers.
