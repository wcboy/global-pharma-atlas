/**
 * Typed helpers for dashboard `fetch()` calls.
 *
 * All calls go through `apiFetch<T>()` from `@/lib/http` which adds:
 *   - a 30s default timeout (so a hung Flask doesn't lock the UI in
 *     a permanent loading spinner),
 *   - a single retry on transient 5xx for idempotent GET endpoints,
 *   - structured `ApiError`s carrying `status`/`reason` so the UI can
 *     react to the warehouse-503 envelope shipped in T2.3.
 *
 * HTTP surfaces are grouped by **Price Database** sub-tab in
 * `src/lib/priceDatabaseTabs.ts` (`PRICE_DB_TAB_API_ROUTES`).
 */
import { apiFetch } from '@/lib/http';

export interface SearchResult {
  drug_id: string;
  generic_name_en: string;
  generic_name_cn: string;
  brand_name_global: string;
  atc_code: string;
  match_source?: string;
  match_detail?: string | null;
}

export interface DrugMeta {
  drug_id: string;
  generic_name_en: string;
  generic_name_cn: string;
  brand_name_global: string;
  atc_code: string;
  ddd: number | null;
  ddd_uom: string | null;
  manufacturer: string | null;
  country_counts: Record<string, number>;
  country_year_ranges?: Record<string, { min_year: number; max_year: number }>;
}

export interface TimelinePoint {
  Year: number;
  Month: number | null;
  median_price: number;
  series_key?: string;
  series_label?: string;
  record_count?: number;
  Currency?: string | null;
  Normalized_Spec_Value?: number | null;
  Normalized_Spec_Unit?: string | null;
  Dosage_Form_Std?: string | null;
  Route_Group?: string | null;
  Comparable_Unit?: string | null;
  Quote_Unit?: string | null;
  Normalization_Strategy?: string | null;
  Quote_Category?: string | null;
}

// Drug search (Omnibar typeahead).
// Accepts an AbortSignal so the Omnibar can cancel stale searches when the
// user keeps typing — every keystroke restarts the debounce.
export async function searchDrugs(
  query: string,
  opts: { signal?: AbortSignal } = {},
): Promise<SearchResult[]> {
  if (!query || query.length < 2) return [];
  return apiFetch<SearchResult[]>(`/api/search?q=${encodeURIComponent(query)}`, {
    signal: opts.signal,
  });
}

// Drug metadata
export async function fetchDrugMeta(drugId: string): Promise<DrugMeta> {
  return apiFetch<DrugMeta>(`/api/drug/${encodeURIComponent(drugId)}`);
}

// Absolute timeline (single country)
export async function fetchAbsoluteTimeline(
  drugId: string, country: string
): Promise<{ drug_id: string; country: string; data: TimelinePoint[] }> {
  return apiFetch<{ drug_id: string; country: string; data: TimelinePoint[] }>(
    `/api/metrics/absolute_timeline?drug_id=${encodeURIComponent(drugId)}&country=${encodeURIComponent(country)}`,
  );
}

/**
 * CN-specific: Build active-only timeline from Detail_CN data.
 * Fetches detail rows for years 2019–2025, filters to active regions
 * (CN_transaction_status_202506 contains '活跃区' but NOT '不活跃区'),
 * and computes per-year median Unit_Price_Raw on the frontend.
 */
export async function fetchCNActiveTimeline(
  drugId: string
): Promise<{ drug_id: string; country: string; data: TimelinePoint[] }> {
  const START_YEAR = 2019;
  const END_YEAR = 2025;
  const years = Array.from({ length: END_YEAR - START_YEAR + 1 }, (_, i) => START_YEAR + i);

  // Per-row shape we care about — pricing.py returns Detail_CN rows merged
  // with Fact_Pricing core columns. We only read two fields and tolerate
  // the rest of the shape via unknown.
  interface CNDetailRow {
    CN_transaction_status_202506?: string | null;
    Unit_Price_Raw?: number | null;
  }

  // Fetch detail data for each year in parallel
  const yearResults = await Promise.allSettled(
    years.map(async (year) => {
      try {
        const json = await apiFetch<{ data?: CNDetailRow[] }>(
          `/api/country/CN/detail?drug_id=${encodeURIComponent(drugId)}&year=${year}&limit=5000`,
        );
        return { year, rows: json.data || [] };
      } catch {
        return { year, rows: [] as CNDetailRow[] };
      }
    })
  );

  // Flatten and filter: active-only records
  const allActiveRows: { year: number; price: number }[] = [];

  for (const result of yearResults) {
    if (result.status !== 'fulfilled') continue;
    const { year, rows } = result.value;
    for (const row of rows) {
      const status = String(row.CN_transaction_status_202506 || '');
      const isActive = status.includes('活跃区') && !status.includes('不活跃区');
      const price = row.Unit_Price_Raw;
      if (isActive && price != null && price > 0) {
        allActiveRows.push({ year, price });
      }
    }
  }

  // Group by year and compute median
  const byYear = new Map<number, number[]>();
  for (const r of allActiveRows) {
    if (!byYear.has(r.year)) byYear.set(r.year, []);
    byYear.get(r.year)!.push(r.price);
  }

  const data: TimelinePoint[] = [];
  for (const [year, prices] of Array.from(byYear.entries()).sort((a, b) => a[0] - b[0])) {
    prices.sort((a, b) => a - b);
    const mid = Math.floor(prices.length / 2);
    const median = prices.length % 2 === 0
      ? (prices[mid - 1] + prices[mid]) / 2
      : prices[mid];
    data.push({ Year: year, Month: null, median_price: median });
  }

  return { drug_id: drugId, country: 'CN', data };
}

// --- Phase 5: Country Detail APIs ---

export interface UKTariffCategory {
  category: string | null;
  record_count: number;
  median_price_gbp: number | null;
  min_price_gbp: number | null;
  max_price_gbp: number | null;
  concession_count: number;
  median_paf_adjusted: number | null;
}

export async function fetchUKTariffSummary(
  drugId: string, year: number = 2024
): Promise<{ drug_id: string; year: number; categories: UKTariffCategory[] }> {
  return apiFetch<{ drug_id: string; year: number; categories: UKTariffCategory[] }>(
    `/api/country/UK/tariff_summary?drug_id=${encodeURIComponent(drugId)}&year=${year}`,
  );
}
export interface CNCategory {
  formation_type: string | null;
  count: number;
  median_price: number | null;
  min_price: number | null;
  max_price: number | null;
}

export interface CNStats {
  total_records: number;
  active_records: number;
  inactive_records: number;
  median_province_count: number | null;
  max_province_count: number | null;
  median_price_cny: number | null;
  min_price_cny: number | null;
  max_price_cny: number | null;
  first_rise_count: number;
  red_label_count: number;
  yellow_label_count: number;
  national_avg_price: number | null;
  price_dispersion_ratio: number | null;
  yoy_change_pct: number | null;
  prev_year_median: number | null;
}

export async function fetchCNSummary(
  drugId: string, year: number = 2024
): Promise<{ drug_id: string; year: number; stats: CNStats; formations: CNCategory[] }> {
  return apiFetch<{ drug_id: string; year: number; stats: CNStats; formations: CNCategory[] }>(
    `/api/country/CN/summary?drug_id=${encodeURIComponent(drugId)}&year=${year}`,
  );
}

export interface CNProvinceData {
  province: string;
  record_count: number;
  median_price: number | null;
  min_price: number | null;
  max_price: number | null;
  active_count: number;
}

export async function fetchCNProvinces(
  drugId: string, year: number = 2024
): Promise<{ drug_id: string; year: number; provinces: CNProvinceData[] }> {
  return apiFetch<{ drug_id: string; year: number; provinces: CNProvinceData[] }>(
    `/api/country/CN/provinces?drug_id=${encodeURIComponent(drugId)}&year=${year}`,
  );
}

// --- Generic country summary fetch (DE/IT/FR/AU/JP/KR/TW/US) ---
export async function fetchCountrySummary(
  country: string, drugId: string, year: number = 2024,
  extraParams?: Record<string, string[]>
): Promise<Record<string, unknown>> {
  const params = new URLSearchParams();
  params.set('drug_id', drugId);
  params.set('year', String(year));
  if (extraParams) {
    Object.entries(extraParams).forEach(([key, values]) => {
      values.forEach(v => params.append(key, v));
    });
  }
  return apiFetch<Record<string, unknown>>(
    `/api/country/${country}/summary?${params}`,
  );
}
