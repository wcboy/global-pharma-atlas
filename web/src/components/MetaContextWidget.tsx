import { useDrug, type DrugInfo } from '@/lib/drugContextValue';
import { useLocale } from '@/lib/localeContext';

export function MetaContextWidget() {
  const { drugInfo, drugId } = useDrug();
  const { t } = useLocale();

  if (!drugId) {
    return (
      <div className="glass-card p-6 flex flex-col items-center justify-center h-48 border border-[#b1b3a9]/10 rounded-lg">
        <span className="material-symbols-outlined text-4xl text-[#797c73] mb-4">biotech</span>
        <span className="font-label text-sm uppercase tracking-widest text-[#5e6058]">{t('country.selectCountry')}</span>
      </div>
    );
  }

  if (!drugInfo) {
    return (
      <div className="grid grid-cols-3 gap-6">
        {[1, 2, 3].map(i => (
          <div key={i} className="glass-card p-8 rounded-lg shadow-sm border border-[#b1b3a9]/10 animate-pulse">
            <div className="h-3 w-24 bg-[#e8e9e0] rounded mb-6"></div>
            <div className="h-10 w-32 bg-[#e8e9e0] rounded mb-3"></div>
            <div className="h-4 w-48 bg-[#e8e9e0] rounded"></div>
          </div>
        ))}
      </div>
    );
  }

  const info = drugInfo as DrugInfo & { country_counts?: Record<string, number> };
  const countryCounts = info.country_counts || {};
  const numMarkets = Object.keys(countryCounts).length;

  return (
    <div className="glass-card p-8 flex flex-col h-full animate-fade-in stagger-2 relative overflow-hidden group">
      <div className="relative z-10 flex flex-col h-full">
        <div className="flex justify-between items-center mb-8">
          <h3 className="font-headline text-2xl text-[color:var(--color-on-surface)] font-medium">Identity Metrics</h3>
          <span className="material-symbols-outlined text-[color:var(--color-secondary)] opacity-80">fingerprint</span>
        </div>

        <div className="space-y-6 flex-1">
          <div className="flex justify-between items-end border-b border-[color:var(--glass-border-darker)] pb-3">
            <span className="text-xs uppercase tracking-widest font-label opacity-70">Molecular<br/>Weight</span>
            <div className="text-right">
              <span className="font-mono text-lg font-medium">180.158</span>
              <span className="font-mono text-sm ml-1 opacity-80">g/mol</span>
            </div>
          </div>

          <div className="flex justify-between items-end border-b border-[color:var(--glass-border-darker)] pb-3">
            <span className="text-xs uppercase tracking-widest font-label opacity-70">Active Markets</span>
            <div className="text-right">
              <span className="font-mono text-lg font-medium text-[color:var(--color-secondary)]">{numMarkets}</span>
              <span className="font-mono text-sm ml-1 text-[color:var(--color-secondary)] opacity-80">Countries</span>
            </div>
          </div>

          <div className="flex justify-between items-end border-b border-[color:var(--glass-border-darker)] pb-3">
            <span className="text-xs uppercase tracking-widest font-label opacity-70">Formula</span>
            <div className="text-right">
              <span className="font-mono text-lg font-medium">C₉H₈O₄</span>
            </div>
          </div>
        </div>

        <div className="mt-8 flex items-center gap-2">
          <div className="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse"></div>
          <span className="text-[10px] uppercase font-bold tracking-widest text-blue-500/80">Live Intelligence Stream</span>
        </div>
      </div>

      <div className="absolute -right-4 -bottom-4 opacity-[0.03] group-hover:opacity-[0.06] transition-opacity pointer-events-none">
        <span className="material-symbols-outlined text-9xl">science</span>
      </div>
    </div>
  );
}
