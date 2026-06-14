# Security Policy

## Reporting a vulnerability

If you discover a security vulnerability in Global Pharma Atlas, please report it
**privately** so it can be addressed before public disclosure:

- Preferred: open a [GitHub Security Advisory](https://github.com/wcboy/global-pharma-atlas/security/advisories/new)
  (Security → Advisories → "Report a vulnerability") on the repository.
- Alternatively, open a GitHub issue **without** sensitive technical details and ask a
  maintainer for a private channel.

Please do **not** open a public issue that includes exploit details or a working
proof-of-concept. Allow a reasonable window for a fix before any public disclosure.

When reporting, include where possible: the affected service/module, a description of the
issue, reproduction steps, and the potential impact.

## Secret-handling posture

This project keeps zero secrets in source control:

- **All `.env` files are gitignored.** Real configuration and API keys live only in local
  `.env` files that are never committed. The repository ships `.env.example` templates with
  **placeholders only** (e.g. `sk-xxx`, `<paste ...>`), never real values.
- **A `gitleaks` pre-commit hook guards every commit.** Its configuration is in
  [`.gitleaks.toml`](.gitleaks.toml) and the hook is wired through
  [`.pre-commit-config.yaml`](.pre-commit-config.yaml). Contributors run `pre-commit
  install` once after cloning; CI provides a backstop.
- **No API keys are hardcoded anywhere in the source.** Only the bot100 research service
  consumes LLM-provider and web-search keys, and it reads them exclusively from the
  environment. The bot100 environment loader stores provider keys in secure-string
  containers and removes them from `os.environ` at startup so they don't leak via process
  inspection or log dumps.

If you ever find a real credential committed to the repository, treat it as a vulnerability
and report it through the channel above.

## Local-first security model

By design, **all four services bind to `127.0.0.1` only** and run without an authentication
gate. This is intentional and safe **for single-user local development**: a remote attacker
on the LAN cannot reach the services, and no `/api/*` endpoint requires a token in the
default posture.

| Service | Default bind | Default auth |
|---|---|---|
| bot003 Flask API (`:5001`) | `127.0.0.1` | none (write routes can require a token — see below) |
| bot003 Vite shell (`:5173`) | `127.0.0.1` | none |
| bot050 policy graph (`:8050`) | `127.0.0.1` | none |
| bot100 chat server (`:8100`) | `127.0.0.1` | none |

**If you expose any service beyond `127.0.0.1`** (binding to `0.0.0.0`, fronting it with a
reverse proxy, or sharing the host with other users), you **must** harden it. The relevant
knobs are documented in each service's `.env.example`:

- **bot003** — set `BOT003_WRITE_TOKEN` to enforce a bearer-token gate on the two
  state-mutating POST routes (`POST /api/pipeline/trigger`, `POST /api/export/cross-country`),
  and set a strict CORS allowlist via `BOT003_CORS_ORIGINS`. See
  [`.env.example`](.env.example).
- **bot050** — set `BOT050_API_TOKEN` (shared-secret bearer gate on `/api/*`) **or**
  `BOT050_JWT_SECRET` (multi-user JWT flow), and lock CORS via `BOT050_CORS_ORIGINS`. A
  helper script (`backend/bot050/scripts/gen_dev_token.sh`) generates tokens. See
  [`backend/bot050/.env.example`](backend/bot050/.env.example).
- **bot100** — the chat server has a reserved `BOT100_API_TOKEN` slot for a bearer gate;
  populate it and restrict `BOT100_CHAT_CORS_ORIGINS` before any non-local exposure. See
  [`backend/bot100/.env.example`](backend/bot100/.env.example).

Generate strong tokens with `openssl rand -hex 32`.

### Defense-in-depth already in place

The bot003 core enforces several invariants regardless of deployment:

- **Read-only warehouse.** Every DuckDB connection is opened `read_only=True`; bot003 never
  writes to the warehouse.
- **SQL gate.** User-supplied SQL passes a SELECT/CTE-only gate (via `sqlglot`) that rejects
  `INSERT`/`UPDATE`/`DELETE`/`DROP`/`CREATE`/`ALTER`/`ATTACH`/`COPY`/`PRAGMA` and similar at
  parse time, with a row cap on results.
- **Sandboxed filesystem writes.** MCP tools write only under the configured output
  directory; input paths must resolve under an allowlisted set of search directories.
- **Explicit CORS + security headers.** The Flask app installs a non-wildcard CORS allowlist
  and attaches `Content-Security-Policy`, `X-Frame-Options`, and `X-Content-Type-Options`
  to every response. Internal errors return a generic 500 that does not leak paths or stack
  traces.

## Supported versions

This project is a research/educational artifact. Security fixes are applied to the `main`
branch only; there are no separately maintained release branches. Please test against the
latest `main` before reporting.
