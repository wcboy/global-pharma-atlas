/**
 * ComparatorModule — Top-level layout for the Cross-Country Comparator.
 * Wraps FilterPanel + CrossCountryChart + PricingTable in a ComparatorProvider.
 */
import { ComparatorProvider } from '@/lib/ComparatorContext';
import { FilterPanel } from '@/components/comparator/FilterPanel';
import { CrossCountryChart } from '@/components/comparator/CrossCountryChart';
import { PricingTable } from '@/components/comparator/PricingTable';
import { CrossCountryExportButton } from '@/components/comparator/CrossCountryExportButton';
import { useLocale } from '@/lib/localeContext';
import { ChevronRight } from 'lucide-react';

function ComparatorContent() {
  const { locale } = useLocale();

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden">
      {/* Breadcrumb */}
      <header className="h-14 border-b border-[#b1b3a9]/20 flex items-center px-6 shrink-0 bg-[#FDFCF7]/60 backdrop-blur-md">
        <div className="flex items-center text-xs font-label uppercase tracking-[0.2em] text-[#5e6058]">
          <span>{locale === 'zh' ? '跨国价格比较器' : 'Cross-Country Comparator'}</span>
          <ChevronRight size={14} className="mx-2" />
          <span className="text-[#31332c] font-semibold">
            {locale === 'zh' ? 'FX / PPP 跨国比较' : 'FX / PPP Cross-Country Comparison'}
          </span>
        </div>
      </header>

      {/* Main canvas */}
      <main className="flex-1 overflow-y-auto w-full p-6 custom-scrollbar">
        <div className="max-w-6xl mx-auto flex flex-col gap-4 pb-12">
          <div className="animate-fade-in stagger-1">
            <FilterPanel />
          </div>
          <div className="animate-fade-in stagger-1">
            <CrossCountryExportButton />
          </div>
          <div className="animate-fade-in stagger-2">
            <CrossCountryChart />
          </div>
          <div className="animate-fade-in stagger-3">
            <PricingTable />
          </div>
        </div>
      </main>
    </div>
  );
}

export function ComparatorModule() {
  return (
    <ComparatorProvider>
      <ComparatorContent />
    </ComparatorProvider>
  );
}
