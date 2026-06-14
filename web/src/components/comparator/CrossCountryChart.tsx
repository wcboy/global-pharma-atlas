/**
 * CrossCountryChart — Multi-country time-series line chart using ECharts.
 * Shows median price per country with IQR band, FX/PPP conversion support.
 * Includes a derivative (rate-of-change) chart below.
 */
import { useState, useEffect, useMemo } from 'react';
import ReactECharts from 'echarts-for-react';
import { useComparator } from '@/lib/comparatorContextValue';
import { useLocale } from '@/lib/localeContext';

import { apiUrl } from '@/lib/apiBase';
import { convertPrice } from '@/lib/priceConversion';
import { countryMatchesPriceKindFilter } from '@/lib/priceSemantics';
import { buildCrossCountryQueryParams } from './queryParams';

const COUNTRY_COLORS: Record<string, string> = {
  AU: '#FF6B35', CA_BC: '#D62828', CN: '#E63946', DE: '#2D6A4F', FR: '#457B9D',
  IT: '#E76F51', JP: '#9B2335', KR: '#6D597A', TW: '#386641',
  UK: '#1D3557', US: '#264653',
  'AU - Originator': '#FF6B35', 'AU - Non-Originator': '#FFB088',
  'CA_BC - Originator': '#D62828', 'CA_BC - Non-Originator': '#F07167',
  'CN - Originator': '#E63946', 'CN - Non-Originator': '#F4A3A8',
  'DE - Originator': '#2D6A4F', 'DE - Non-Originator': '#95D5B2',
  'FR - Originator': '#457B9D', 'FR - Non-Originator': '#A8DADC',
  'IT - Originator': '#E76F51', 'IT - Non-Originator': '#F4A261',
  'JP - Originator': '#9B2335', 'JP - Non-Originator': '#C97B84',
  'KR - Originator': '#6D597A', 'KR - Non-Originator': '#B8B8D1',
  'TW - Originator': '#386641', 'TW - Non-Originator': '#A7C957',
  'UK - Originator': '#1D3557', 'UK - Non-Originator': '#6C8EBF',
  'US - Originator': '#264653', 'US - Non-Originator': '#647D87',
  CN_avg: '#FF1493',
};

interface SeriesPoint {
  period: string;
  median: number | null;
  p25: number | null;
  p75: number | null;
  min: number;
  max: number;
  count: number;
}

const EMPTY_CHART_DATA: Record<string, SeriesPoint[]> = {};
const EMPTY_CN_AVG_DATA: SeriesPoint[] = [];

interface ChartTooltipItem {
  axisValueLabel?: string;
  color?: string;
  seriesName: string;
  value?: number | string | null;
}

type LineSeriesOption = Record<string, unknown> & {
  name: string;
  data?: (number | null)[];
};

function isChartTooltipItems(params: unknown): params is ChartTooltipItem[] {
  return Array.isArray(params);
}

function numericTooltipValue(item: ChartTooltipItem): number {
  return typeof item.value === 'number' ? item.value : 0;
}

export function CrossCountryChart() {
  const { state, fxRates, pppFactors, filters } = useComparator();
  const { locale } = useLocale();
  const [chartData, setChartData] = useState<Record<string, SeriesPoint[]>>({});
  const [cnAvgData, setCnAvgData] = useState<SeriesPoint[]>([]);
  const [currencyMap, setCurrencyMap] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [showDerivative, setShowDerivative] = useState(true);
  const chartQuery = useMemo(() => {
    if (!state.drugId) return '';
    return buildCrossCountryQueryParams(state, { includeSplit: true }).toString();
  }, [state]);
  const shouldFetchCnAvg = Boolean(
    state.drugId &&
    state.showCnAvg &&
    countryMatchesPriceKindFilter('CN', state.priceKindFilters),
  );
  const cnAvgQuery = useMemo(() => {
    if (!shouldFetchCnAvg) return '';
    return buildCrossCountryQueryParams(state).toString();
  }, [shouldFetchCnAvg, state]);
  const visibleChartData = state.drugId ? chartData : EMPTY_CHART_DATA;
  const visibleCnAvgData = shouldFetchCnAvg ? cnAvgData : EMPTY_CN_AVG_DATA;

  // Fetch chart data when filters change
  useEffect(() => {
    if (!state.drugId || !chartQuery) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });

    fetch(apiUrl(`/api/chart?${chartQuery}`))
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(data => {
        if (cancelled) return;
        if (data && !data.error) {
          setChartData(data.series || {});
          setCurrencyMap(data.currency_map || {});
        } else {
          console.warn('Chart API error:', data?.error);
          setChartData({}); setCurrencyMap({});
        }
      })
      .catch(e => {
        if (!cancelled) {
          console.error('Chart data fetch failed:', e);
          setChartData({});
          setCurrencyMap({});
        }
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [state.drugId, chartQuery]);

  // Fetch CN average overlay
  useEffect(() => {
    if (!shouldFetchCnAvg || !cnAvgQuery) return;
    let cancelled = false;

    fetch(apiUrl(`/api/cn_average?${cnAvgQuery}`))
      .then(r => r.json())
      .then(data => { if (!cancelled) setCnAvgData(data.series || []); })
      .catch(() => { if (!cancelled) setCnAvgData([]); });
    return () => { cancelled = true; };
  }, [shouldFetchCnAvg, cnAvgQuery]);

  // Build ECharts option
  const { option, xData: xDataRef, convertedDataMap } = useMemo(() => {
    const allPeriods = new Set<string>();
    Object.values(visibleChartData).forEach(pts => pts.forEach(p => allPeriods.add(p.period)));
    if (visibleCnAvgData.length > 0) visibleCnAvgData.forEach(p => allPeriods.add(p.period));
    const xData = Array.from(allPeriods).sort();

    if (xData.length === 0) return { option: null, xData: [], convertedDataMap: new Map() };

    const series: LineSeriesOption[] = [];
    const legendData: string[] = [];
    // Store converted data for derivative computation
    const convertedDataMap = new Map<string, Map<string, number>>();

    Object.entries(visibleChartData).forEach(([countryKey, points]) => {
      const label = filters?.countryLabels[countryKey] || countryKey;
      legendData.push(label);
      const color = COUNTRY_COLORS[countryKey] || '#888';
      const currency = currencyMap[countryKey] || '';
      const baseCountry = countryKey.split(' - ')[0];

      // Convert prices if needed
      const convertedPoints = points.map(p => {
        const [y, m] = p.period.split('-');
        if (state.fxMode === 'raw') return p;
        const med = p.median == null ? null : convertPrice(p.median, currency, baseCountry, y, m, state.fxMode, state.targetCurrency, fxRates, pppFactors);
        const p25 = p.p25 == null ? null : convertPrice(p.p25, currency, baseCountry, y, m, state.fxMode, state.targetCurrency, fxRates, pppFactors);
        const p75 = p.p75 == null ? null : convertPrice(p.p75, currency, baseCountry, y, m, state.fxMode, state.targetCurrency, fxRates, pppFactors);
        return { ...p, median: med, p25, p75 };
      });

      const periodMap = new Map(convertedPoints.map(p => [p.period, p]));

      // Store for derivative
      const medianMap = new Map<string, number>();
      convertedPoints.forEach(p => { if (p.median != null) medianMap.set(p.period, p.median); });
      convertedDataMap.set(countryKey, medianMap);

      // Median line — connectNulls makes the line continuous
      series.push({
        name: label,
        type: 'line',
        data: xData.map(x => periodMap.get(x)?.median ?? null),
        connectNulls: true,
        smooth: 0.3,
        symbol: 'circle',
        symbolSize: 4,
        showSymbol: false,
        lineStyle: { width: 2.5, color },
        itemStyle: { color },
        emphasis: {
          focus: 'series',
          lineStyle: { width: 4 },
          itemStyle: { borderWidth: 2, borderColor: '#fff', shadowBlur: 8, shadowColor: color },
        },
        blur: {
          lineStyle: { width: 1, opacity: 0.2 },
          itemStyle: { opacity: 0.15 },
        },
      });

      // IQR band (area between p25 and p75)
      series.push({
        name: `${label} IQR`,
        type: 'line',
        data: xData.map(x => periodMap.get(x)?.p75 ?? null),
        connectNulls: true,
        smooth: 0.3,
        symbol: 'none',
        lineStyle: { width: 0 },
        areaStyle: { color, opacity: 0.06 },
        stack: `iqr-${countryKey}`,
        silent: true,
        emphasis: { focus: 'series' },
        blur: { areaStyle: { opacity: 0.01 } },
      });
      series.push({
        name: `${label} IQR-low`,
        type: 'line',
        data: xData.map(x => periodMap.get(x)?.p25 ?? null),
        connectNulls: true,
        smooth: 0.3,
        symbol: 'none',
        lineStyle: { width: 0 },
        areaStyle: { color: 'transparent' },
        stack: `iqr-${countryKey}`,
        silent: true,
        emphasis: { focus: 'series' },
      });
    });

    const convertedCnAvgData = visibleCnAvgData.map(p => {
      const [y, m] = p.period.split('-');
      if (state.fxMode === 'raw') return p;
      const med = p.median == null ? null : convertPrice(p.median, 'CNY', 'CN', y, m, state.fxMode, state.targetCurrency, fxRates, pppFactors);
      const p25 = p.p25 == null ? null : convertPrice(p.p25, 'CNY', 'CN', y, m, state.fxMode, state.targetCurrency, fxRates, pppFactors);
      const p75 = p.p75 == null ? null : convertPrice(p.p75, 'CNY', 'CN', y, m, state.fxMode, state.targetCurrency, fxRates, pppFactors);
      return { ...p, median: med, p25, p75 };
    });

    // CN average overlay
    if (state.showCnAvg && convertedCnAvgData.length > 0) {
      const label = locale === 'zh' ? 'CN 省均价' : 'CN Avg';
      legendData.push(label);
      const periodMap = new Map(convertedCnAvgData.map(p => [p.period, p]));
      series.push({
        name: label,
        type: 'line',
        data: xData.map(x => periodMap.get(x)?.median ?? null),
        connectNulls: true,
        smooth: 0.3,
        symbol: 'diamond',
        symbolSize: 5,
        showSymbol: false,
        lineStyle: { width: 2, color: COUNTRY_COLORS.CN_avg, type: 'dashed' },
        itemStyle: { color: COUNTRY_COLORS.CN_avg },
        emphasis: {
          focus: 'series',
          lineStyle: { width: 3.5 },
        },
        blur: { lineStyle: { width: 1, opacity: 0.2 } },
      });
    }

    // Only show main series in legend (filter out IQR helper series)
    const legendDataFiltered = legendData;

    // Y-axis label
    let yLabel = locale === 'zh' ? '单价 (原始货币)' : 'Unit Price (raw currency)';
    if (state.fxMode === 'historical') yLabel = locale === 'zh' ? `单价 (${state.targetCurrency}, 历史汇率)` : `Unit Price (${state.targetCurrency}, historical FX)`;
    if (state.fxMode === 'latest') yLabel = locale === 'zh' ? `单价 (${state.targetCurrency}, 最新汇率)` : `Unit Price (${state.targetCurrency}, latest FX)`;
    if (state.fxMode === 'ppp') yLabel = state.targetCurrency === 'INTL'
      ? (locale === 'zh' ? '单价 (PPP国际元)' : 'Unit Price (PPP intl $)')
      : (locale === 'zh' ? `单价 (${state.targetCurrency}, PPP)` : `Unit Price (${state.targetCurrency}, PPP)`);

    const opt = {
      tooltip: {
        trigger: 'axis' as const,
        backgroundColor: 'rgba(255,255,255,0.97)',
        borderColor: '#e2e8f0',
        borderRadius: 12,
        padding: [10, 14],
        textStyle: { fontSize: 12, color: '#334155' },
        order: 'valueDesc' as const,
        formatter: (params: unknown) => {
          if (!isChartTooltipItems(params)) return '';
          const items = params.filter((p) =>
            p.value != null && !p.seriesName.includes('IQR')
          );
          if (items.length === 0) return '';
          let html = `<div style="font-weight:600;margin-bottom:6px;color:#1e293b">${items[0].axisValueLabel}</div>`;
          items.sort((a, b) => numericTooltipValue(b) - numericTooltipValue(a));
          items.forEach((item) => {
            html += `<div style="display:flex;align-items:center;gap:6px;margin:3px 0">
              <span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${item.color}"></span>
              <span style="flex:1;color:#475569">${item.seriesName}</span>
              <span style="font-weight:600;font-family:ui-monospace,monospace;color:#1e293b">${typeof item.value === 'number' ? item.value.toFixed(4) : item.value}</span>
            </div>`;
          });
          return html;
        },
        axisPointer: {
          type: 'cross' as const,
          label: {
            backgroundColor: '#6366f1',
            borderRadius: 4,
            padding: [4, 8],
            fontSize: 11,
          },
          crossStyle: { color: '#94a3b8', width: 1, type: 'dashed' },
          lineStyle: { color: '#c7d2fe', width: 1, type: 'dashed' },
          snap: true,
        },
      },
      legend: {
        data: legendDataFiltered,
        top: 0,
        left: 'center',
        type: 'scroll',
        itemGap: 16,
        itemWidth: 16,
        itemHeight: 10,
        textStyle: { fontSize: 11, color: '#64748b' },
        icon: 'roundRect',
        selector: false,
      },
      grid: { top: 50, right: 24, bottom: 50, left: 65, containLabel: false },
      xAxis: {
        type: 'category' as const,
        data: xData,
        boundaryGap: false,
        axisLabel: {
          fontSize: 10,
          rotate: xData.length > 24 ? 45 : 0,
          color: '#94a3b8',
          interval: xData.length > 48 ? Math.floor(xData.length / 12) : 'auto',
          hideOverlap: true,
        },
        axisLine: { lineStyle: { color: '#e2e8f0' } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value' as const,
        name: yLabel,
        nameTextStyle: { fontSize: 10, color: '#94a3b8', padding: [0, 0, 0, 0] },
        axisLabel: { fontSize: 10, color: '#94a3b8' },
        splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' as const } },
      },
      series,
      animation: true,
      animationDuration: 600,
      animationEasing: 'cubicInOut',
    };

    return { option: opt, xData, convertedDataMap };
  }, [visibleChartData, visibleCnAvgData, state, fxRates, pppFactors, filters, locale, currencyMap]);

  // Build derivative chart option — yearly rate of change
  const derivativeOption = useMemo(() => {
    if (!option || xDataRef.length < 2) return null;

    // Step 1: Aggregate monthly data → yearly averages per country
    const yearlyData = new Map<string, Map<string, { sum: number; count: number }>>();
    for (const [countryKey, medianMap] of convertedDataMap.entries()) {
      const yearMap = new Map<string, { sum: number; count: number }>();
      for (const [period, val] of medianMap.entries()) {
        const year = period.split('-')[0];
        const entry = yearMap.get(year) || { sum: 0, count: 0 };
        entry.sum += val;
        entry.count += 1;
        yearMap.set(year, entry);
      }
      yearlyData.set(countryKey, yearMap);
    }

    // Step 2: Collect all years and sort
    const allYears = new Set<string>();
    for (const yearMap of yearlyData.values()) {
      for (const y of yearMap.keys()) allYears.add(y);
    }
    const years = Array.from(allYears).sort();
    if (years.length < 2) return null;

    // Step 3: Compute year-over-year derivative per country
    const series: LineSeriesOption[] = [];
    const legendData: string[] = [];

    for (const [countryKey, yearMap] of yearlyData.entries()) {
      const label = filters?.countryLabels[countryKey] || countryKey;
      legendData.push(label);
      const color = COUNTRY_COLORS[countryKey] || '#888';

      const derivData: (number | null)[] = [];
      for (let i = 0; i < years.length; i++) {
        if (i === 0) { derivData.push(null); continue; }
        const curr = yearMap.get(years[i]);
        const prev = yearMap.get(years[i - 1]);
        if (!curr || !prev) { derivData.push(null); continue; }
        const avgCurr = curr.sum / curr.count;
        const avgPrev = prev.sum / prev.count;
        const dy = Number(years[i]) - Number(years[i - 1]);
        if (dy === 0) { derivData.push(null); continue; }
        derivData.push((avgCurr - avgPrev) / dy);
      }

      series.push({
        name: label,
        type: 'line',
        data: derivData,
        connectNulls: true,
        smooth: 0.4,
        symbol: 'circle',
        symbolSize: 6,
        showSymbol: true,
        lineStyle: { width: 2, color },
        itemStyle: { color },
        emphasis: {
          focus: 'series',
          lineStyle: { width: 3.5 },
          itemStyle: { borderWidth: 2, borderColor: '#fff' },
        },
        blur: {
          lineStyle: { width: 0.8, opacity: 0.15 },
        },
      });
    }

    return {
      tooltip: {
        trigger: 'axis' as const,
        backgroundColor: 'rgba(255,255,255,0.97)',
        borderColor: '#e2e8f0',
        borderRadius: 12,
        padding: [10, 14],
        textStyle: { fontSize: 12, color: '#334155' },
        formatter: (params: unknown) => {
          if (!isChartTooltipItems(params)) return '';
          const items = params.filter((p) => p.value != null);
          if (items.length === 0) return '';
          let html = `<div style="font-weight:600;margin-bottom:6px;color:#1e293b">${items[0].axisValueLabel}</div>`;
          items.sort((a, b) => Math.abs(numericTooltipValue(b)) - Math.abs(numericTooltipValue(a)));
          items.forEach((item) => {
            const value = numericTooltipValue(item);
            const sign = value > 0 ? '+' : '';
            html += `<div style="display:flex;align-items:center;gap:6px;margin:3px 0">
              <span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${item.color}"></span>
              <span style="flex:1;color:#475569">${item.seriesName}</span>
              <span style="font-weight:600;font-family:ui-monospace,monospace;color:${value >= 0 ? '#ef4444' : '#10b981'}">${sign}${value.toFixed(2)}/yr</span>
            </div>`;
          });
          return html;
        },
        axisPointer: {
          type: 'line' as const,
          label: { backgroundColor: '#6366f1', borderRadius: 4, padding: [4, 8], fontSize: 11 },
          lineStyle: { color: '#c7d2fe', width: 1, type: 'dashed' },
          snap: true,
        },
      },
      legend: {
        data: legendData,
        top: 0,
        left: 'center',
        type: 'scroll',
        itemGap: 16,
        itemWidth: 16,
        itemHeight: 10,
        textStyle: { fontSize: 11, color: '#64748b' },
        icon: 'roundRect',
      },
      grid: { top: 45, right: 24, bottom: 40, left: 65, containLabel: false },
      xAxis: {
        type: 'category' as const,
        data: years,
        boundaryGap: false,
        axisLabel: { fontSize: 11, color: '#94a3b8' },
        axisLine: { lineStyle: { color: '#e2e8f0' } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value' as const,
        name: locale === 'zh' ? 'Δ年均价/年' : 'ΔAvgPrice/year',
        nameTextStyle: { fontSize: 10, color: '#94a3b8' },
        axisLabel: { fontSize: 10, color: '#94a3b8' },
        splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' as const } },
      },
      series: series.map((s, idx) => idx === 0
        ? {
            ...s,
            markLine: {
              silent: true,
              symbol: 'none',
              lineStyle: { color: '#cbd5e1', type: 'dashed', width: 1 },
              data: [{ yAxis: 0 }],
              label: { show: false },
            },
          }
        : s
      ),
      animation: true,
      animationDuration: 600,
      animationEasing: 'cubicInOut',
    };
  }, [option, xDataRef, convertedDataMap, filters, locale]);

  if (loading) {
    return (
      <div className="glass-panel rounded-2xl p-6 flex items-center justify-center h-80">
        <div className="text-sm text-[#8c8f85] animate-pulse">{locale === 'zh' ? '加载图表...' : 'Loading chart...'}</div>
      </div>
    );
  }

  if (!state.drugId) {
    return (
      <div className="glass-panel rounded-2xl p-6 flex items-center justify-center h-60">
        <div className="text-sm text-[#8c8f85]">{locale === 'zh' ? '请先搜索并选择药品' : 'Search and select a drug to see the chart'}</div>
      </div>
    );
  }

  if (!option) {
    return (
      <div className="glass-panel rounded-2xl p-6 flex items-center justify-center h-60">
        <div className="text-sm text-[#8c8f85]">{locale === 'zh' ? '无数据' : 'No data available'}</div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {/* Main price timeline */}
      <div className="glass-panel rounded-2xl p-4">
        <h3 className="text-sm font-semibold text-[#31332c] mb-2 px-2">
          {locale === 'zh' ? '跨国价格时序' : 'Cross-Country Price Timeline'}
        </h3>
        <ReactECharts option={option} style={{ height: 480 }} notMerge lazyUpdate />
      </div>

      {/* Derivative chart */}
      {derivativeOption && (
        <div className="glass-panel rounded-2xl p-4">
          <div className="flex items-center justify-between px-2 mb-2">
            <h3 className="text-sm font-semibold text-[#31332c]">
              {locale === 'zh' ? '价格变化速率 (求导)' : 'Price Rate of Change (Derivative)'}
            </h3>
            <button
              onClick={() => setShowDerivative(!showDerivative)}
              className={`text-xs px-2.5 py-1 rounded-lg transition-all duration-200 ${
                showDerivative
                  ? 'bg-[#31332c] text-white'
                  : 'bg-[#FDFCF7] text-[#5e6058] border border-[#b1b3a9]/20 hover:bg-[#e2e3d9]/20'
              }`}
            >
              {showDerivative ? (locale === 'zh' ? '隐藏' : 'Hide') : (locale === 'zh' ? '展开' : 'Show')}
            </button>
          </div>
          {showDerivative && (
            <>
              <p className="text-xs text-[#8c8f85] px-2 mb-1">
                {locale === 'zh'
                  ? '有限差分近似 Δprice/Δmonth — 正值（红）= 涨价，负值（绿）= 降价'
                  : 'Finite difference approximation Δprice/Δmonth — positive (red) = rising, negative (green) = falling'}
              </p>
              <ReactECharts option={derivativeOption} style={{ height: 320 }} notMerge lazyUpdate />
            </>
          )}
        </div>
      )}
    </div>
  );
}
