import { describe, expect, it } from "vitest";

import type { ComparatorState } from "@/lib/comparatorContextValue";
import {
  buildCrossCountryTimelineExportOption,
  buildCrossCountryTimelineFilename,
  describeFxModeForExport,
} from "./chartExport";

const baseState: ComparatorState = {
  drugId: "Drug_3914",
  drugLabel: "Hydromorphone (Dilaudid-HP)",
  countries: ["AU", "UK"],
  brands: [],
  drugTypes: ["Originator"],
  provinces: [],
  fxMode: "ppp",
  targetCurrency: "INTL",
  itExf: false,
  ukPaf: false,
  analyzeCombo: false,
  splitByDrugType: false,
  showCnAvg: false,
  priceKindFilters: ["支付基准"],
  specUnit: "mg",
  dosageForm: "",
  routeGroup: "",
};

describe("describeFxModeForExport", () => {
  it("labels historical FX, latest FX, and PPP adjustments in Chinese", () => {
    expect(describeFxModeForExport("historical", "USD", "zh")).toContain("历史汇率");
    expect(describeFxModeForExport("latest", "USD", "zh")).toContain("最新汇率");
    expect(describeFxModeForExport("ppp", "INTL", "zh")).toContain("历史PPP");
  });
});

describe("buildCrossCountryTimelineFilename", () => {
  it("builds a stable PNG filename from drug, conversion mode, and timestamp", () => {
    expect(
      buildCrossCountryTimelineFilename(baseState, new Date("2026-05-14T09:08:00")),
    ).toBe("D2_BOT003_cross_country_timeline_Drug_3914_ppp_INTL_20260514_0908.png");
  });
});

describe("buildCrossCountryTimelineExportOption", () => {
  it("adds academic title, FX/PPP annotation, and a white export background", () => {
    const option = buildCrossCountryTimelineExportOption({
      baseOption: {
        legend: { data: ["Australia"] },
        grid: { top: 50, right: 24, bottom: 50, left: 65 },
        xAxis: { type: "category", data: ["2024-01"] },
        yAxis: { type: "value", name: "Unit Price" },
        series: [{ name: "Australia", type: "line", data: [1.23] }],
      },
      state: baseState,
      locale: "zh",
      generatedAt: new Date("2026-05-14T09:08:00"),
    });

    expect(option.backgroundColor).toBe("#ffffff");
    expect(option.title).toEqual(
      expect.objectContaining({
        text: "Cross-Country Price Timeline",
        subtext: expect.stringContaining("历史PPP"),
      }),
    );
    expect(option.graphic).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          type: "text",
          style: expect.objectContaining({
            text: expect.stringContaining("历史PPP"),
          }),
        }),
      ]),
    );
  });
});
