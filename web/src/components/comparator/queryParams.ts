import type { ComparatorState } from "@/lib/comparatorContextValue";

interface BuildOptions {
  includeSplit?: boolean;
}

function appendMany(params: URLSearchParams, key: string, values: readonly string[]) {
  values.forEach((value) => {
    if (value) params.append(key, value);
  });
}

export function buildCrossCountryQueryParams(
  state: ComparatorState,
  options: BuildOptions = {},
): URLSearchParams {
  const params = new URLSearchParams();
  if (state.drugId) params.set("drug", state.drugId);
  appendMany(params, "country", state.countries);
  appendMany(params, "brand", state.brands);
  appendMany(params, "drug_type", state.drugTypes);
  appendMany(params, "province", state.provinces);
  appendMany(params, "price_kind", state.priceKindFilters);

  if (state.specUnit) params.set("spec_unit", state.specUnit);
  if (state.dosageForm) params.set("dosage_form", state.dosageForm);
  if (state.routeGroup) params.set("route_group", state.routeGroup);
  if (state.itExf) params.append("opt", "it_exf");
  if (state.ukPaf) params.append("opt", "uk_paf");
  if (state.analyzeCombo) params.set("analyze_combo", "true");
  if (options.includeSplit && state.splitByDrugType) {
    params.set("split_by_drug_type", "true");
  }
  return params;
}
