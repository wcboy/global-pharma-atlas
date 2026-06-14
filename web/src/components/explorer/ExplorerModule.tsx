/**
 * ExplorerModule — Standalone single-country data pivot explorer.
 * Paginated server-side browsing of Fact_Pricing + Detail_XX data.
 * No data is cached in the frontend; every action triggers a server request.
 */
import { useState, useEffect, useCallback } from 'react';
import ReactECharts from 'echarts-for-react';

import { apiFetch } from '@/lib/http';
import { Browse3DSurface } from './Browse3DSurface';

import { COUNTRY_FLAGS } from '@/lib/countryFlags';

const AGGREGATE_COLORS = [
  '#457B9D', '#E63946', '#2D6A4F', '#E76F51', '#6D597A',
  '#FF6B35', '#264653', '#F4A261', '#9B2335', '#386641',
  '#D62828', '#1D3557', '#95D5B2', '#C97B84', '#A8DADC',
];

interface CountryOption { code: string; label: string; }
interface SchemaCol { name: string; type: string; }
interface AggItem { label: string; value: number | null; }

export function ExplorerModule() {
  // Country & schema state
  const [countries, setCountries] = useState<CountryOption[]>([]);
  const [selectedCountry, setSelectedCountry] = useState('CN');
  const [totalRows, setTotalRows] = useState(0);
  const [factCols, setFactCols] = useState<SchemaCol[]>([]);
  const [detailCols, setDetailCols] = useState<SchemaCol[]>([]);

  // Browse state
  const [page, setPage] = useState(0);
  const [pageSize] = useState(50);
  const [totalFiltered, setTotalFiltered] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [sortCol, setSortCol] = useState('Unit_Price_Raw');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [search, setSearch] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [drugType, setDrugType] = useState('');
  const [year, setYear] = useState<number | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [rows, setRows] = useState<Record<string, any>[]>([]);
  const [loading, setLoading] = useState(false);

  // Aggregate state
  const [aggGroupBy, setAggGroupBy] = useState('Drug_Type');
  const [aggMetric, setAggMetric] = useState('count');
  const [aggItems, setAggItems] = useState<AggItem[]>([]);
  const [aggLoading, setAggLoading] = useState(false);

  // View mode
  const [activeTab, setActiveTab] = useState<'browse' | 'aggregate'>('browse');

  // ── Load schema on country change ────────────────────────────────────────
  useEffect(() => {
    interface SchemaResp {
      available_countries?: CountryOption[];
      fact_columns?: SchemaCol[];
      detail_columns?: SchemaCol[];
      total_rows?: number;
    }
    apiFetch<SchemaResp>(`/api/explorer/schema?country=${selectedCountry}`)
      .then(data => {
        if (data.available_countries) setCountries(data.available_countries);
        setFactCols(data.fact_columns || []);
        setDetailCols(data.detail_columns || []);
        setTotalRows(data.total_rows || 0);
        setPage(0);
      })
      .catch(console.error);
  }, [selectedCountry]);

  // ── Browse data ──────────────────────────────────────────────────────────
  const fetchBrowse = useCallback(() => {
    setLoading(true);
    const params = new URLSearchParams({
      country: selectedCountry,
      page: String(page),
      page_size: String(pageSize),
      sort_col: sortCol,
      sort_dir: sortDir,
    });
    if (search) params.set('search', search);
    if (drugType) params.set('drug_type', drugType);
    if (year) params.set('year', String(year));

    interface BrowseResp {
      data?: Record<string, unknown>[];
      total_filtered?: number;
      total_pages?: number;
    }
    apiFetch<BrowseResp>(`/api/explorer/browse?${params}`)
      .then(data => {
        setRows(data.data || []);
        setTotalFiltered(data.total_filtered || 0);
        setTotalPages(data.total_pages || 0);
        setLoading(false);
      })
      .catch(e => { console.error(e); setLoading(false); });
  }, [selectedCountry, page, pageSize, sortCol, sortDir, search, drugType, year]);

  useEffect(() => {
    if (activeTab !== 'browse') return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) fetchBrowse();
    });
    return () => { cancelled = true; };
  }, [fetchBrowse, activeTab]);

  // ── Aggregate data ───────────────────────────────────────────────────────
  const fetchAggregate = useCallback(() => {
    setAggLoading(true);
    const params = new URLSearchParams({
      country: selectedCountry,
      group_by: aggGroupBy,
      metric: aggMetric,
    });
    if (year) params.set('year', String(year));

    interface AggregateResp { items?: AggItem[]; }
    apiFetch<AggregateResp>(`/api/explorer/aggregate?${params}`)
      .then(data => {
        setAggItems(data.items || []);
        setAggLoading(false);
      })
      .catch(e => { console.error(e); setAggLoading(false); });
  }, [selectedCountry, aggGroupBy, aggMetric, year]);

  useEffect(() => {
    if (activeTab !== 'aggregate') return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) fetchAggregate();
    });
    return () => { cancelled = true; };
  }, [fetchAggregate, activeTab]);

  // ── Sort handler ─────────────────────────────────────────────────────────
  const handleSort = (col: string) => {
    if (sortCol === col) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc');
    } else {
      setSortCol(col);
      setSortDir('desc');
    }
    setPage(0);
  };

  // ── Search on Enter ──────────────────────────────────────────────────────
  const handleSearchSubmit = () => {
    setSearch(searchInput);
    setPage(0);
  };

  // ── Column display logic ─────────────────────────────────────────────────
  // Show key fact columns + top detail columns to avoid horizontal overflow
  const visibleFactCols = factCols.filter(c =>
    ['Drug_ID', 'Year', 'Unit_Price_Raw', 'Price_Per_DDD', 'Drug_Type', 'Dosage_Form_Std'].includes(c.name)
  );
  const visibleDetailCols = detailCols.slice(0, 5);
  const allVisibleCols = [...visibleFactCols, ...visibleDetailCols];

  // ── Format cell ────────────────────────────────────────────────────────
  const formatCell = (val: unknown, colName: string): string => {
    if (val === null || val === undefined || val === '') return '—';
    if (typeof val === 'number') {
      if (colName.includes('Price') || colName.includes('price') || colName.includes('DDD')) {
        return val.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 });
      }
      return val.toLocaleString();
    }
    return String(val);
  };

  // ── Clean column label ─────────────────────────────────────────────────
  const cleanColLabel = (name: string): string => {
    return name
      .replace(/^[A-Z]{2}_/, '')       // Remove country prefix like CN_, US_
      .replace(/_/g, ' ')
      .replace(/([a-z])([A-Z])/g, '$1 $2');
  };

  // ── Aggregate ECharts option ───────────────────────────────────────────
  const getAggChartOption = () => {
    const labels = aggItems.map(i => i.label);
    const values = aggItems.map(i => i.value ?? 0);

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: 'rgba(255,255,255,0.96)',
        borderColor: '#b1b3a9',
        textStyle: { color: '#31332c', fontSize: 12 },
      },
      grid: { left: '3%', right: '8%', bottom: '5%', top: '6%', containLabel: true },
      xAxis: {
        type: 'value',
        axisLabel: {
          color: '#8c8f85', fontSize: 11,
          formatter: (v: number) => v >= 1e6 ? `${(v/1e6).toFixed(1)}M` : v >= 1e3 ? `${(v/1e3).toFixed(0)}K` : String(v),
        },
        splitLine: { lineStyle: { color: '#b1b3a9', opacity: 0.1 } },
      },
      yAxis: {
        type: 'category',
        data: labels.reverse(),
        axisLabel: { color: '#5e6058', fontSize: 11, width: 120, overflow: 'truncate' },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: '#b1b3a9', opacity: 0.3 } },
      },
      series: [{
        type: 'bar',
        data: values.reverse().map((v, i) => ({
          value: v,
          itemStyle: { color: AGGREGATE_COLORS[i % AGGREGATE_COLORS.length], borderRadius: [0, 4, 4, 0] },
        })),
        barMaxWidth: 28,
        emphasis: { itemStyle: { opacity: 0.85 } },
      }],
      animationDuration: 500,
    };
  };

  // ── Metric labels ──────────────────────────────────────────────────────
  const metricLabels: Record<string, string> = {
    count: 'Record Count',
    avg_price: 'Avg Unit Price',
    avg_ddd: 'Avg Price/DDD',
  };

  const groupLabels: Record<string, string> = {
    Drug_Type: 'Drug Type',
    Dosage_Form_Std: 'Dosage Form',
    Year: 'Year',
    Unit: 'Spec Unit',
  };

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden">
      {/* ── Header ── */}
      <header className="h-14 border-b border-[#b1b3a9]/20 flex items-center px-6 shrink-0 bg-[#FDFCF7]/60 backdrop-blur-md">
        <span className="material-symbols-outlined text-[#565e71] text-lg mr-2">pivot_table_chart</span>
        <span className="text-sm font-semibold text-[#31332c]">Data Explorer</span>
        <span className="text-xs text-[#8c8f85] ml-3 mt-0.5">
          Single-country data browsing & dimensional pivot
        </span>
      </header>

      <main className="flex-1 overflow-y-auto p-6 custom-scrollbar">
        <div className="max-w-[1400px] mx-auto flex flex-col gap-5 pb-12">

          {/* ── Country Selector Row ── */}
          <div className="glass-card px-5 py-4">
            <div className="flex items-center gap-3 flex-wrap">
              <span className="text-[10px] font-label uppercase tracking-[0.15em] text-[#8c8f85]">Country</span>
              <div className="flex flex-wrap gap-2">
                {countries.map(c => (
                  <button
                    key={c.code}
                    onClick={() => { setSelectedCountry(c.code); setPage(0); setSearch(''); setSearchInput(''); }}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border transition-all duration-150 ${
                      selectedCountry === c.code
                        ? 'bg-[#31332c] text-white border-[#31332c] shadow-md'
                        : 'bg-white/60 text-[#5e6058] border-[#b1b3a9]/20 hover:border-[#565e71]/40 hover:shadow-sm'
                    }`}
                  >
                    <span>{COUNTRY_FLAGS[c.code] || '🌍'}</span>
                    {c.label}
                  </button>
                ))}
              </div>
              <div className="ml-auto flex items-center gap-2 text-xs text-[#8c8f85]">
                <span className="material-symbols-outlined text-sm">database</span>
                <span className="tabular-nums font-medium">{totalRows.toLocaleString()}</span>
                <span>records</span>
              </div>
            </div>
          </div>

          {/* ── Tab switch ── */}
          <div className="flex gap-1 bg-[#f0efe8] rounded-xl p-1 w-fit">
            <button
              onClick={() => setActiveTab('browse')}
              className={`px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
                activeTab === 'browse'
                  ? 'bg-white text-[#31332c] shadow-sm'
                  : 'text-[#8c8f85] hover:text-[#565e71]'
              }`}
            >
              <span className="material-symbols-outlined text-sm align-middle mr-1">table_rows</span>
              Browse Data
            </button>
            <button
              onClick={() => setActiveTab('aggregate')}
              className={`px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
                activeTab === 'aggregate'
                  ? 'bg-white text-[#31332c] shadow-sm'
                  : 'text-[#8c8f85] hover:text-[#565e71]'
              }`}
            >
              <span className="material-symbols-outlined text-sm align-middle mr-1">bar_chart</span>
              Dimension Pivot
            </button>
          </div>

          {/* ═══════════════════════════════════════════════════════════════════
              BROWSE TAB
              ═════════════════════════════════════════════════════════════════ */}
          {activeTab === 'browse' && (
            <>
              {/* 3D price-time-drug surface (top of page per goal) */}
              <Browse3DSurface
                country={selectedCountry}
                search={search}
                drugType={drugType}
              />

              {/* Filter Bar */}
              <div className="glass-card px-5 py-3">
                <div className="flex items-center gap-3 flex-wrap">
                  {/* Search */}
                  <div className="relative flex-1 min-w-[200px] max-w-xs">
                    <span className="material-symbols-outlined text-[#8c8f85] text-sm absolute left-3 top-1/2 -translate-y-1/2">search</span>
                    <input
                      type="text"
                      value={searchInput}
                      onChange={e => setSearchInput(e.target.value)}
                      onKeyDown={e => e.key === 'Enter' && handleSearchSubmit()}
                      placeholder="Drug ID or brand name..."
                      className="w-full pl-9 pr-4 py-2 rounded-lg bg-white/80 border border-[#b1b3a9]/20 text-xs placeholder:text-[#b1b3a9] focus:outline-none focus:border-[#565e71]/40 transition-colors"
                    />
                  </div>

                  {/* Drug Type filter */}
                  <select
                    value={drugType}
                    onChange={e => { setDrugType(e.target.value); setPage(0); }}
                    className="text-xs bg-white border border-[#b1b3a9]/20 rounded-lg px-3 py-2 text-[#31332c] focus:outline-none"
                  >
                    <option value="">All Types</option>
                    <option value="Generic">Generic</option>
                    <option value="Originator">Originator</option>
                    <option value="Unknown">Unknown</option>
                  </select>

                  {/* Year filter */}
                  <select
                    value={year ?? ''}
                    onChange={e => { setYear(e.target.value ? Number(e.target.value) : null); setPage(0); }}
                    className="text-xs bg-white border border-[#b1b3a9]/20 rounded-lg px-3 py-2 text-[#31332c] focus:outline-none"
                  >
                    <option value="">All Years</option>
                    {[2024, 2023, 2022, 2021, 2020].map(y => (
                      <option key={y} value={y}>{y}</option>
                    ))}
                  </select>

                  {/* Result count */}
                  <div className="ml-auto text-[10px] text-[#8c8f85] tabular-nums">
                    {loading ? (
                      <span className="flex items-center gap-1">
                        <span className="material-symbols-outlined text-xs animate-spin">progress_activity</span>
                        Loading…
                      </span>
                    ) : (
                      <span>{totalFiltered.toLocaleString()} results · Page {page + 1}/{totalPages || 1}</span>
                    )}
                  </div>
                </div>
              </div>

              {/* Data Table */}
              <div className="glass-card overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-xs border-collapse">
                    <thead>
                      <tr className="bg-[#f0efe8]/60">
                        {allVisibleCols.map(col => (
                          <th
                            key={col.name}
                            onClick={() => handleSort(col.name)}
                            className="px-3 py-2.5 text-left text-[10px] font-label uppercase tracking-[0.1em] text-[#8c8f85] cursor-pointer hover:text-[#31332c] transition-colors whitespace-nowrap select-none"
                          >
                            <span className="inline-flex items-center gap-1">
                              {cleanColLabel(col.name)}
                              {sortCol === col.name && (
                                <span className="material-symbols-outlined text-[10px] text-[#565e71]">
                                  {sortDir === 'asc' ? 'arrow_upward' : 'arrow_downward'}
                                </span>
                              )}
                            </span>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {rows.length === 0 && !loading && (
                        <tr>
                          <td colSpan={allVisibleCols.length} className="text-center py-16 text-[#8c8f85]">
                            <span className="material-symbols-outlined text-2xl block mb-2 opacity-40">search_off</span>
                            No data matching current filters
                          </td>
                        </tr>
                      )}
                      {rows.map((row, ri) => (
                        <tr key={ri} className="border-t border-[#b1b3a9]/8 hover:bg-[#FDFCF7]/80 transition-colors">
                          {allVisibleCols.map(col => (
                            <td key={col.name} className="px-3 py-2 text-[#31332c] whitespace-nowrap tabular-nums">
                              {col.name === 'Drug_Type' ? (
                                <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-medium ${
                                  row[col.name] === 'Generic' ? 'bg-emerald-50 text-emerald-700' :
                                  row[col.name] === 'Originator' ? 'bg-amber-50 text-amber-700' :
                                  'bg-slate-50 text-slate-500'
                                }`}>
                                  {row[col.name] || '—'}
                                </span>
                              ) : (
                                formatCell(row[col.name], col.name)
                              )}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                <div className="flex items-center justify-between px-5 py-3 border-t border-[#b1b3a9]/10 bg-[#f0efe8]/30">
                  <button
                    onClick={() => setPage(p => Math.max(0, p - 1))}
                    disabled={page === 0}
                    className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium border border-[#b1b3a9]/20 text-[#565e71] hover:bg-white/60 disabled:opacity-30 disabled:cursor-not-allowed transition-all"
                  >
                    <span className="material-symbols-outlined text-sm">chevron_left</span>
                    Previous
                  </button>

                  <div className="flex items-center gap-1">
                    {/* Page buttons */}
                    {Array.from({ length: Math.min(7, totalPages) }, (_, i) => {
                      let pageNum: number;
                      if (totalPages <= 7) {
                        pageNum = i;
                      } else if (page < 4) {
                        pageNum = i;
                      } else if (page > totalPages - 4) {
                        pageNum = totalPages - 7 + i;
                      } else {
                        pageNum = page - 3 + i;
                      }
                      return (
                        <button
                          key={pageNum}
                          onClick={() => setPage(pageNum)}
                          className={`w-8 h-8 rounded-lg text-[11px] font-medium transition-all ${
                            page === pageNum
                              ? 'bg-[#31332c] text-white shadow-sm'
                              : 'text-[#8c8f85] hover:bg-white/60'
                          }`}
                        >
                          {pageNum + 1}
                        </button>
                      );
                    })}
                  </div>

                  <button
                    onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))}
                    disabled={page >= totalPages - 1}
                    className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium border border-[#b1b3a9]/20 text-[#565e71] hover:bg-white/60 disabled:opacity-30 disabled:cursor-not-allowed transition-all"
                  >
                    Next
                    <span className="material-symbols-outlined text-sm">chevron_right</span>
                  </button>
                </div>
              </div>
            </>
          )}

          {/* ═══════════════════════════════════════════════════════════════════
              AGGREGATE TAB
              ═════════════════════════════════════════════════════════════════ */}
          {activeTab === 'aggregate' && (
            <>
              {/* Aggregate controls */}
              <div className="glass-card px-5 py-4">
                <div className="flex items-center gap-4 flex-wrap">
                  <div className="flex items-center gap-2">
                    <label className="text-[10px] font-label uppercase tracking-[0.15em] text-[#8c8f85]">Group By</label>
                    <select
                      value={aggGroupBy}
                      onChange={e => setAggGroupBy(e.target.value)}
                      className="text-xs bg-white border border-[#b1b3a9]/20 rounded-lg px-3 py-2 text-[#31332c] focus:outline-none"
                    >
                      {Object.entries(groupLabels).map(([k, label]) => (
                        <option key={k} value={k}>{label}</option>
                      ))}
                    </select>
                  </div>

                  <div className="flex items-center gap-2">
                    <label className="text-[10px] font-label uppercase tracking-[0.15em] text-[#8c8f85]">Metric</label>
                    <select
                      value={aggMetric}
                      onChange={e => setAggMetric(e.target.value)}
                      className="text-xs bg-white border border-[#b1b3a9]/20 rounded-lg px-3 py-2 text-[#31332c] focus:outline-none"
                    >
                      {Object.entries(metricLabels).map(([k, label]) => (
                        <option key={k} value={k}>{label}</option>
                      ))}
                    </select>
                  </div>

                  {/* Year filter */}
                  <select
                    value={year ?? ''}
                    onChange={e => setYear(e.target.value ? Number(e.target.value) : null)}
                    className="text-xs bg-white border border-[#b1b3a9]/20 rounded-lg px-3 py-2 text-[#31332c] focus:outline-none"
                  >
                    <option value="">All Years</option>
                    {[2024, 2023, 2022, 2021, 2020].map(y => (
                      <option key={y} value={y}>{y}</option>
                    ))}
                  </select>

                  {aggLoading && (
                    <span className="material-symbols-outlined text-sm animate-spin text-[#8c8f85] ml-2">progress_activity</span>
                  )}
                </div>
              </div>

              {/* Chart */}
              {!aggLoading && aggItems.length > 0 && (
                <div className="glass-card p-5">
                  <h3 className="text-sm font-semibold text-[#31332c] mb-1 flex items-center gap-2">
                    <span className="material-symbols-outlined text-[#565e71] text-base">insights</span>
                    {COUNTRY_FLAGS[selectedCountry]} {selectedCountry} — {groupLabels[aggGroupBy]} × {metricLabels[aggMetric]}
                  </h3>
                  <ReactECharts
                    option={getAggChartOption()}
                    style={{ height: Math.max(200, aggItems.length * 32) }}
                    notMerge
                    lazyUpdate
                  />
                </div>
              )}

              {/* Table */}
              {!aggLoading && aggItems.length > 0 && (
                <div className="glass-card overflow-hidden">
                  <table className="w-full text-xs border-collapse">
                    <thead>
                      <tr className="bg-[#f0efe8]/60">
                        <th className="px-4 py-2.5 text-left text-[10px] font-label uppercase tracking-[0.15em] text-[#8c8f85]">
                          {groupLabels[aggGroupBy]}
                        </th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-label uppercase tracking-[0.15em] text-[#8c8f85]">
                          {metricLabels[aggMetric]}
                        </th>
                        <th className="px-4 py-2.5 text-right text-[10px] font-label uppercase tracking-[0.15em] text-[#8c8f85] w-48">
                          Share
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {(() => {
                        const totalVal = aggItems.reduce((s, i) => s + (i.value ?? 0), 0);
                        return aggItems.map((item, i) => (
                          <tr key={item.label} className="border-t border-[#b1b3a9]/8 hover:bg-[#FDFCF7]/80 transition-colors">
                            <td className="px-4 py-2.5 font-medium text-[#31332c]">
                              <span className="inline-block w-2.5 h-2.5 rounded-sm mr-2" style={{ backgroundColor: AGGREGATE_COLORS[i % AGGREGATE_COLORS.length] }} />
                              {item.label}
                            </td>
                            <td className="px-4 py-2.5 text-right text-[#565e71] tabular-nums font-medium">
                              {item.value != null ? (
                                aggMetric === 'count' ? item.value.toLocaleString()
                                : item.value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 })
                              ) : '—'}
                            </td>
                            <td className="px-4 py-2.5">
                              <div className="flex items-center gap-2">
                                <div className="flex-1 h-1.5 bg-[#b1b3a9]/10 rounded-full overflow-hidden">
                                  <div
                                    className="h-full rounded-full transition-all duration-500"
                                    style={{
                                      width: `${totalVal > 0 ? ((item.value ?? 0) / totalVal * 100) : 0}%`,
                                      backgroundColor: AGGREGATE_COLORS[i % AGGREGATE_COLORS.length],
                                    }}
                                  />
                                </div>
                                <span className="text-[10px] text-[#8c8f85] w-10 text-right tabular-nums">
                                  {totalVal > 0 ? ((item.value ?? 0) / totalVal * 100).toFixed(1) : 0}%
                                </span>
                              </div>
                            </td>
                          </tr>
                        ));
                      })()}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}

        </div>
      </main>
    </div>
  );
}
