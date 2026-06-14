import { describe, expect, it } from "vitest";

import type { ComparatorState } from "@/lib/comparatorContextValue";
import { buildCrossCountryExportPayload } from "./exportPayload";

const baseState: ComparatorState = {
  drugId: "Drug_3914",
  drugLabel: "Hydromorphone (Dilaudid-HP)",
  countries: ["AU", "UK"],
  brands: [],
  drugTypes: ["Originator"],
  provinces: ["上海"],
  fxMode: "historical",
  targetCurrency: "USD",
  itExf: true,
  ukPaf: true,
  analyzeCombo: false,
  splitByDrugType: true,
  showCnAvg: true,
  priceKindFilters: ["支付基准", "出厂价"],
  specUnit: "mg",
  dosageForm: "TAB",
  routeGroup: "Oral",
};

describe("buildCrossCountryExportPayload", () => {
  it("copies all Cross-Country filter state into the export request body", () => {
    expect(buildCrossCountryExportPayload(baseState)).toEqual({
      drugId: "Drug_3914",
      drugLabel: "Hydromorphone (Dilaudid-HP)",
      countries: ["AU", "UK"],
      brands: [],
      drugTypes: ["Originator"],
      provinces: ["上海"],
      fxMode: "historical",
      targetCurrency: "USD",
      itExf: true,
      ukPaf: true,
      analyzeCombo: false,
      splitByDrugType: true,
      showCnAvg: true,
      priceKindFilters: ["支付基准", "出厂价"],
      specUnit: "mg",
      dosageForm: "TAB",
      routeGroup: "Oral",
    });
  });
});
