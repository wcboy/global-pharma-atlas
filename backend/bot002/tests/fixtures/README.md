# `tests/fixtures/` — resolver + pricing sample fixtures

Small, git-tracked CSV samples used by upcoming **T15** (10 resolver-port
subagents) and **T16** (10 pricing-adapter-port subagents) to verify that
each new port reproduces the legacy behaviour row-for-row.

## Layout

```
tests/fixtures/
    resolver/<CC>_resolved_sample.csv   # 30 rows from db_build/02_resolvers/output/resolved_<CC>.csv
    pricing/<CC>_adapted_sample.csv     # same 30 rows + 9 adapter_* columns
```

`<CC>` is one of: AU, CN, DE, FR, IT, JP, KR, TW, UK, US.

## Column conventions

**`resolver/`** — identical to the source `resolved_<CC>.csv`, i.e. the input
country fields PLUS the ER (entity-resolver) output columns:

- `Drug_ID` — resolved drug identifier, or `UNMAPPED` / `TCM_UNMAPPED` / null.
- `Match_Type` — e.g. `ATC_Exact`, `LLM_Dict_INN_Direct`, `Unmatched`, …
- `Confidence` — float score produced by the resolver.
- `Matched_Name` — canonical drug name when resolved.
- `Conflict_Flag` — boolean conflict indicator.

**`pricing/`** — same 30 rows as the resolver fixture, with 9 extra columns
appended from the legacy `AdapterResult`:

| column | meaning |
|---|---|
| `adapter_price_raw`   | local-currency per-pack price (float / null) |
| `adapter_price_source`| source column name used for the price |
| `adapter_spec_value`  | normalized spec value (mg-equivalent or similar) |
| `adapter_spec_unit`   | `mg` / `ml` / `u` / `%` / `implicit_mg` / null |
| `adapter_spec_source` | source column for the spec |
| `adapter_is_liquid`   | liquid-formulation flag |
| `adapter_pack_size`   | pack quantity (>= 1.0) |
| `adapter_currency`    | ISO 4217 code |
| `adapter_warnings`    | JSON-string of warnings list (e.g. `"[]"`, `"[\"TW_ZERO_PRICE\"]"`) |

`price_semantics` is intentionally omitted (too verbose for a fixture).

## Sample selection rule

Per country, the generator reads the first 500 rows of `resolved_<CC>.csv`,
then picks **15 matched** rows (`Drug_ID` non-null and not `UNMAPPED`) + **15
unmatched** rows (`Drug_ID` null / `UNMAPPED`-variant, or `Match_Type`
starts with `Unmatched`). If either bucket has fewer than 15 entries in the
first 500, the generator backfills from the other bucket so the sample is
always 30 rows. Rows are written sorted by their original row index, making
the sample deterministic and reproducible.

## Regeneration

```bash
# Regenerate all 20 fixtures (10 resolver + 10 pricing):
.venv/bin/python tools/gen_fixtures.py

# Regenerate a single country:
.venv/bin/python tools/gen_fixtures.py --country JP

# Dry-run (print plan, write nothing):
.venv/bin/python tools/gen_fixtures.py --dry-run
```

## Size budget

Total `tests/fixtures/` is ~240 KB (budget: under 10 MB). No individual CSV
exceeds ~20 KB. Verify after regeneration with `du -sh tests/fixtures/` and
flag anything over 200 KB.
