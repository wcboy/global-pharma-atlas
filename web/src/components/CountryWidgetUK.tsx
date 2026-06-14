import { useState, useEffect } from 'react';
import { Shield, Loader2, AlertTriangle } from 'lucide-react';
import { useDrug } from '@/lib/drugContextValue';
import { fetchUKTariffSummary, type UKTariffCategory } from '@/lib/api';

// PAF discount factors for reference display
const PAF_FACTORS: Record<string, { factor: number; label: string; color: string }> = {
  A: { factor: 0.926, label: 'Cat A (Basic)', color: 'hsl(200, 70%, 55%)' },
  C: { factor: 0.730, label: 'Cat C (Specials)', color: 'hsl(35, 80%, 55%)' },
  M: { factor: 0.950, label: 'Cat M (Generic)', color: 'hsl(160, 60%, 50%)' },
};

export function CountryWidgetUK() {
  const { drugId } = useDrug();
  const [data, setData] = useState<UKTariffCategory[]>([]);
  const [loading, setLoading] = useState(false);
  const [year, setYear] = useState(2024);

  useEffect(() => {
    if (!drugId) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });
    fetchUKTariffSummary(drugId, year)
      .then(res => { if (!cancelled) setData(res.categories); })
      .catch(() => { if (!cancelled) setData([]); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [drugId, year]);

  const visibleData = drugId ? data : [];
  const isLoading = Boolean(drugId) && loading;

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="animate-spin text-slate-300" size={24} />
      </div>
    );
  }

  if (visibleData.length === 0) {
    return (
      <div className="text-center py-8 text-slate-400 text-sm">
        No UK Drug Tariff data available for this drug ({year}).
      </div>
    );
  }

  const totalRecords = visibleData.reduce((sum, d) => sum + d.record_count, 0);
  const totalConcessions = visibleData.reduce((sum, d) => sum + d.concession_count, 0);

  return (
    <div className="flex flex-col gap-4 animate-fade-in">
      {/* Header with year selector */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Shield size={16} className="text-blue-500" />
          <span className="text-sm font-medium text-slate-700">
            UK Drug Tariff — PAF Analysis
          </span>
          <span className="text-xs text-slate-400">
            {totalRecords} records · {totalConcessions > 0 ? `${totalConcessions} concessions` : 'no concessions'}
          </span>
        </div>
        <div className="flex gap-1">
          {[2022, 2023, 2024].map(y => (
            <button
              key={y}
              onClick={() => setYear(y)}
              className={`px-2.5 py-1 text-xs rounded-lg transition-all duration-200 ${
                year === y
                  ? 'bg-blue-500 text-white shadow-sm shadow-blue-500/20'
                  : 'bg-slate-100 text-slate-500 hover:bg-slate-200'
              }`}
              style={{ transitionTimingFunction: 'var(--ease-spring)' }}
            >
              {y}
            </button>
          ))}
        </div>
      </div>

      {/* Tariff category cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {visibleData.filter(d => d.category).map(cat => {
          const paf = PAF_FACTORS[cat.category || ''];
          const hasPAF = !!paf;
          const savings = hasPAF && cat.median_price_gbp && cat.median_paf_adjusted
            ? ((1 - cat.median_paf_adjusted / cat.median_price_gbp) * 100)
            : null;

          return (
            <div
              key={cat.category}
              className="bg-white/50 border border-slate-200/50 rounded-2xl p-4 flex flex-col gap-3 hover-lift"
            >
              {/* Category badge */}
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div
                    className="w-3 h-3 rounded-full"
                    style={{ backgroundColor: paf?.color || '#aaa' }}
                  />
                  <span className="text-sm font-semibold text-slate-800">
                    {paf?.label || `Cat ${cat.category}`}
                  </span>
                </div>
                <span className="text-[10px] text-slate-400 font-mono">
                  {cat.record_count} records
                </span>
              </div>

              {/* Price metrics */}
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div>
                  <div className="text-slate-400 mb-0.5">List Price (Unit)</div>
                  <div className="text-slate-800 font-mono text-lg">
                    £{cat.median_price_gbp ? (cat.median_price_gbp < 1 ? cat.median_price_gbp.toFixed(4) : cat.median_price_gbp.toFixed(2)) : '—'}
                  </div>
                </div>
                <div>
                  <div className="text-slate-400 mb-0.5">PAF-Adjusted</div>
                  <div className="text-emerald-600 font-mono text-lg">
                    £{cat.median_paf_adjusted ? (cat.median_paf_adjusted < 1 ? cat.median_paf_adjusted.toFixed(4) : cat.median_paf_adjusted.toFixed(2)) : '—'}
                  </div>
                </div>
              </div>

              {/* PAF discount bar */}
              {hasPAF && (
                <div>
                  <div className="flex items-center justify-between text-[10px] mb-1">
                    <span className="text-slate-400">PAF Discount: ×{paf.factor}</span>
                    {savings !== null && (
                      <span className="text-emerald-600">
                        -{savings.toFixed(1)}% savings
                      </span>
                    )}
                  </div>
                  <div className="h-1.5 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{
                        width: `${(1 - paf.factor) * 100 * 5}%`,
                        backgroundColor: paf.color,
                        transitionTimingFunction: 'var(--ease-spring)',
                      }}
                    />
                  </div>
                </div>
              )}

              {/* Concession flag */}
              {cat.concession_count > 0 && (
                <div className="flex items-center gap-1.5 text-amber-500 text-[10px]">
                  <AlertTriangle size={10} />
                  <span>{cat.concession_count} concession price(s) active</span>
                </div>
              )}

              {/* Price range */}
              <div className="text-[10px] text-slate-400 font-mono">
                Range: £{cat.min_price_gbp ? (cat.min_price_gbp < 1 ? cat.min_price_gbp.toFixed(4) : cat.min_price_gbp.toFixed(2)) : '?'} – £{cat.max_price_gbp ? (cat.max_price_gbp < 1 ? cat.max_price_gbp.toFixed(4) : cat.max_price_gbp.toFixed(2)) : '?'}
              </div>
            </div>
          );
        })}
      </div>

      {/* Uncategorized records (if any) */}
      {visibleData.some(d => !d.category) && (
        <div className="text-[10px] text-slate-400 italic">
          + {visibleData.find(d => !d.category)?.record_count ?? 0} records without tariff category
        </div>
      )}
    </div>
  );
}
