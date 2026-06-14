/**
 * Browse3DSurface — top-of-page 3D price-time-drug curves for the
 * Price Data Explorer's "Browse Data" tab.
 *
 * Axes (per goal):
 *   x = adaptive Year (origin = earliest year present in the result set)
 *   y = drug rank index (drugs sorted DESC by their initial-year price,
 *       so the visible curve bundle descends along +y)
 *   z = comparable unit price in the country's native currency
 *       (Price_Per_DDD where available; falls back to Unit_Price_Raw —
 *        backend reports which via `metric` field). z-axis auto-fits the
 *        currently visible data range (post-filter).
 *
 * Renders one `line3D` series per drug — singular `line3D` is the
 * cartesian3D-native series; the plural `lines3D` only supports globe /
 * geo3D in echarts-gl 2.0.9, which is why an earlier surface3D / lines3D
 * attempt failed silently.
 *
 * In-chart controls let the user reshape the view without re-querying:
 *   – Year range (two sliders, one per bound)
 *   – Price range (two sliders, one per bound)
 *   – Drug multi-select (search + checkbox list)
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import ReactECharts from 'echarts-for-react';
import 'echarts-gl'; // side-effect: registers line3D / scatter3D / grid3D

import { apiUrl } from '@/lib/apiBase';
import { buildSmoothPriceCurveCoords } from './smoothPriceCurve';

interface Browse3DSurfaceProps {
  country: string;
  search?: string;
  drugType?: string;
  /** Max drugs to render; 0 = no cap (backend hard-limit is 2000). */
  limit?: number;
}

interface DrugPoint {
  year: number;
  price: number;
  record_count: number;
}

interface DrugRow {
  drug_id: string;
  label: string;
  generic_name_cn: string | null;
  generic_name_en: string | null;
  initial_year: number;
  initial_price: number;
  rank: number;
  points: DrugPoint[];
}

interface Timeseries3DResponse {
  country: string;
  country_label: string;
  currency: string | null;
  metric: 'Price_Per_DDD' | 'Unit_Price_Raw';
  metric_label: string;
  year_min: number | null;
  year_max: number | null;
  total_drugs: number;
  drugs: DrugRow[];
}

interface DataState {
  queryKey: string;
  payload: Timeseries3DResponse;
}

interface ScopedState<T> {
  queryKey: string;
  value: T;
}

/** Range computed from the loaded data — used as slider absolute bounds. */
interface DataBounds {
  yearMin: number;
  yearMax: number;
  priceMin: number;
  priceMax: number;
}

function computeBounds(data: Timeseries3DResponse): DataBounds | null {
  if (!data.drugs.length || data.year_min == null || data.year_max == null) return null;
  let pMin = Number.POSITIVE_INFINITY;
  let pMax = Number.NEGATIVE_INFINITY;
  for (const d of data.drugs) {
    for (const p of d.points) {
      if (p.price < pMin) pMin = p.price;
      if (p.price > pMax) pMax = p.price;
    }
  }
  if (!isFinite(pMin) || !isFinite(pMax)) return null;
  return { yearMin: data.year_min, yearMax: data.year_max, priceMin: pMin, priceMax: pMax };
}

export function Browse3DSurface({ country, search, drugType, limit = 200 }: Browse3DSurfaceProps) {
  const queryKey = useMemo(
    () => JSON.stringify({ country, search: search ?? '', drugType: drugType ?? '', limit }),
    [country, search, drugType, limit],
  );
  const [dataState, setDataState] = useState<DataState | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Range / selection state. null = "no manual override, use data defaults".
  const [yearRangeState, setYearRangeState] = useState<ScopedState<[number, number]> | null>(null);
  const [priceRangeState, setPriceRangeState] = useState<ScopedState<[number, number]> | null>(null);
  const [selectedDrugIdsState, setSelectedDrugIdsState] = useState<ScopedState<Set<string>> | null>(null);
  const [drugSearchState, setDrugSearchState] = useState<ScopedState<string> | null>(null);

  const data = dataState?.queryKey === queryKey ? dataState.payload : null;
  const yearRange = yearRangeState?.queryKey === queryKey ? yearRangeState.value : null;
  const priceRange = priceRangeState?.queryKey === queryKey ? priceRangeState.value : null;
  const selectedDrugIds = selectedDrugIdsState?.queryKey === queryKey ? selectedDrugIdsState.value : null;
  const drugSearch = drugSearchState?.queryKey === queryKey ? drugSearchState.value : '';

  const setYearRange = useCallback(
    (next: [number, number] | null) => {
      setYearRangeState(next ? { queryKey, value: next } : null);
    },
    [queryKey],
  );
  const setPriceRange = useCallback(
    (next: [number, number] | null) => {
      setPriceRangeState(next ? { queryKey, value: next } : null);
    },
    [queryKey],
  );
  const setSelectedDrugIds = useCallback(
    (next: Set<string> | null) => {
      setSelectedDrugIdsState(next ? { queryKey, value: next } : null);
    },
    [queryKey],
  );
  const setDrugSearch = useCallback(
    (next: string) => {
      setDrugSearchState(next ? { queryKey, value: next } : null);
    },
    [queryKey],
  );

  // ── Fetch on filter change ─────────────────────────────────────────────
  const fetchData = useCallback(() => {
    if (!country) return;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ country });
    if (search) params.set('search', search);
    if (drugType) params.set('drug_type', drugType);
    if (limit > 0) params.set('limit', String(limit));

    fetch(apiUrl(`/api/explorer/timeseries_3d?${params}`))
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: Timeseries3DResponse) => {
        setDataState({ queryKey, payload: d });
        setLoading(false);
      })
      .catch(e => {
        setError(String(e?.message ?? e));
        setDataState(null);
        setLoading(false);
      });
  }, [country, search, drugType, limit, queryKey]);

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) fetchData();
    });
    return () => {
      cancelled = true;
    };
  }, [fetchData]);

  // Data-wide bounds (independent of current filters).
  const bounds = useMemo(() => (data ? computeBounds(data) : null), [data]);

  // Effective range values — fall back to data bounds when state is null.
  const effYearRange: [number, number] | null = useMemo(
    () => (yearRange ?? (bounds ? [bounds.yearMin, bounds.yearMax] : null)),
    [yearRange, bounds],
  );
  const effPriceRange: [number, number] | null = useMemo(
    () => (priceRange ?? (bounds ? [bounds.priceMin, bounds.priceMax] : null)),
    [priceRange, bounds],
  );
  const effSelected: Set<string> | null = useMemo(
    () => (selectedDrugIds ?? (data ? new Set(data.drugs.map(d => d.drug_id)) : null)),
    [selectedDrugIds, data],
  );

  // ── Build ECharts option ───────────────────────────────────────────────
  const option = useMemo(() => {
    if (!data || !bounds || !effYearRange || !effPriceRange || !effSelected) return null;

    const [yrLo, yrHi] = effYearRange;
    const [pLo, pHi] = effPriceRange;

    // Filter visible drugs: respect explicit selection + drop drugs whose
    // every point falls outside the price/year window.
    const visibleDrugs = data.drugs.filter(d => {
      if (!effSelected.has(d.drug_id)) return false;
      return d.points.some(p => p.year >= yrLo && p.year <= yrHi && p.price >= pLo && p.price <= pHi);
    });
    if (visibleDrugs.length === 0) {
      return { __empty: true };
    }

    // Stable rank index inside the visible subset so y is 0..N-1.
    const lineSeriesData: { coords: number[][]; rankIdx: number; label: string }[] = [];
    const scatterPoints: (number | string)[][] = [];
    let zSeenMin = Number.POSITIVE_INFINITY;
    let zSeenMax = Number.NEGATIVE_INFINITY;

    visibleDrugs.forEach((drug, rankIdx) => {
      // Sort + clip to year window. The line uses dense monotone interpolation
      // between observations instead of duplicate-year coordinates that create
      // a staircase.
      const sorted = [...drug.points]
        .filter(p => p.year >= yrLo && p.year <= yrHi)
        .sort((a, b) => a.year - b.year);
      if (sorted.length === 0) return;

      const coords = buildSmoothPriceCurveCoords(sorted, rankIdx, [yrLo, yrHi]);

      if (coords.length >= 2) {
        lineSeriesData.push({ coords, rankIdx, label: drug.label });
      }
      for (const p of sorted) {
        scatterPoints.push([p.year, rankIdx, p.price, drug.label]);
        if (p.price < zSeenMin) zSeenMin = p.price;
        if (p.price > zSeenMax) zSeenMax = p.price;
      }
    });

    // z-axis range: clamp to user-selected price window, but if the user has
    // never moved the slider (effPriceRange === data bounds), tighten to the
    // actually-seen z values so we don't waste height on empty headroom.
    let zAxisMin = pLo;
    let zAxisMax = pHi;
    const usingDefaultPrice =
      priceRange === null ||
      (priceRange[0] === bounds.priceMin && priceRange[1] === bounds.priceMax);
    if (usingDefaultPrice && isFinite(zSeenMin) && isFinite(zSeenMax)) {
      zAxisMin = zSeenMin;
      zAxisMax = zSeenMax;
    }
    // Avoid degenerate zero-thickness z range
    if (zAxisMin === zAxisMax) zAxisMax = zAxisMin + 1;

    const lineColor = (rankIdx: number) => {
      const t = visibleDrugs.length <= 1 ? 0 : rankIdx / (visibleDrugs.length - 1);
      const hue = t * 240;
      return `hsl(${hue.toFixed(1)}, 62%, 48%)`;
    };

    const showYLabels = visibleDrugs.length <= 50;
    const currency = data.currency || '';
    const zAxisName = `Price${currency ? ` (${currency})` : ''} — ${data.metric_label}`;

    return {
      tooltip: {
        trigger: 'item',
        backgroundColor: 'rgba(255,255,255,0.96)',
        borderColor: '#b1b3a9',
        textStyle: { color: '#31332c', fontSize: 12 },
        formatter: (p: { value: (number | string)[] }) => {
          const [yr, ri, price, label] = p.value;
          const drug = visibleDrugs[Number(ri)];
          const name = label ?? drug?.label ?? `Rank ${ri}`;
          return `<b>${name}</b><br/>${yr} · ${Number(price).toLocaleString(undefined, {
            maximumFractionDigits: 4,
          })} ${currency}`;
        },
      },
      xAxis3D: {
        type: 'value',
        name: 'Year',
        min: yrLo,
        max: yrHi,
        minInterval: 1,
        nameTextStyle: { color: '#5e6058', fontSize: 11 },
        axisLabel: { color: '#8c8f85', fontSize: 10, formatter: (v: number) => String(v) },
        axisLine: { lineStyle: { color: '#b1b3a9' } },
        splitLine: { lineStyle: { color: '#b1b3a9', opacity: 0.2 } },
      },
      yAxis3D: {
        type: 'value',
        name: `Drug rank (${visibleDrugs.length})`,
        min: 0,
        max: Math.max(visibleDrugs.length - 1, 1),
        nameTextStyle: { color: '#5e6058', fontSize: 11 },
        axisLabel: {
          show: showYLabels,
          color: '#8c8f85',
          fontSize: 10,
          formatter: (v: number) => {
            const idx = Math.round(v);
            const d = visibleDrugs[idx];
            if (!d) return '';
            return d.label.length > 14 ? d.label.slice(0, 13) + '…' : d.label;
          },
        },
        axisLine: { lineStyle: { color: '#b1b3a9' } },
        splitLine: { lineStyle: { color: '#b1b3a9', opacity: 0.15 } },
      },
      zAxis3D: {
        type: 'value',
        name: zAxisName,
        min: zAxisMin,
        max: zAxisMax,
        nameTextStyle: { color: '#5e6058', fontSize: 11 },
        axisLabel: {
          color: '#8c8f85',
          fontSize: 10,
          formatter: (v: number) => {
            if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
            if (Math.abs(v) >= 1e3) return `${(v / 1e3).toFixed(0)}K`;
            return String(v);
          },
        },
        axisLine: { lineStyle: { color: '#b1b3a9' } },
        splitLine: { lineStyle: { color: '#b1b3a9', opacity: 0.2 } },
      },
      grid3D: {
        boxWidth: 220,
        boxDepth: 120,
        boxHeight: 90,
        viewControl: {
          projection: 'perspective',
          autoRotate: false,
          autoRotateAfterStill: 0,
          distance: 240,
          alpha: 22,
          beta: 35,
          minDistance: 80,
          maxDistance: 600,
        },
        light: {
          main: { intensity: 1.15, shadow: false },
          ambient: { intensity: 0.4 },
        },
        environment: 'auto',
        axisPointer: { show: true, lineStyle: { color: '#565e71', opacity: 0.6 } },
      },
      series: [
        ...lineSeriesData.map(line => ({
          type: 'line3D',
          name: line.label,
          coordinateSystem: 'cartesian3D',
          grid3DIndex: 0,
          lineStyle: { width: 2, opacity: 0.85, color: lineColor(line.rankIdx) },
          silent: true,
          data: line.coords,
        })),
        {
          type: 'scatter3D',
          name: 'Raw observations',
          coordinateSystem: 'cartesian3D',
          grid3DIndex: 0,
          symbolSize: 5,
          itemStyle: { color: '#1d1d1b', opacity: 0.85 },
          data: scatterPoints,
        },
      ],
    };
  }, [data, bounds, effYearRange, effPriceRange, effSelected, priceRange]);

  // ── Filtered drug list (for the multi-select control's body) ──────────
  const drugListFiltered = useMemo(() => {
    if (!data) return [];
    const q = drugSearch.trim().toLowerCase();
    if (!q) return data.drugs;
    return data.drugs.filter(d =>
      d.label.toLowerCase().includes(q) ||
      d.drug_id.toLowerCase().includes(q) ||
      (d.generic_name_en ?? '').toLowerCase().includes(q),
    );
  }, [data, drugSearch]);

  const allSelected = data && effSelected && data.drugs.length === effSelected.size;

  // ── Render ─────────────────────────────────────────────────────────────
  return (
    <div className="glass-card p-5">
      <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
        <h3 className="text-sm font-semibold text-[#31332c] flex items-center gap-2">
          <span className="material-symbols-outlined text-[#565e71] text-base">stacks</span>
          3D Price Curves — one drug per line, time on x, price on z
        </h3>
        <div className="flex items-center gap-3 text-[10px] text-[#8c8f85]">
          {data && (
            <>
              <span className="tabular-nums font-medium text-[#565e71]">
                {effSelected ? effSelected.size : data.total_drugs}/{data.total_drugs} drugs
              </span>
              <span className="opacity-50">·</span>
              <span>
                {effYearRange ? `${effYearRange[0]} → ${effYearRange[1]}` : '— → —'}
              </span>
              <span className="opacity-50">·</span>
              <span>z: {data.metric_label}</span>
            </>
          )}
          {loading && (
            <span className="material-symbols-outlined text-sm animate-spin">
              progress_activity
            </span>
          )}
        </div>
      </div>

      {error && (
        <div className="h-[480px] flex flex-col items-center justify-center text-[#8c8f85] text-xs">
          <span className="material-symbols-outlined text-2xl mb-2 opacity-40">error</span>
          Failed to load 3D surface: {error}
        </div>
      )}

      {!error && !loading && data && data.total_drugs === 0 && (
        <div className="h-[480px] flex flex-col items-center justify-center text-[#8c8f85] text-xs">
          <span className="material-symbols-outlined text-2xl mb-2 opacity-40">deselect</span>
          No drugs match the current filters
        </div>
      )}

      {!error && option && !('__empty' in option) && (
        <ReactECharts
          option={option}
          style={{ height: 480, width: '100%' }}
          notMerge
          lazyUpdate
          opts={{ renderer: 'canvas' }}
        />
      )}
      {!error && option && '__empty' in option && (
        <div className="h-[480px] flex flex-col items-center justify-center text-[#8c8f85] text-xs">
          <span className="material-symbols-outlined text-2xl mb-2 opacity-40">filter_alt_off</span>
          Current range / drug selection leaves nothing to plot
        </div>
      )}

      {/* ── Range controls (X year, Z price, Y drug multi-select) ── */}
      {data && bounds && effYearRange && effPriceRange && effSelected && (
        <div className="mt-4 pt-4 border-t border-[#b1b3a9]/15 grid grid-cols-1 md:grid-cols-3 gap-5 text-[11px]">
          {/* X axis — Year range */}
          <RangeControl
            label="X · Year"
            absMin={bounds.yearMin}
            absMax={bounds.yearMax}
            value={effYearRange}
            step={1}
            onChange={setYearRange}
            onReset={() => setYearRange(null)}
            format={v => String(Math.round(v))}
          />

          {/* Z axis — Price range */}
          <RangeControl
            label={`Z · Price (${data.currency ?? ''})`}
            absMin={bounds.priceMin}
            absMax={bounds.priceMax}
            value={effPriceRange}
            step={pickStep(bounds.priceMax - bounds.priceMin)}
            onChange={setPriceRange}
            onReset={() => setPriceRange(null)}
            format={formatPrice}
          />

          {/* Y axis — Drug multi-select */}
          <div className="flex flex-col">
            <div className="flex items-baseline justify-between mb-1">
              <label className="font-label uppercase tracking-[0.12em] text-[#8c8f85] text-[10px]">
                Y · Drugs
              </label>
              <span className="text-[10px] text-[#b1b3a9] tabular-nums">
                {effSelected.size}/{data.drugs.length}
              </span>
            </div>
            <div className="flex gap-1 mb-1">
              <input
                value={drugSearch}
                onChange={e => setDrugSearch(e.target.value)}
                placeholder="Search drug…"
                className="flex-1 px-2 py-1 rounded border border-[#b1b3a9]/30 bg-white/70 text-[11px] focus:outline-none focus:border-[#565e71]/40"
              />
              <button
                onClick={() => setSelectedDrugIds(null)}
                className="px-2 py-1 rounded border border-[#b1b3a9]/30 text-[10px] text-[#5e6058] hover:bg-white/70"
                title="Reset selection"
              >
                {allSelected ? '✓ All' : 'All'}
              </button>
              <button
                onClick={() => setSelectedDrugIds(new Set())}
                className="px-2 py-1 rounded border border-[#b1b3a9]/30 text-[10px] text-[#5e6058] hover:bg-white/70"
              >
                None
              </button>
            </div>
            <div
              className="max-h-32 overflow-y-auto rounded border border-[#b1b3a9]/15 bg-white/50 px-2 py-1 custom-scrollbar"
              style={{ scrollbarGutter: 'stable' }}
            >
              {drugListFiltered.map(d => {
                const isSelected = effSelected.has(d.drug_id);
                return (
                  <label
                    key={d.drug_id}
                    className="flex items-center gap-2 py-0.5 text-[11px] cursor-pointer hover:bg-[#FDFCF7]/70"
                  >
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => {
                        const next = new Set(effSelected);
                        if (isSelected) next.delete(d.drug_id);
                        else next.add(d.drug_id);
                        setSelectedDrugIds(next);
                      }}
                      className="accent-[#31332c]"
                    />
                    <span className="text-[#5e6058] truncate">
                      <span className="text-[#b1b3a9] mr-1 tabular-nums">#{d.rank}</span>
                      {d.label}
                    </span>
                  </label>
                );
              })}
              {drugListFiltered.length === 0 && (
                <div className="text-[10px] text-[#b1b3a9] py-2 text-center">No drug matches.</div>
              )}
            </div>
          </div>
        </div>
      )}

      <p className="mt-3 text-[10px] text-[#b1b3a9] leading-snug">
        Each drug is one smoothed curve interpolating between observed yearly prices. Drugs
        are sorted by initial-year comparable price (descending), so the rank axis fades
        hot → cool from highest to lowest. Multi-spec records inside a single drug collapse
        via ingredient-weighted average (Price/DDD). Markers show the actual observation
        points. The three controls below tighten the x / z window and pick which drugs
        participate.
      </p>
    </div>
  );
}

// ─── Range slider (two thumbs as two independent <input type="range">) ────

interface RangeControlProps {
  label: string;
  absMin: number;
  absMax: number;
  value: [number, number];
  step: number;
  onChange: (next: [number, number]) => void;
  onReset: () => void;
  format: (v: number) => string;
}

function RangeControl({ label, absMin, absMax, value, step, onChange, onReset, format }: RangeControlProps) {
  const [lo, hi] = value;
  const isDefault = lo === absMin && hi === absMax;
  return (
    <div className="flex flex-col">
      <div className="flex items-baseline justify-between mb-1">
        <label className="font-label uppercase tracking-[0.12em] text-[#8c8f85] text-[10px]">
          {label}
        </label>
        <div className="flex items-center gap-2">
          <span className="tabular-nums text-[#565e71] text-[11px] font-medium">
            {format(lo)} – {format(hi)}
          </span>
          {!isDefault && (
            <button
              onClick={onReset}
              className="text-[9px] uppercase tracking-wide text-[#b1b3a9] hover:text-[#565e71]"
              title="Reset to full range"
            >
              reset
            </button>
          )}
        </div>
      </div>
      <div className="flex flex-col gap-1">
        <input
          type="range"
          min={absMin}
          max={absMax}
          step={step}
          value={lo}
          onChange={e => {
            const v = Math.min(Number(e.target.value), hi);
            onChange([v, hi]);
          }}
          className="w-full accent-[#E63946]"
          aria-label={`${label} lower bound`}
        />
        <input
          type="range"
          min={absMin}
          max={absMax}
          step={step}
          value={hi}
          onChange={e => {
            const v = Math.max(Number(e.target.value), lo);
            onChange([lo, v]);
          }}
          className="w-full accent-[#457B9D]"
          aria-label={`${label} upper bound`}
        />
      </div>
      <div className="flex justify-between text-[9px] text-[#b1b3a9] tabular-nums mt-0.5">
        <span>{format(absMin)}</span>
        <span>{format(absMax)}</span>
      </div>
    </div>
  );
}

function pickStep(range: number): number {
  if (range <= 1) return 0.01;
  if (range <= 10) return 0.1;
  if (range <= 100) return 1;
  if (range <= 1000) return 5;
  if (range <= 10000) return 50;
  if (range <= 100000) return 500;
  return 1000;
}

function formatPrice(v: number): string {
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(2)}M`;
  if (Math.abs(v) >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
  if (Math.abs(v) >= 1) return v.toFixed(2);
  return v.toFixed(4);
}
