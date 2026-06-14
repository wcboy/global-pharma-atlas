import type { ComparatorState } from "@/lib/comparatorContextValue";
import { normalizeFxSelection } from "@/lib/priceConversion";

export interface CrossCountryExportPayload {
  drugId: string | null;
  drugLabel: string;
  countries: string[];
  brands: string[];
  drugTypes: string[];
  provinces: string[];
  fxMode: ComparatorState["fxMode"];
  targetCurrency: string;
  itExf: boolean;
  ukPaf: boolean;
  analyzeCombo: boolean;
  splitByDrugType: boolean;
  showCnAvg: boolean;
  priceKindFilters: ComparatorState["priceKindFilters"];
  specUnit: string;
  dosageForm: string;
  routeGroup: string;
}

export function buildCrossCountryExportPayload(
  state: ComparatorState,
): CrossCountryExportPayload {
  const fx = normalizeFxSelection(state.fxMode, state.targetCurrency);
  return {
    drugId: state.drugId,
    drugLabel: state.drugLabel,
    countries: [...state.countries],
    brands: [...state.brands],
    drugTypes: [...state.drugTypes],
    provinces: [...state.provinces],
    fxMode: fx.fxMode,
    targetCurrency: fx.targetCurrency,
    itExf: state.itExf,
    ukPaf: state.ukPaf,
    analyzeCombo: state.analyzeCombo,
    splitByDrugType: state.splitByDrugType,
    showCnAvg: state.showCnAvg,
    priceKindFilters: [...state.priceKindFilters],
    specUnit: state.specUnit,
    dosageForm: state.dosageForm,
    routeGroup: state.routeGroup,
  };
}
