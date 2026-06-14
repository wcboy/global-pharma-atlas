import { useState, useEffect, useMemo } from 'react';
import { useDrug } from '@/lib/drugContextValue';
import { fetchCNSummary, fetchCNProvinces, type CNStats, type CNCategory, type CNProvinceData } from '@/lib/api';

const CN_FORMATION_MAP: Record<string, { label: string; labelShort: string; color: string }> = {
  '1': { label: 'National Negotiation (医保国谈)', labelShort: '国谈', color: '#9f403d' },
  '2': { label: 'National VBP (国家集采)', labelShort: '国采', color: '#565e71' },
  '3': { label: 'Provincial Alliance VBP (省级联盟集采)', labelShort: '联盟集采', color: '#797c73' },
  '4': { label: 'Provincial Listed (省级挂网)', labelShort: '挂网', color: '#b1b3a9' },
  '5': { label: 'Market Regulation (市场调节)', labelShort: '市场', color: '#a0a398' },
  '6': { label: 'Orphan/Shortage Drug (短缺/罕见病)', labelShort: '短缺', color: '#e8e9e0' },
  '7': { label: 'Other (其他)', labelShort: '其他', color: '#cfd1c9' },
};

function formatPrice(val: number | null | undefined, digits = 3): string {
  if (val == null) return '—';
  if (val >= 1) return `¥${val.toFixed(2)}`;
  return `¥${val.toFixed(digits)}`;
}

function generateInsight(stats: CNStats, _provinces: CNProvinceData[], formations: CNCategory[]): string {
  const parts: string[] = [];

  if (stats.price_dispersion_ratio != null && stats.price_dispersion_ratio > 10) {
    parts.push(`Very high cross-province dispersion (Max/Min = ${stats.price_dispersion_ratio}×). Risk of price inversion.`);
  } else if (stats.price_dispersion_ratio != null && stats.price_dispersion_ratio > 3) {
    parts.push(`Significant cross-province dispersion (Max/Min = ${stats.price_dispersion_ratio}×).`);
  }

  if (stats.yoy_change_pct != null) {
    if (stats.yoy_change_pct < -20) {
      parts.push(`Median price plummeted ${stats.yoy_change_pct.toFixed(1)}% YoY (Suspected VBP landing).`);
    } else if (stats.yoy_change_pct < -5) {
      parts.push(`Median price decreased ${stats.yoy_change_pct.toFixed(1)}% YoY.`);
    } else if (stats.yoy_change_pct > 5) {
      parts.push(`Abnormal price increase +${stats.yoy_change_pct.toFixed(1)}% YoY. Watch for formulation/spec switching.`);
    }
  }

  const vbpForms = formations.filter(f => ['1', '2', '3'].includes(f.formation_type || ''));
  const listedForms = formations.filter(f => f.formation_type === '4');
  if (vbpForms.length > 0 && listedForms.length > 0) {
    const vbpPrice = vbpForms[0]?.median_price;
    const listedPrice = listedForms[0]?.median_price;
    if (vbpPrice != null && listedPrice != null && listedPrice > 0 && vbpPrice < listedPrice) {
      const dropPct = ((1 - vbpPrice / listedPrice) * 100).toFixed(0);
      parts.push(`VBP mechanism price is ${dropPct}% lower than provincial listed price.`);
    }
  }

  if (stats.first_rise_count > 0) {
    parts.push(`${stats.first_rise_count} first-time rise events detected.`);
  }

  if (parts.length === 0) return 'Data characteristics normal. No significant anomalies detected.';
  return parts.join(' ');
}

export function CountryWidgetCN() {
  const { drugId } = useDrug();
  const [statsData, setStats] = useState<CNStats | null>(null);
  const [formations, setFormations] = useState<CNCategory[]>([]);
  const [provinces, setProvinces] = useState<CNProvinceData[]>([]);
  const [loading, setLoading] = useState(false);
  const [year, setYear] = useState(2024);

  useEffect(() => {
    if (!drugId) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });
    Promise.all([
      fetchCNSummary(drugId, year),
      fetchCNProvinces(drugId, year),
    ])
      .then(([summaryRes, provRes]) => {
        if (!cancelled) {
          setStats(summaryRes.stats);
          setFormations(summaryRes.formations);
          setProvinces(provRes.provinces || []);
        }
      })
      .catch(() => {
        if (!cancelled) { setStats(null); setFormations([]); setProvinces([]); }
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [drugId, year]);

  const visibleStats = drugId ? statsData : null;
  const visibleFormations = useMemo(() => (drugId ? formations : []), [drugId, formations]);
  const visibleProvinces = useMemo(() => (drugId ? provinces : []), [drugId, provinces]);

  const globalRange = useMemo(() => {
    if (visibleProvinces.length === 0) return { min: 0, max: 1 };
    const allMin = Math.min(...visibleProvinces.map(p => p.min_price ?? Infinity));
    const allMax = Math.max(...visibleProvinces.map(p => p.max_price ?? 0));
    return { min: allMin === Infinity ? 0 : allMin, max: allMax || 1 };
  }, [visibleProvinces]);

  const insight = useMemo(
    () => (visibleStats ? generateInsight(visibleStats, visibleProvinces, visibleFormations) : ''),
    [visibleStats, visibleProvinces, visibleFormations],
  );

  if (!drugId) {
    return (
      <div className="col-span-12 glass-card p-8 rounded-lg shadow-sm border border-[#b1b3a9]/10">
        <h4 className="font-headline text-xl font-semibold mb-6 flex justify-between items-center text-[#31332c]">
          China VBP Exposure
          <span className="text-xs font-label bg-white/40 px-3 py-1 rounded-full text-[#5e6058] flex items-center gap-2">
            <span className="material-symbols-outlined text-sm">security</span> High Regulation Zone
          </span>
        </h4>
        <p className="text-xs text-[#5e6058] font-label uppercase">Select a drug to view CHina Market Data</p>
      </div>
    );
  }

  const isLoading = Boolean(drugId) && loading;

  if (isLoading) {
    return (
      <div className="col-span-12 flex items-center justify-center p-12">
        <span className="material-symbols-outlined animate-spin text-[#b1b3a9] text-3xl">rotate_right</span>
      </div>
    );
  }

  if (!visibleStats || visibleStats.total_records === 0) {
    return (
      <div className="col-span-12 glass-card p-12 text-center text-[color:var(--color-secondary)] text-sm border-t border-[color:var(--glass-border-darker)] rounded-lg">
        No China National Pricing Data available for this drug in {year}.
      </div>
    );
  }

  const stats = visibleStats;
  const activePct = (stats.active_records / stats.total_records) * 100;

  return (
    <div className="col-span-12 flex flex-col gap-8 animate-fade-in glass-card p-8 group">

      {/* ── Header Row ── */}
      <div className="flex flex-col sm:flex-row justify-between items-end sm:items-center gap-4 border-b border-[color:var(--glass-border-darker)] pb-6">
        <div>
          <h4 className="font-headline text-3xl font-medium text-[color:var(--color-on-surface)] flex items-center gap-4">
            China VBP Exposure
            <span className="text-xs font-label bg-red-500/10 border border-red-500/20 px-3 py-1 rounded-full text-red-400 flex items-center gap-1.5 font-normal tracking-wide uppercase">
              <span className="material-symbols-outlined text-[14px]">security</span> High Regulation Zone
            </span>
          </h4>
          <p className="text-sm font-label text-[color:var(--color-secondary)] opacity-80 mt-2">
            Pricing Engine extracted {stats.total_records.toLocaleString()} records across regional clusters.
          </p>
        </div>
        <select
          className="bg-transparent text-xs py-1 px-2 focus:outline-none text-[color:var(--color-secondary)] font-mono uppercase tracking-widest cursor-pointer hover:border-[color:var(--color-secondary)] transition-colors border-b border-[color:var(--color-secondary)]/30"
          value={year}
          onChange={(e) => setYear(Number(e.target.value))}
        >
          {[2022, 2023, 2024].map(y => <option className="bg-[#0b1326] text-[#fbf9f4]" key={y} value={y}>{y}</option>)}
        </select>
      </div>

      {/* ── KPI Cards ── */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
        {/* Median Price */}
        <div>
          <p className="text-[10px] uppercase tracking-widest text-[color:var(--color-secondary)] mb-2 font-label opacity-80">Median Price</p>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-headline font-semibold text-blue-400">{formatPrice(stats.median_price_cny, 3)}</span>
          </div>
          {stats.yoy_change_pct != null && (
            <div className={`mt-2 text-xs font-mono font-medium ${stats.yoy_change_pct < 0 ? 'text-[color:var(--color-secondary)]' : 'text-red-400'}`}>
              {stats.yoy_change_pct > 0 ? '+' : ''}{stats.yoy_change_pct.toFixed(1)}% YoY
            </div>
          )}
        </div>

        {/* Spread */}
        <div>
          <p className="text-[10px] uppercase tracking-widest text-[color:var(--color-secondary)] mb-2 font-label opacity-80">Price Spread (Max/Min)</p>
          <span className="text-3xl font-headline font-semibold text-[color:var(--color-on-surface)]">
            {stats.price_dispersion_ratio != null ? `${stats.price_dispersion_ratio}×` : '—'}
          </span>
          <div className="mt-2 text-[10px] font-mono text-[color:var(--color-secondary)] opacity-80">
            {formatPrice(stats.min_price_cny)} → {formatPrice(stats.max_price_cny)}
          </div>
        </div>

        {/* Active Market */}
        <div>
          <p className="text-[10px] uppercase tracking-widest text-[color:var(--color-secondary)] mb-2 font-label opacity-80">Active Entities</p>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-headline font-semibold text-[color:var(--color-on-surface)]">{activePct.toFixed(0)}%</span>
          </div>
          <div className="w-full h-1 mt-3 bg-[color:var(--glass-border-darker)] rounded-full overflow-hidden">
            <div className="h-full bg-blue-500" style={{ width: `${activePct}%` }} />
          </div>
        </div>

        {/* Alert Zone */}
        <div>
          <p className="text-[10px] uppercase tracking-widest text-[color:var(--color-secondary)] mb-2 font-label opacity-80">Rise Warnings</p>
          <div className="flex items-baseline gap-2">
            <span className={`text-3xl font-headline font-semibold ${stats.first_rise_count > 0 ? 'text-red-400' : 'text-[color:var(--color-on-surface)]'}`}>
              {stats.first_rise_count}
            </span>
            <span className="text-xs text-[color:var(--color-secondary)] opacity-80 uppercase tracking-widest">alerts</span>
          </div>
          <div className="mt-2 text-[10px] font-mono text-[color:var(--color-secondary)] opacity-80 flex items-center gap-1">
            <span className="material-symbols-outlined text-[14px]">sensors</span> monitored
          </div>
        </div>
      </div>

      {/* ── Table & Insight ── */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 items-start mt-4">

        {/* Data Table */}
        <div className="md:col-span-2 overflow-x-auto">
          <table className="w-full text-left">
            <thead>
              <tr className="border-b border-[color:var(--glass-border-darker)] text-[10px] font-label text-[color:var(--color-secondary)] opacity-80 uppercase tracking-widest">
                <th className="pb-3 px-2 font-normal">Province</th>
                <th className="pb-3 px-2 font-normal text-right">Records</th>
                <th className="pb-3 px-2 font-normal text-right">Median</th>
                <th className="pb-3 px-2 font-normal text-right">Range Spread (Global Scale)</th>
              </tr>
            </thead>
            <tbody className="text-sm">
            {visibleProvinces.map((prov, i) => {
                const range = globalRange.max - globalRange.min;
                const medianPct = range > 0 && prov.median_price != null ? ((prov.median_price - globalRange.min) / range) * 100 : 50;
                const provMinPct = range > 0 && prov.min_price != null ? ((prov.min_price - globalRange.min) / range) * 100 : 0;
                const provMaxPct = range > 0 && prov.max_price != null ? ((prov.max_price - globalRange.min) / range) * 100 : 100;

                return (
                  <tr key={prov.province} className={`border-b border-[color:var(--glass-border-darker)] hover:bg-[color:var(--color-secondary)]/5 transition-colors ${i === visibleProvinces.length - 1 ? 'border-none' : ''}`}>
                    <td className="py-4 px-2 font-medium text-[color:var(--color-on-surface)] flex items-center gap-2">
                      {prov.province}
                    </td>
                    <td className="py-4 px-2 text-right font-mono text-xs text-[color:var(--color-secondary)] opacity-80">{prov.record_count}</td>
                    <td className="py-4 px-2 text-right font-mono text-xs font-semibold text-blue-400">{formatPrice(prov.median_price, 4)}</td>
                    <td className="py-4 px-2 text-right w-48">
                      <div className="w-full h-1.5 bg-[color:var(--glass-border-darker)] rounded-sm relative mt-0.5">
                        {/* Range band */}
                        <div
                          className="absolute h-full rounded-sm opacity-40 bg-blue-400"
                          style={{ left: `${provMinPct}%`, width: `${Math.max(1, provMaxPct - provMinPct)}%` }}
                        />
                        {/* Median marker */}
                        <div
                          className="absolute w-1 h-2 -mt-0.5 rounded-[1px] bg-[color:var(--color-on-surface)] z-10 shadow-sm"
                          style={{ left: `${Math.min(98, Math.max(0, medianPct))}%` }}
                        />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Sub-Column for Insight & Formations */}
        <div className="flex flex-col gap-6">
          {/* Automated Insight Alert */}
          <div className="bg-[color:var(--color-secondary)]/10 border border-[color:var(--glass-border-darker)] p-5 rounded-lg shadow-sm">
            <p className="text-[10px] font-label uppercase tracking-widest text-[color:var(--color-secondary)] mb-3 flex items-center gap-1.5 opacity-80">
              <span className="material-symbols-outlined text-[14px]">lightbulb</span> Algorithm Insight
            </p>
            <p className="text-sm font-medium text-[color:var(--color-on-surface)] leading-relaxed">
              {insight}
            </p>
          </div>

          {/* Formations Breakdown */}
          {visibleFormations.length > 0 && (
            <div className="p-2">
               <p className="text-[10px] font-label uppercase tracking-widest text-[color:var(--color-secondary)] opacity-80 mb-4">Formation Mechanics</p>
               <div className="flex flex-col gap-3">
                 {visibleFormations.map((form) => {
                    const meta = CN_FORMATION_MAP[form.formation_type || ''] || CN_FORMATION_MAP['7'];
                    return (
                      <div key={form.formation_type || 'null'} className="flex justify-between items-center group">
                        <div className="flex items-center gap-2 truncate">
                           <div className="w-2 h-2 rounded-full flex-shrink-0" style={{ backgroundColor: meta.color }} />
                           <span className="text-xs font-medium text-[color:var(--color-on-surface)] truncate">{meta.labelShort}</span>
                        </div>
                        <div className="flex gap-4 items-center flex-shrink-0 opacity-80">
                           <span className="text-[10px] font-mono text-[color:var(--color-secondary)] w-8 text-right">{form.count}</span>
                           <span className="text-xs font-mono font-semibold text-[color:var(--color-on-surface)] w-14 text-right">{formatPrice(form.median_price)}</span>
                        </div>
                      </div>
                    );
                 })}
               </div>
            </div>
          )}
        </div>

      </div>
    </div>
  );
}
