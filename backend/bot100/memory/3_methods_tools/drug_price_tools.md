# Drug Price Tool Context

The `drug_price_*` tools expose BOT003/BOT002 cross-country drug-price
capabilities through BOT100.

## Read Path

- `drug_price_search_drugs` finds `Drug_ID` candidates.
- `drug_price_get_filters`, `drug_price_get_pricing`, `drug_price_get_chart`,
  `drug_price_get_country_summary`, `drug_price_get_country_detail`,
  `drug_price_get_pivot`, `drug_price_explorer_schema`, and
  `drug_price_explorer_browse` mirror frontend-backed dashboard reads.
- `drug_price_get_fx_rates` and `drug_price_get_ppp_factors` expose the FX/PPP
  coefficients used by the comparator.
- `drug_price_query_warehouse` is SQL read-only and only accepts
  `SELECT / WITH / SHOW / DESCRIBE / PRAGMA`.

## Maintenance Path

1. `drug_price_sync_snapshot`
2. `drug_price_run_resolver`
3. `drug_price_run_pricing_adapter`
4. `drug_price_validate_contract`
5. `drug_price_merge_country` with approval

`drug_price_bootstrap_warehouse` is destructive and should only run during an
explicit rebuild window with `confirm=REBUILD_ALL`.
