## Summary

<!-- What does this PR change, and why? Keep it short. -->

## Affected module(s)

<!-- Check all that apply -->

- [ ] `bot001` — per-country scrapers + raw→washed ETL
- [ ] `bot002` — entity resolution + DuckDB warehouse
- [ ] `bot003` — read-only query + viz core (MCP + Flask + analytics)
- [ ] `bot050` — policy stakeholder graph (FastAPI)
- [ ] `bot100` — policy-research agent
- [ ] `web` — React frontend
- [ ] docs / CI / tooling

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor (no behaviour change)
- [ ] Docs / chore / CI

## Checklist

- [ ] Tests pass for the touched module(s) — `pytest` for backends, `npm test` for `web/` (see [CONTRIBUTING.md](../CONTRIBUTING.md))
- [ ] Lint clean for changed code — `ruff check` / `ruff format --check` (Python), `npm run lint` + `npm run typecheck` (frontend)
- [ ] Commits follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`, `ci:`)
- [ ] No secrets, credentials, or personal/machine-specific paths added
- [ ] No large data files committed — the multi-GB pipeline data stays gitignored
- [ ] Updated docs (`README.md` / `docs/architecture.md`) if behaviour or structure changed

## Related issues

<!-- e.g. Closes #123 -->
