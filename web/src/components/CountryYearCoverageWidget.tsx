/**
 * Browse tab — per-country Fact_Pricing year span (replaces Squeeze Rate card).
 * Styling aligned with former SqueezeRateWidget (glass-card, headline, mono).
 */
import { useDrug } from '@/lib/drugContextValue';
import { useLocale } from '@/lib/localeContext';
import { getCountryLabel } from '@/components/ui/countryBadgeMeta';

export function CountryYearCoverageWidget() {
  const { drugId, drugInfo } = useDrug();
  const { t } = useLocale();

  const ranges = drugInfo?.country_year_ranges;
  const counts = drugInfo?.country_counts;
  const rows =
    ranges != null
      ? Object.entries(ranges)
          .map(([country, span]) => ({
            country,
            minY: span.min_year,
            maxY: span.max_year,
            cnt: counts?.[country],
          }))
          .sort((a, b) => a.country.localeCompare(b.country))
      : [];

  if (!drugId) {
    return (
      <div className="glass-card p-8 rounded-lg shadow-sm border border-[#b1b3a9]/10 flex flex-col min-h-[400px]">
        <h4 className="font-headline text-xl font-semibold mb-2 text-[color:var(--color-on-surface)]">
          {t('coverage.title')}
        </h4>
        <p className="text-xs text-[#5e6058] font-label uppercase tracking-widest">
          {t('coverage.empty')}
        </p>
      </div>
    );
  }

  return (
    <div className="glass-card p-8 flex flex-col h-full min-h-[400px] group transition-all duration-500 relative overflow-hidden">
      <div className="relative z-10 flex flex-col flex-1 min-h-0">
      <div className="flex justify-between items-center mb-8">
        <h4 className="font-headline text-2xl font-medium text-[color:var(--color-on-surface)]">
          {t('coverage.title')}
        </h4>
        <span className="material-symbols-outlined text-[color:var(--color-secondary)] opacity-80">
          date_range
        </span>
      </div>

      <p className="text-xs text-[color:var(--color-secondary)] mb-6 font-label uppercase tracking-widest opacity-80 border-b border-[color:var(--glass-border-darker)] pb-4">
        {t('coverage.subtitle')}
      </p>

      {rows.length === 0 ? (
        <div className="flex-1 flex items-center justify-center font-mono text-[color:var(--color-secondary)] text-sm opacity-60">
          {t('coverage.noRows')}
        </div>
      ) : (
        <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar pr-1 space-y-0">
          {rows.map((r, i) => (
            <div
              key={r.country}
              className={`flex items-center justify-between gap-3 py-3.5 border-b border-[color:var(--glass-border-darker)]/80 last:border-0 ${
                i === 0 ? 'pt-0' : ''
              }`}
            >
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium text-[color:var(--color-on-surface)] truncate">
                  {getCountryLabel(r.country)}{' '}
                  <span className="font-mono text-[11px] text-[color:var(--color-secondary)] opacity-80">
                    {r.country}
                  </span>
                </div>
              </div>
              <div className="shrink-0 text-right">
                <span className="font-mono text-sm font-medium text-[color:var(--color-on-surface)] tabular-nums">
                  {r.minY === r.maxY ? String(r.minY) : `${r.minY}–${r.maxY}`}
                </span>
                {r.cnt != null && (
                  <div className="text-[10px] font-mono text-[color:var(--color-secondary)] opacity-70 tabular-nums">
                    {r.cnt.toLocaleString()} {t('coverage.records')}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="mt-6 flex items-center gap-2 shrink-0">
        <div className="w-1.5 h-1.5 rounded-full bg-emerald-500/80 animate-pulse" />
        <span className="text-[10px] uppercase font-bold tracking-widest text-emerald-700/70">
          {t('coverage.footer')}
        </span>
      </div>
      </div>

      <div className="absolute -right-4 -bottom-4 opacity-[0.03] group-hover:opacity-[0.06] transition-opacity pointer-events-none">
        <span className="material-symbols-outlined text-9xl">calendar_month</span>
      </div>
    </div>
  );
}
