import { describe, expect, it } from "vitest";

import { convertPrice, normalizeFxSelection, resolvePppFactor } from "./priceConversion";

const fxRates = {
  monthly_rates: {
    "2025-06": { CNY: 1, USD: 7, EUR: 8, AUD: 4.5 },
  },
  latest: { CNY: 1, USD: 7.2, EUR: 8.1, AUD: 4.6 },
  country_currency: {
    AU: "AUD",
    CN: "CNY",
    US: "USD",
    US_NADAC: "USD",
  },
};

const pppFactors = {
  CN: { "2023": 3.6, "2024": 3.5 },
  US: { "2024": 1 },
};

describe("resolvePppFactor", () => {
  it("falls back to the latest available PPP year", () => {
    expect(resolvePppFactor(pppFactors, "CN", "2025")).toBe(3.5);
  });

  it("maps US_NADAC to the US PPP factor", () => {
    expect(resolvePppFactor(pppFactors, "US_NADAC", "2026")).toBe(1);
  });
});

describe("convertPrice", () => {
  it("uses PPP factors for PPP mode even if a stale target currency is provided", () => {
    expect(
      convertPrice(35, "CNY", "CN", "2025", "06", "ppp", "USD", fxRates, pppFactors),
    ).toBeCloseTo(10);
  });

  it("uses historical FX only for historical mode", () => {
    expect(
      convertPrice(70, "CNY", "CN", "2025", "06", "historical", "USD", fxRates, pppFactors),
    ).toBeCloseTo(10);
  });
});

describe("normalizeFxSelection", () => {
  it("forces PPP mode to international dollars", () => {
    expect(normalizeFxSelection("ppp", "USD")).toEqual({
      fxMode: "ppp",
      targetCurrency: "INTL",
    });
  });

  it("leaves concrete currencies on FX modes", () => {
    expect(normalizeFxSelection("latest", "EUR")).toEqual({
      fxMode: "latest",
      targetCurrency: "EUR",
    });
  });
});
