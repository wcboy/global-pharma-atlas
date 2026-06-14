/**
 * PricingTable — Paginated data table grouped by country,
 * with Detail columns and FX/PPP converted prices.
 */
import { useState, useEffect, useMemo } from 'react';
import { ChevronLeft, ChevronRight, ChevronDown, ChevronUp } from 'lucide-react';
import { useComparator } from '@/lib/comparatorContextValue';
import { useLocale } from '@/lib/localeContext';

import { apiUrl } from '@/lib/apiBase';
import { convertPrice } from '@/lib/priceConversion';

import { getCountryLabel } from '@/components/ui/countryBadgeMeta';
import { buildCrossCountryQueryParams } from './queryParams';

interface PricingRow {
  Drug_ID: string;
  Country: string;
  Currency: string;
  Year: string | number;
  Month: string | number;
  Price_Raw: number | null;
  Unit_Price_Raw: number | null;
  Drug_Type?: string;
  generic_name_en?: string;
  brand_name_global?: string;
  Normalized_Spec_Value?: number;
  Unit?: string;
  Pack_Size?: number;
  detail_id?: string;
  [key: string]: unknown;
}

interface CountryData {
  total: number;
  page: number;
  per_page: number;
  pages: number;
  label: string;
  rows: PricingRow[];
}

export function PricingTable() {
  const { state, fxRates, pppFactors } = useComparator();
  const { locale } = useLocale();
  const [data, setData] = useState<Record<string, CountryData>>({});
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [expandedCountry, setExpandedCountry] = useState<string | null>(null);
  const pricingQuery = useMemo(() => {
    if (!state.drugId) return '';
    const params = buildCrossCountryQueryParams(state);
    params.set('page', String(page));
    params.set('per_page', '20');
    return params.toString();
  }, [state, page]);

  useEffect(() => {
    if (!state.drugId || !pricingQuery) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });

    fetch(apiUrl(`/api/pricing?${pricingQuery}`))
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(d => {
        if (cancelled) return;
        if (d && typeof d === 'object' && !d.error) {
          setData(d);
          setExpandedCountry((current) => current ?? Object.keys(d)[0] ?? null);
        } else {
          console.warn('Pricing API returned error:', d?.error);
          setData({});
        }
      })
      .catch(e => {
        if (!cancelled) {
          console.error('Pricing fetch failed:', e);
          setData({});
        }
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [state.drugId, pricingQuery]);

  const formatPrice = (val: number | null | undefined) => {
    if (val == null) return '—';
    if (Math.abs(val) >= 1) return val.toFixed(2);
    if (Math.abs(val) >= 0.01) return val.toFixed(4);
    return val.toFixed(6);
  };

  const getConvertedPrice = (row: PricingRow, field: 'Unit_Price_Raw' | 'Price_Raw') => {
    const val = row[field];
    if (val == null) return null;
    const year = String(row.Year).trim();
    const month = String(row.Month || '01').trim().padStart(2, '0');
    return convertPrice(val, row.Currency, row.Country, year, month, state.fxMode, state.targetCurrency, fxRates, pppFactors);
  };

  // Core columns always shown
  const CORE_COLS = [
    { key: 'Year', label: locale === 'zh' ? '年' : 'Year', w: 'w-14' },
    { key: 'Month', label: locale === 'zh' ? '月' : 'Mo', w: 'w-10' },
    { key: 'Currency', label: locale === 'zh' ? '货币' : 'Curr', w: 'w-12' },
    { key: 'Unit_Price_Raw', label: locale === 'zh' ? '单价' : 'Unit Price', w: 'w-24', isPrice: true },
    { key: 'Price_Raw', label: locale === 'zh' ? '包装价' : 'Pack Price', w: 'w-24', isPrice: true },
  ];

  if (state.fxMode !== 'raw') {
    CORE_COLS.push({
      key: '_converted', label: `${state.targetCurrency}`, w: 'w-24', isPrice: true
    });
  }

  CORE_COLS.push(
    { key: 'Drug_Type', label: 'Type', w: 'w-20', isPrice: false },
    { key: 'Quote_Unit', label: locale === 'zh' ? '报价单位' : 'Quote', w: 'w-24', isPrice: false },
    { key: 'Normalization_Strategy', label: locale === 'zh' ? '换算口径' : 'Basis', w: 'w-48', isPrice: false },
    { key: 'Normalized_Spec_Value', label: 'Spec', w: 'w-16', isPrice: false },
    { key: 'Pack_Size', label: 'Pack', w: 'w-12', isPrice: false },
  );

  if (!state.drugId) {
    return (
      <div className="glass-panel rounded-2xl p-6 flex items-center justify-center h-40">
        <div className="text-sm text-slate-400">{locale === 'zh' ? '选择药品后查看定价明细' : 'Select a drug to view pricing details'}</div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="glass-panel rounded-2xl p-6 flex items-center justify-center h-40">
        <div className="text-sm text-slate-400 animate-pulse">{locale === 'zh' ? '加载表格...' : 'Loading table...'}</div>
      </div>
    );
  }

  const countries = Object.entries(data);
  if (countries.length === 0) {
    return (
      <div className="glass-panel rounded-2xl p-6 flex items-center justify-center h-40">
        <div className="text-sm text-slate-400">{locale === 'zh' ? '无数据' : 'No data'}</div>
      </div>
    );
  }

  return (
    <div className="glass-panel rounded-2xl overflow-hidden">
      <h3 className="text-sm font-semibold text-slate-700 px-4 pt-4 pb-2">
        {locale === 'zh' ? '定价明细表' : 'Pricing Detail Table'}
      </h3>

      {countries.map(([country, cdata]) => (
        <div key={country} className="border-t border-slate-100">
          {/* Country header */}
          <button
            onClick={() => setExpandedCountry(expandedCountry === country ? null : country)}
            className="w-full flex items-center justify-between px-4 py-2.5 hover:bg-slate-50/60 transition-colors"
          >
            <span className="text-sm font-medium" style={{ color: 'var(--apple-text)' }}>
              {getCountryLabel(country)} {cdata.label}
              <span className="text-xs text-slate-400 ml-2">({cdata.total} {locale === 'zh' ? '条' : 'rows'})</span>
            </span>
            {expandedCountry === country ? <ChevronUp size={16} className="text-slate-400" /> : <ChevronDown size={16} className="text-slate-400" />}
          </button>

          {/* Table */}
          {expandedCountry === country && (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="bg-slate-50/80">
                    {CORE_COLS.map(col => (
                      <th key={col.key} className={`px-2 py-1.5 text-left font-semibold text-slate-500 ${col.w}`}>
                        {col.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {cdata.rows.map((row, i) => (
                    <tr key={i} className="border-t border-slate-50 hover:bg-indigo-50/30 transition-colors">
                      {CORE_COLS.map(col => {
                        if (col.key === '_converted') {
                          const cv = getConvertedPrice(row, 'Unit_Price_Raw');
                          return <td key={col.key} className="px-2 py-1.5 text-right font-mono text-indigo-600">{formatPrice(cv)}</td>;
                        }
                        const val = row[col.key as keyof PricingRow];
                        const display = col.isPrice ? formatPrice(val as number) : (val ?? '—');
                        return (
                          <td key={col.key} className={`px-2 py-1.5 ${col.isPrice ? 'text-right font-mono' : ''} text-slate-700`}>
                            {String(display)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* Pagination */}
              {cdata.pages > 1 && (
                <div className="flex items-center justify-center gap-2 py-2 text-xs text-slate-500">
                  <button
                    onClick={() => setPage(p => Math.max(1, p - 1))}
                    disabled={page <= 1}
                    className="p-1 rounded hover:bg-slate-100 disabled:opacity-30"
                  >
                    <ChevronLeft size={14} />
                  </button>
                  <span>{page} / {cdata.pages}</span>
                  <button
                    onClick={() => setPage(p => Math.min(cdata.pages, p + 1))}
                    disabled={page >= cdata.pages}
                    className="p-1 rounded hover:bg-slate-100 disabled:opacity-30"
                  >
                    <ChevronRight size={14} />
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
