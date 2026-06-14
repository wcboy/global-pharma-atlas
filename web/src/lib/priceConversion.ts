export type FxMode = "raw" | "historical" | "latest" | "ppp";

export interface FxRatesData {
  monthly_rates: Record<string, Record<string, number>>;
  latest: Record<string, number>;
  country_currency: Record<string, string>;
}

export type PppData = Record<string, Record<string, number>>;

export function normalizeFxSelection(
  fxMode: FxMode,
  targetCurrency: string,
): { fxMode: FxMode; targetCurrency: string } {
  if (fxMode === "ppp") {
    return { fxMode, targetCurrency: "INTL" };
  }
  return { fxMode, targetCurrency: targetCurrency === "INTL" ? "USD" : targetCurrency };
}

export function resolvePppFactor(
  pppFactors: PppData | null,
  country: string,
  year: string,
): number | null {
  if (!pppFactors) return null;
  const data = pppFactors[country] ?? (country === "US_NADAC" ? pppFactors.US : undefined);
  if (!data) return null;

  const cleanYear = String(year).trim();
  if (!cleanYear) return null;
  const exact = data[cleanYear];
  if (exact != null) return exact;

  const years = Object.keys(data).sort();
  if (years.length === 0) return null;
  if (cleanYear < years[0]) return data[years[0]] ?? null;
  if (cleanYear > years[years.length - 1]) return data[years[years.length - 1]] ?? null;

  let previous = years[0];
  for (const candidate of years) {
    if (candidate > cleanYear) break;
    previous = candidate;
  }
  return data[previous] ?? null;
}

export function convertPrice(
  amount: number,
  currency: string,
  country: string,
  year: string,
  month: string,
  mode: FxMode,
  targetCurrency: string,
  fxRates: FxRatesData | null,
  pppFactors: PppData | null,
): number | null {
  if (mode === "raw") return amount;

  if (mode === "ppp") {
    const factor = resolvePppFactor(pppFactors, country, year);
    if (!factor || factor === 0) return null;
    return amount / factor;
  }

  if (!fxRates) return null;
  const rates = mode === "latest"
    ? fxRates.latest
    : fxRates.monthly_rates[`${year}-${month}`] || fxRates.latest;
  if (!rates) return null;

  const sourceCurrency = fxRates.country_currency[country] || currency;
  if (sourceCurrency === targetCurrency) return amount;

  const sourceRate = sourceCurrency === "CNY" ? 1 : rates[sourceCurrency];
  const targetRate = targetCurrency === "CNY" ? 1 : rates[targetCurrency];
  if (!sourceRate || !targetRate || targetRate === 0) return null;
  return (amount * sourceRate) / targetRate;
}
