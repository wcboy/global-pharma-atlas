import { describe, expect, it } from "vitest";

import type { ComparatorState } from "@/lib/comparatorContextValue";
import { buildCrossCountryQueryParams } from "./queryParams";

const state: ComparatorState = {
  drugId: "Drug_3914",
  drugLabel: "Hydromorphone (Dilaudid-HP)",
  countries: ["AU", "CN"],
  brands: ["Dilaudid"],
  drugTypes: ["Originator"],
  provinces: ["上海"],
  fxMode: "historical",
  targetCurrency: "USD",
  itExf: true,
  ukPaf: true,
  analyzeCombo: true,
  splitByDrugType: true,
  showCnAvg: true,
  priceKindFilters: ["出厂价", "挂网价"],
  specUnit: "mg",
  dosageForm: "TAB",
  routeGroup: "Oral",
};

describe("buildCrossCountryQueryParams", () => {
  it("serializes rendered Cross-Country filters for chart requests", () => {
    const params = buildCrossCountryQueryParams(state, { includeSplit: true });

    expect(params.get("drug")).toBe("Drug_3914");
    expect(params.getAll("country")).toEqual(["AU", "CN"]);
    expect(params.getAll("brand")).toEqual(["Dilaudid"]);
    expect(params.getAll("drug_type")).toEqual(["Originator"]);
    expect(params.getAll("province")).toEqual(["上海"]);
    expect(params.getAll("price_kind")).toEqual(["出厂价", "挂网价"]);
    expect(params.get("spec_unit")).toBe("mg");
    expect(params.get("dosage_form")).toBe("TAB");
    expect(params.get("route_group")).toBe("Oral");
    expect(params.getAll("opt")).toEqual(["it_exf", "uk_paf"]);
    expect(params.get("analyze_combo")).toBe("true");
    expect(params.get("split_by_drug_type")).toBe("true");
  });
});
