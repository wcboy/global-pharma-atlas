import { useState, useEffect, type ReactNode } from 'react';
import { Loader2 } from 'lucide-react';
import { useDrug } from '@/lib/drugContextValue';
import { fetchCountrySummary } from '@/lib/api';

// Reusable layout for country-specific group-based data
interface CountryGenericProps {
  country: string;
  title: string;
  icon: ReactNode;
  accentColor: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  renderContent: (data: any, year: number) => ReactNode;
}

export function CountryWidgetGeneric({ country, title, icon, accentColor, renderContent }: CountryGenericProps) {
  const { drugId } = useDrug();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [year, setYear] = useState(2024);

  useEffect(() => {
    if (!drugId) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });
    fetchCountrySummary(country, drugId, year)
      .then(res => { if (!cancelled) setData(res); })
      .catch(() => { if (!cancelled) setData(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [drugId, year, country]);

  const visibleData = drugId ? data : null;
  const isLoading = Boolean(drugId) && loading;

  if (isLoading) {
    return <div className="flex items-center justify-center py-12"><Loader2 className="animate-spin text-slate-300" size={24} /></div>;
  }

  if (!visibleData) {
    return <div className="text-center py-8 text-slate-400 text-sm">No {country} data available ({year}).</div>;
  }

  return (
    <div className="flex flex-col gap-4 animate-fade-in">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          {icon}
          <span className="text-sm font-medium text-slate-700">{title}</span>
        </div>
        <div className="flex gap-1">
          {[2022, 2023, 2024].map(y => (
            <button key={y} onClick={() => setYear(y)}
              className={`px-2.5 py-1 text-xs rounded-lg transition-all duration-200 ${year === y ? `text-white shadow-sm` : 'bg-slate-100 text-slate-500 hover:bg-slate-200'}`}
              style={year === y ? { backgroundColor: accentColor, transitionTimingFunction: 'var(--ease-spring)' } : { transitionTimingFunction: 'var(--ease-spring)' }}
            >{y}</button>
          ))}
        </div>
      </div>
      {renderContent(visibleData, year)}
    </div>
  );
}

// --- Primitives shared by per-country widgets in CountryWidgets.tsx ---
//
// `KpiCard` and `SectionCard` exist to collapse the ~35 / ~13 inline glass-card
// repetitions found across per-country render functions. They are intentionally
// thin: each takes a small props bag and renders one block of Tailwind. No
// behaviour, no data fetching.

/**
 * Glass KPI card — label / large value / optional subtitle.
 *
 * For complex value layouts (icons inline with text, badges, etc.), pass
 * `children` instead of `value`; the wrapper `<div className="text-lg font-mono ...">`
 * is omitted in that case so the consumer fully controls the body.
 */
export function KpiCard({
  label,
  value,
  valueClass = 'text-slate-700',
  subtitle,
  children,
}: {
  label: ReactNode;
  value?: ReactNode;
  valueClass?: string;
  subtitle?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="bg-white/50 border border-slate-200/50 rounded-2xl p-3.5 hover-lift">
      <div className="text-slate-400 text-[10px] uppercase tracking-wider mb-1">{label}</div>
      {value !== undefined && <div className={`text-lg font-mono ${valueClass}`}>{value}</div>}
      {children}
      {subtitle != null && <div className="text-[10px] text-slate-400 mt-0.5">{subtitle}</div>}
    </div>
  );
}

/**
 * Glass section card — optional `icon + title` header, then body.
 *
 * `gap` selects the vertical rhythm:
 *   • undefined → no flex layout; the header carries its own `mb-3`.
 *   • 2 or 3     → wrapper becomes `flex flex-col gap-{n}` and the header
 *                  drops its bottom margin.
 *
 * Roughly: pass `gap` whenever the body has multiple equally-spaced children
 * (lists, grids), leave it off when there's a single content block.
 */
export function SectionCard({
  icon,
  title,
  gap,
  children,
}: {
  icon?: ReactNode;
  title?: ReactNode;
  gap?: 2 | 3;
  children: ReactNode;
}) {
  const wrapper = gap
    ? `bg-white/40 border border-slate-200/50 rounded-2xl p-4 flex flex-col gap-${gap}`
    : 'bg-white/40 border border-slate-200/50 rounded-2xl p-4';
  const header = gap
    ? 'text-xs font-semibold text-slate-500 uppercase tracking-wider flex items-center gap-2'
    : 'text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3 flex items-center gap-2';
  return (
    <div className={wrapper}>
      {title != null && (
        <h5 className={header}>
          {icon}
          {title}
        </h5>
      )}
      {children}
    </div>
  );
}
