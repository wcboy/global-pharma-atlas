/**
 * ClassCompareModule — ATC-prefix drug class comparison
 * Search by ATC code → select drugs → grouped bar chart + matrix table
 */
import { useState, useEffect, useCallback, useMemo } from 'react';
import { Search, Layers, Loader2, Check, Info } from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
  ResponsiveContainer
} from 'recharts';
import { useLocale } from '@/lib/localeContext';
import { getCountryLabel } from '@/components/ui/countryBadgeMeta';

import { apiUrl } from '@/lib/apiBase';

// Country labels from centralized CountryBadge

const DRUG_COLORS = [
  'hsl(221, 83%, 53%)',   // indigo
  'hsl(0, 72%, 51%)',     // red
  'hsl(142, 71%, 45%)',   // green
  'hsl(38, 92%, 50%)',    // amber
  'hsl(280, 67%, 55%)',   // purple
  'hsl(191, 91%, 37%)',   // teal
  'hsl(330, 81%, 60%)',   // pink
  'hsl(25, 95%, 53%)',    // orange
];

interface DrugInfo {
  drug_id?: string;
  Drug_ID?: string;
  generic_name_en?: string;
  generic_name_cn?: string;
  atc_code?: string;
  brand_name_global?: string;
}

interface ComparisonRow {
  Drug_ID: string;
  generic_name_en: string;
  Country: string;
  Currency: string;
  median_price: number;
  record_count: number;
  min_price: number;
  max_price: number;
}

interface TooltipPayloadItem {
  name?: string;
  value?: number;
  color?: string;
}

function CustomTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: TooltipPayloadItem[];
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="bg-white/95 backdrop-blur-md border border-slate-200 rounded-xl px-3 py-2 shadow-lg">
      <div className="text-xs font-semibold" style={{ color: 'var(--apple-text)' }}>{getCountryLabel(label || '')} &middot; {label}</div>
      {payload.map((p, i) => (
        <div key={i} className="flex items-center gap-2 text-[11px]">
          <span className="w-2 h-2 rounded-full" style={{ backgroundColor: p.color }} />
          <span className="text-slate-500 flex-1">{p.name}</span>
          <span className="font-mono text-slate-700">{p.value?.toFixed(4)}</span>
        </div>
      ))}
    </div>
  );
}

export function ClassCompareModule() {
  const { locale } = useLocale();
  const [atcQuery, setAtcQuery] = useState('');
  const [searchResults, setSearchResults] = useState<DrugInfo[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [selectedDrugs, setSelectedDrugs] = useState<Set<string>>(new Set());
  const [year, setYear] = useState(2024);
  const [availableYears, setAvailableYears] = useState<number[]>([2022, 2023, 2024]);
  const [compData, setCompData] = useState<ComparisonRow[]>([]);
  const [chartData, setChartData] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);
  const selectedDrugsKey = useMemo(() => Array.from(selectedDrugs).sort().join(','), [selectedDrugs]);

  // ATC prefix search with debounce
  const doSearch = useCallback((prefix: string) => {
    if (prefix.length < 3) { setSearchResults([]); return; }
    setSearchLoading(true);
    fetch(apiUrl(`/api/atc_class?prefix=${encodeURIComponent(prefix)}`))
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(d => {
        if (d.drugs) {
          setSearchResults(d.drugs);
        }
      })
      .catch(e => console.error('ATC search failed:', e))
      .finally(() => setSearchLoading(false));
  }, []);

  // Debounced search
  useEffect(() => {
    const timer = setTimeout(() => doSearch(atcQuery), 400);
    return () => clearTimeout(timer);
  }, [atcQuery, doSearch]);

  // Fetch comparison data when drugs change
  useEffect(() => {
    const selectedDrugIds = selectedDrugsKey ? selectedDrugsKey.split(',') : [];
    if (selectedDrugIds.length === 0) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });
    const params = new URLSearchParams();
    selectedDrugIds.forEach(d => params.append('drug', d));
    params.set('year', String(year));

    fetch(apiUrl(`/api/class_comparison?${params}`))
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then(d => {
        if (cancelled) return;
        if (d.rows) {
          setCompData(d.rows);
          setAvailableYears(d.available_years || [2022, 2023, 2024]);

          const byCountry: Record<string, Record<string, unknown>> = {};
          d.rows.forEach((r: ComparisonRow) => {
            const countryKey = r.Country || 'Unknown';
            const nameKey = r.generic_name_en || r.Drug_ID;
            if (!byCountry[countryKey]) byCountry[countryKey] = { country: countryKey };
            byCountry[countryKey][nameKey] = r.median_price;
          });
          // Sort by max price desc
          const chart = Object.values(byCountry).sort((a, b) => {
            const maxA = Math.max(...Object.values(a).filter(v => typeof v === 'number') as number[]);
            const maxB = Math.max(...Object.values(b).filter(v => typeof v === 'number') as number[]);
            return maxB - maxA;
          });
          setChartData(chart);
        }
      })
      .catch(e => { if (!cancelled) console.error('Class comparison failed:', e); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [selectedDrugsKey, year]);

  const toggleDrug = (drugId: string) => {
    setSelectedDrugs(prev => {
      const next = new Set(prev);
      if (next.has(drugId)) next.delete(drugId);
      else if (next.size < 15) next.add(drugId);
      return next;
    });
  };

  const selectAll = () => {
    // API limits to 15 drugs max per class comparison
    const ids = searchResults
      .slice(0, 15)
      .map((d) => d.drug_id || d.Drug_ID)
      .filter((id): id is string => Boolean(id));
    setSelectedDrugs(new Set(ids));
  };

  // Get unique drug names for chart bars, fallback to 'Unknown' to avoid null keys
  const drugNames = Array.from(new Set(compData.map(r => r.generic_name_en || r.Drug_ID)));
  const countries = Array.from(new Set(compData.map(r => r.Country || 'Unknown')));

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden">
      {/* Header */}
      <header className="h-14 border-b border-[#b1b3a9]/20 flex items-center px-6 shrink-0 bg-[#FDFCF7]/60 backdrop-blur-md">
        <Layers size={18} className="text-[#565e71] mr-2" />
        <span className="text-sm font-semibold text-[#31332c]">
          {locale === 'zh' ? '药物类别对比' : 'Drug Class Comparison'}
        </span>
        <span className="text-xs text-[#5e6058] ml-3 mt-0.5">
          {locale === 'zh' ? 'ATC 前缀搜索 → 多药品（最多15个）× 多国家' : 'ATC prefix search → multi-drug (max 15) × multi-country'}
        </span>
      </header>

      <main className="flex-1 overflow-y-auto p-6 custom-scrollbar">
        <div className="max-w-6xl mx-auto flex flex-col gap-6 pb-12">

          {/* Search + Selection */}
          <div className="glass-card p-5">
            <div className="flex items-center gap-3 mb-4">
              <div className="relative flex-1 max-w-md">
                <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#8c8f85]" />
                <input
                  type="text"
                  value={atcQuery}
                  onChange={e => setAtcQuery(e.target.value.toUpperCase())}
                  placeholder={locale === 'zh' ? 'ATC 代码前缀，如 L04AB, A10BJ, J01CA...' : 'ATC code prefix, e.g. L04AB, A10BJ, J01CA...'}
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-[#FDFCF7]/80 border border-[#b1b3a9]/30 text-sm placeholder:text-[#8c8f85] focus:outline-none focus:ring-2 focus:ring-[#31332c]/10 focus:border-[#5e6058] transition-all"
                />
                {searchLoading && <Loader2 size={16} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#565e71] animate-spin" />}
              </div>

              {/* Year selector */}
              <div className="flex gap-1">
                {availableYears.slice(0, 5).map(y => (
                  <button key={y} onClick={() => setYear(y)}
                    className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-all duration-200 ${
                      year === y ? 'bg-[#565e71] text-[#f7f7ff] shadow-sm' : 'bg-white/40 text-[#4a5264] border border-[#b1b3a9]/20 hover:bg-white/70'
                    }`}
                  >{y}</button>
                ))}
              </div>
            </div>

            {/* Drug selection */}
            {searchResults.length > 0 && (
              <div className="border-t border-[#b1b3a9]/20 pt-3">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs text-[#5e6058]">
                    {searchResults.length} {locale === 'zh' ? '个药品' : 'drugs'} — ATC: {atcQuery}
                  </span>
                  <div className="flex gap-2">
                    <button onClick={selectAll}
                      className="px-2.5 py-1 text-[10px] font-medium rounded-md bg-[#e0e8ff] text-[#465365] hover:bg-[#d6e3fb] transition-colors">
                      {locale === 'zh' ? '选前15个' : 'Select Max (15)'}
                    </button>
                    <button onClick={() => setSelectedDrugs(new Set())}
                      className="px-2.5 py-1 text-[10px] font-medium rounded-md bg-[#e2e3d9] text-[#454a4f] hover:bg-[#d9dbcf] transition-colors">
                      {locale === 'zh' ? '清空' : 'Clear'}
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {searchResults.map((drug, i) => {
                    const id = drug.drug_id || drug.Drug_ID || '';
                    const selected = selectedDrugs.has(id);
                    return (
                      <button key={id || i} onClick={() => { if (id) toggleDrug(id); }}
                        className={`flex items-center gap-2.5 px-3 py-2 rounded-xl border text-left transition-all duration-200 ${
                          selected
                            ? 'bg-[#31332c]/5 border-[#31332c]/20 shadow-sm'
                            : 'bg-white/50 border-[#b1b3a9]/20 hover:bg-white/80'
                        }`}
                        style={{ transitionTimingFunction: 'var(--ease-spring)' }}
                      >
                        <div className={`w-5 h-5 rounded-md flex items-center justify-center transition-colors ${
                          selected ? 'bg-[#31332c]' : 'bg-[#e2e3d9]'
                        }`}>
                          {selected && <Check size={12} className="text-white" />}
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="text-xs font-medium text-[#31332c] truncate">
                            {drug.generic_name_en}
                            {drug.generic_name_cn && <span className="text-[#8c8f85] ml-1">({drug.generic_name_cn})</span>}
                          </div>
                          <div className="text-[10px] text-[#8c8f85] flex gap-2">
                            <span className="font-mono">{drug.atc_code}</span>
                            {drug.brand_name_global && <span>® {drug.brand_name_global}</span>}
                          </div>
                        </div>
                        <div className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: DRUG_COLORS[i % DRUG_COLORS.length] }} />
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {atcQuery.length >= 3 && searchResults.length === 0 && !searchLoading && (
              <div className="text-center py-4 text-sm text-slate-400">
                {locale === 'zh' ? `未找到 ATC 前缀 "${atcQuery}" 对应的药品` : `No drugs found for ATC prefix "${atcQuery}"`}
              </div>
            )}
          </div>

          {/* Comparison Chart */}
          {selectedDrugs.size > 0 && (
            <div className="glass-card p-5">
                <h3 className="text-sm font-semibold text-[#31332c] mb-1 flex items-center gap-2">
                  <Layers size={16} className="text-[#565e71]" />
                  {locale === 'zh'
                    ? `${selectedDrugs.size} 种药品 × ${countries.length} 个国家 — ${year} 年中位单价对比`
                    : `${selectedDrugs.size} Drugs × ${countries.length} Countries — ${year} Median Unit Price`}
                </h3>
                <p className="text-[10px] text-[#8c8f85]">
                  {locale === 'zh'
                    ? '提示: 将光标悬停在图表上查看具体价格。图表按各国的最高价格排序。'
                    : 'Tip: Hover over the chart to see specific prices. Sorted by max price per country.'}
                </p>

              {loading ? (
                <div className="flex items-center justify-center py-16">
                  <Loader2 className="animate-spin text-indigo-400" size={24} />
                </div>
              ) : chartData.length > 0 ? (
                <ResponsiveContainer width="100%" height={Math.max(300, countries.length * 45)}>
                  <BarChart data={chartData} layout="vertical" margin={{ left: 60, right: 20, top: 10, bottom: 10 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis type="number" tick={{ fontSize: 10 }} tickFormatter={(v: number) => v >= 1 ? v.toFixed(1) : v.toFixed(3)} />
                    <YAxis type="category" dataKey="country" tick={{ fontSize: 11 }}
                      tickFormatter={(v: string) => `${getCountryLabel(v)}`} width={70} />
                    <Tooltip content={<CustomTooltip />} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    {drugNames.map((name, i) => (
                      <Bar key={`bar-${name}-${i}`} dataKey={name} fill={DRUG_COLORS[i % DRUG_COLORS.length]}
                        radius={[0, 4, 4, 0]} barSize={12} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="text-center py-8 text-sm text-slate-400">
                  {locale === 'zh' ? '无对比数据' : 'No comparison data'}
                </div>
              )}
            </div>
          )}

          {/* Data Matrix Table */}
          {selectedDrugs.size > 0 && compData.length > 0 && (
            <div className="glass-card p-5 overflow-x-auto">
              <h3 className="text-sm font-semibold text-slate-700 mb-3 flex items-center gap-2">
                <Info size={16} className="text-slate-400" />
                {locale === 'zh' ? '价格矩阵明细' : 'Price Matrix Detail'}
              </h3>
              <table className="w-full text-xs">
                <thead>
                  <tr className="bg-slate-50/80 border-b border-slate-200/50">
                    <th className="px-3 py-2 text-left font-semibold text-slate-500">{locale === 'zh' ? '国家' : 'Country'}</th>
                    {drugNames.map((name, i) => (
                      <th key={name} className="px-3 py-2 text-right font-semibold text-slate-500">
                        <span className="inline-block w-2 h-2 rounded-full mr-1" style={{ backgroundColor: DRUG_COLORS[i % DRUG_COLORS.length] }} />
                        {name}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {countries.sort().map(country => (
                    <tr key={country} className="border-t border-slate-100 hover:bg-indigo-50/20 transition-colors">
                      <td className="px-3 py-2 font-medium" style={{ color: 'var(--apple-text)' }}>{getCountryLabel(country)} &middot; {country}</td>
                      {drugNames.map((name, index) => {
                        const row = compData.find(r => r.Country === country && (r.generic_name_en || r.Drug_ID) === name);
                        return (
                          <td key={`td-${name}-${index}`} className="px-3 py-2 text-right font-mono">
                            {row ? (
                              <div>
                                <span className="text-[#31332c] font-medium">{row.median_price >= 1 ? row.median_price.toFixed(2) : row.median_price.toFixed(4)}</span>
                                <span className="text-[9px] text-[#5e6058] ml-1">({row.record_count})</span>
                              </div>
                            ) : (
                              <span className="text-[#b1b3a9]">—</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Empty state */}
          {selectedDrugs.size === 0 && searchResults.length === 0 && (
            <div className="glass-card p-12 text-center">
              <Layers size={40} className="text-slate-200 mx-auto mb-4" />
              <h3 className="text-base font-medium text-slate-500 mb-2">
                {locale === 'zh' ? '药物类别对比分析' : 'Drug Class Comparison'}
              </h3>
              <p className="text-sm text-slate-400 max-w-md mx-auto">
                {locale === 'zh'
                  ? '输入 ATC 代码前缀（至少 3 位），选择同类药品进行跨国价格比较。例如：L04AB（TNF抑制剂）、A10BJ（GLP-1受体激动剂）、J01CA（广谱青霉素）'
                  : 'Enter an ATC code prefix (min 3 chars) to find drugs in the same therapeutic class. E.g.: L04AB (TNF inhibitors), A10BJ (GLP-1 agonists), J01CA (broad-spectrum penicillins)'}
              </p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
