import { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { Loader2, MapPin, AlertCircle } from 'lucide-react';
import * as echarts from 'echarts/core';
import { MapChart } from 'echarts/charts';
import {
  TooltipComponent,
  VisualMapComponent,
  GeoComponent,
} from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { useDrug } from '@/lib/drugContextValue';
import { fetchCNProvinces, type CNProvinceData } from '@/lib/api';

// Register required ECharts modules
echarts.use([MapChart, TooltipComponent, VisualMapComponent, GeoComponent, CanvasRenderer]);

// ── Province name mapping: DB names → GeoJSON standard names ──
// DataV.Aliyun GeoJSON uses full administrative names (上海市, 广东省, etc.)
// Most DB names already match GeoJSON names. Only these differ:
const PROVINCE_NAME_MAP: Record<string, string> = {
  '浙江省省本级': '浙江省',     // DB uses "省本级" suffix
  '福建省省本级': '福建省',     // DB uses "省本级" suffix
  '新疆生产建设兵团': '新疆维吾尔自治区', // merge XPCC into Xinjiang
};

// China GeoJSON CDN
const CHINA_GEO_URL = 'https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json';

let chinaMapRegistered = false;
let geoLoadPromise: Promise<void> | null = null;

interface ChinaMapTooltipParams {
  name?: string;
  data?: {
    raw?: CNProvinceData;
  };
}

// Singleton GeoJSON loader to avoid duplicate registration
function ensureChinaMapRegistered(): Promise<void> {
  if (chinaMapRegistered) return Promise.resolve();
  if (geoLoadPromise) return geoLoadPromise;

  geoLoadPromise = fetch(CHINA_GEO_URL)
    .then(res => {
      if (!res.ok) throw new Error(`GeoJSON fetch failed: ${res.status}`);
      return res.json();
    })
    .then(geoJson => {
      echarts.registerMap('china', geoJson);
      chinaMapRegistered = true;
    });

  return geoLoadPromise;
}

function formatPrice(val: number | null | undefined): string {
  if (val == null || val === 0) return '—';
  if (val >= 1000) return `¥${val.toFixed(0)}`;
  if (val >= 1) return `¥${val.toFixed(2)}`;
  if (val >= 0.01) return `¥${val.toFixed(4)}`;
  return `¥${val.toExponential(2)}`;
}

export function ChinaProvinceMapWidget() {
  const { drugId } = useDrug();
  const chartRef = useRef<HTMLDivElement>(null);
  const chartInstance = useRef<echarts.ECharts | null>(null);

  const [provinces, setProvinces] = useState<CNProvinceData[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [geoReady, setGeoReady] = useState(chinaMapRegistered);

  // Load GeoJSON on mount
  useEffect(() => {
    if (chinaMapRegistered) return;
    ensureChinaMapRegistered()
      .then(() => setGeoReady(true))
      .catch(() => setError('Failed to load China map data'));
  }, []);

  // Fetch province data
  useEffect(() => {
    if (!drugId) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) {
        setLoading(true);
        setError(null);
      }
    });

    // CN data is cross-sectional (June 2025 snapshot), fetch year=2024 as default
    fetchCNProvinces(drugId, 2024)
      .then(res => { if (!cancelled) setProvinces(res.provinces || []); })
      .catch(err => { if (!cancelled) { setError(err.message); setProvinces([]); } })
      .finally(() => { if (!cancelled) setLoading(false); });

    return () => { cancelled = true; };
  }, [drugId]);

  const visibleProvinces = useMemo(() => (drugId ? provinces : []), [drugId, provinces]);
  const isLoading = Boolean(drugId) && loading;

  // Map province data: merge DB names to GeoJSON names, aggregate duplicates (e.g. 兵团→新疆)
  const mapData = useMemo(() => {
    const merged = new Map<string, { value: number; raw: CNProvinceData; dbName: string }>();

    for (const prov of visibleProvinces) {
      const geoName = PROVINCE_NAME_MAP[prov.province] || prov.province;
      const existing = merged.get(geoName);

      if (existing) {
        // Weighted merge for 新疆 = 新疆维吾尔自治区 + 新疆生产建设兵团
        const totalRecords = existing.raw.record_count + prov.record_count;
        const w1 = existing.raw.record_count / totalRecords;
        const w2 = prov.record_count / totalRecords;
        existing.raw = {
          ...existing.raw,
          record_count: totalRecords,
          median_price: (existing.raw.median_price || 0) * w1 + (prov.median_price || 0) * w2,
          min_price: Math.min(existing.raw.min_price ?? Infinity, prov.min_price ?? Infinity),
          max_price: Math.max(existing.raw.max_price ?? 0, prov.max_price ?? 0),
          active_count: existing.raw.active_count + prov.active_count,
        };
        existing.value = existing.raw.median_price || 0;
      } else {
        merged.set(geoName, {
          value: prov.median_price || 0,
          raw: { ...prov },
          dbName: prov.province,
        });
      }
    }

    return Array.from(merged.entries()).map(([name, data]) => ({
      name,
      value: data.value,
      raw: data.raw,
    }));
  }, [visibleProvinces]);

  // Price range for color gradient
  const priceRange = useMemo(() => {
    const prices = mapData.map(d => d.value).filter(v => v > 0);
    if (prices.length === 0) return { min: 0, max: 1 };
    return { min: Math.min(...prices), max: Math.max(...prices) };
  }, [mapData]);

  // Build chart
  const buildChart = useCallback(() => {
    if (!chartRef.current || !geoReady || mapData.length === 0) return;

    if (!chartInstance.current) {
      chartInstance.current = echarts.init(chartRef.current, undefined, { renderer: 'canvas' });
    }

    const chart = chartInstance.current;

    const option: echarts.EChartsCoreOption = {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        backgroundColor: 'rgba(15, 23, 42, 0.92)',
        borderColor: 'rgba(100, 116, 139, 0.3)',
        borderWidth: 1,
        padding: [12, 16],
        textStyle: {
          color: '#f1f5f9',
          fontSize: 12,
          fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace',
        },
        formatter: (params: ChinaMapTooltipParams) => {
          const data = params.data;
          if (!data?.raw) {
            return `<div style="font-weight:600;margin-bottom:6px">${params.name}</div>
                    <div style="color:#94a3b8;font-size:11px">No data available</div>`;
          }
          const raw = data.raw as CNProvinceData;
          return `
            <div style="font-weight:600;margin-bottom:8px;font-size:14px;letter-spacing:0.5px">${params.name}</div>
            <div style="display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:12px">
              <span style="color:#94a3b8">Median Price</span>
              <span style="color:#60a5fa;font-weight:600;text-align:right">${formatPrice(raw.median_price)}</span>
              <span style="color:#94a3b8">Min Price</span>
              <span style="text-align:right">${formatPrice(raw.min_price)}</span>
              <span style="color:#94a3b8">Max Price</span>
              <span style="text-align:right">${formatPrice(raw.max_price)}</span>
              <span style="color:#94a3b8">Records</span>
              <span style="text-align:right">${raw.record_count?.toLocaleString() || '—'}</span>
              <span style="color:#94a3b8">Active</span>
              <span style="text-align:right">${raw.active_count || 0}</span>
            </div>
          `;
        },
      },
      visualMap: {
        type: 'continuous',
        min: priceRange.min,
        max: priceRange.max,
        left: 16,
        bottom: 16,
        text: ['High', 'Low'],
        textStyle: {
          color: 'var(--color-secondary, #64748b)',
          fontSize: 10,
          fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace',
        },
        itemWidth: 12,
        itemHeight: 100,
        inRange: {
          color: [
            '#dbeafe', // blue-100
            '#93c5fd', // blue-300
            '#3b82f6', // blue-500
            '#1d4ed8', // blue-700
            '#1e3a5f', // deep navy
          ],
        },
        outOfRange: {
          color: ['rgba(148, 163, 184, 0.15)'],
        },
        formatter: (value: number) => formatPrice(value),
        calculable: false,
      },
      series: [
        {
          name: 'Provincial Listing Price',
          type: 'map',
          map: 'china',
          roam: false,
          aspectScale: 0.8,
          layoutCenter: ['50%', '50%'],
          layoutSize: '95%',
          label: {
            show: false,
          },
          itemStyle: {
            areaColor: 'rgba(148, 163, 184, 0.08)',
            borderColor: 'rgba(148, 163, 184, 0.25)',
            borderWidth: 0.5,
          },
          emphasis: {
            label: {
              show: true,
              color: '#f1f5f9',
              fontSize: 11,
              fontWeight: 600,
              textBorderColor: 'rgba(0,0,0,0.6)',
              textBorderWidth: 2,
            },
            itemStyle: {
              areaColor: '#f59e0b',
              borderColor: '#fbbf24',
              borderWidth: 1.5,
              shadowColor: 'rgba(245, 158, 11, 0.4)',
              shadowBlur: 12,
            },
          },
          select: {
            disabled: true,
          },
          data: mapData,
        },
      ],
    };

    chart.setOption(option, true);
  }, [geoReady, mapData, priceRange]);

  // Render chart when ready
  useEffect(() => {
    buildChart();
  }, [buildChart]);

  // Resize handler
  useEffect(() => {
    const handleResize = () => chartInstance.current?.resize();
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
      // Don't dispose — we reuse the instance
    };
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      chartInstance.current?.dispose();
      chartInstance.current = null;
    };
  }, []);

  // Stats summary
  const statsSummary = useMemo(() => {
    if (mapData.length === 0) return null;
    const prices = mapData.map(d => d.value).filter(v => v > 0);
    const totalRecords = mapData.reduce((s, d) => s + (d.raw.record_count || 0), 0);
    return {
      provinces: mapData.length,
      totalRecords,
      medianOfMedians: prices.length > 0
        ? prices.sort((a, b) => a - b)[Math.floor(prices.length / 2)]
        : null,
    };
  }, [mapData]);

  // ── Loading state ──
  if (isLoading || !geoReady) {
    return (
      <div className="rounded-2xl bg-white/50 border border-slate-200/50 p-6 flex flex-col min-h-[400px] justify-center items-center text-center">
        <Loader2 className="animate-spin text-slate-300 mb-3" size={24} />
        <p className="text-xs text-slate-400">{!geoReady ? 'Loading China map...' : 'Loading province data...'}</p>
      </div>
    );
  }

  // ── Error/empty state ──
  if (error || visibleProvinces.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-200 bg-white/30 p-6 flex flex-col min-h-[400px] justify-center items-center text-center text-slate-400 gap-2">
        <AlertCircle size={24} className="text-slate-300" />
        <p className="text-sm">No provincial listing price data available.</p>
      </div>
    );
  }

  return (
    <div className="rounded-2xl bg-white/50 border border-slate-200/50 p-6 flex flex-col hover-lift">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div>
          <h4 className="font-semibold text-slate-800 flex items-center gap-2">
            <MapPin size={16} className="text-blue-500" />
            Provincial Listing Price Map
          </h4>
          <p className="text-xs text-slate-400 mt-1">
            Cross-sectional · June 2025 Snapshot
            <span className="ml-2 inline-flex items-center gap-1 text-[10px] font-mono bg-blue-50 text-blue-500 px-2 py-0.5 rounded-full">
              <span className="w-1.5 h-1.5 rounded-full bg-blue-400 animate-pulse" />
              LIVE
            </span>
          </p>
        </div>
        {statsSummary && (
          <div className="text-right">
            <div className="text-lg font-mono text-slate-700">
              {statsSummary.provinces}
              <span className="text-xs text-slate-400 ml-1">provinces</span>
            </div>
            <div className="text-[10px] font-mono text-slate-400">
              {statsSummary.totalRecords.toLocaleString()} records
            </div>
          </div>
        )}
      </div>

      {/* Map Container */}
      <div
        ref={chartRef}
        style={{ width: '100%', height: '420px' }}
      />

      {/* Footer note */}
      <div className="mt-3 flex items-center gap-2 text-[10px] text-slate-400">
        <span className="material-symbols-outlined text-[12px]">info</span>
        <span>
          Hover over provinces to view raw listing prices. Color intensity reflects median listing price (¥/unit).
          Data is cross-sectional — not a time-series trend.
        </span>
      </div>
    </div>
  );
}
