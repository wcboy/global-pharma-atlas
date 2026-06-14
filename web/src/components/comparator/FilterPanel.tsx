/**
 * FilterPanel — Drug search + multi-select country/brand/drug-type checkboxes,
 * FX mode selector, and optimization toggles for the Cross-Country Comparator.
 */
import { useState, useEffect, useRef } from 'react';
import { Search, X, ChevronDown, ChevronUp } from 'lucide-react';
import { useComparator, type FxMode } from '@/lib/comparatorContextValue';
import { useLocale } from '@/lib/localeContext';

import { apiUrl } from '@/lib/apiBase';
import { normalizeFxSelection } from '@/lib/priceConversion';

import { getCountryLabel } from '@/components/ui/countryBadgeMeta';
import {
  PRICE_KINDS_ALL,
  countryMatchesPriceKindFilter,
  type PriceKind,
} from '@/lib/priceSemantics';

const PRICE_KIND_I18N_SUFFIX: Record<PriceKind, string> = {
  支付基准: 'payment',
  出厂价: 'ex_factory',
  零售价: 'retail',
  挂网价: 'listing',
};

interface DrugHit {
  drug_id: string;
  generic_name_en: string;
  generic_name_cn: string;
  brand_name_global: string;
}

export function FilterPanel() {
  const { state, filters, setState, selectDrug, clearDrug, toggleCountry } = useComparator();
  const { locale, t } = useLocale();
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<DrugHit[]>([]);
  const [showDrugDD, setShowDrugDD] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout>>(undefined);

  // Drug search
  useEffect(() => {
    let cancelled = false;
    if (query.length < 2) {
      queueMicrotask(() => {
        if (!cancelled) {
          setHits([]);
          setShowDrugDD(false);
        }
      });
      return () => { cancelled = true; };
    }
    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(async () => {
      try {
        const r = await fetch(apiUrl(`/api/search?q=${encodeURIComponent(query)}`));
        const data = await r.json();
        if (!cancelled) {
          setHits(data.slice(0, 20));
          setShowDrugDD(true);
        }
      } catch {
        if (!cancelled) setHits([]);
      }
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(debounceRef.current);
    };
  }, [query]);

  const FX_MODES: { mode: FxMode; en: string; zh: string }[] = [
    { mode: 'raw', en: 'Raw', zh: '原始货币' },
    { mode: 'historical', en: 'Historical FX', zh: '同期历史' },
    { mode: 'latest', en: 'Latest FX', zh: '最新汇率' },
    { mode: 'ppp', en: 'PPP Adj.', zh: 'PPP 调整' },
  ];

  const CURRENCIES = ['USD', 'EUR', 'GBP', 'JPY', 'CNY', 'AUD', 'KRW', 'TWD'];
  const targetCurrencies = state.fxMode === 'ppp' ? ['INTL'] : CURRENCIES;

  const priceKindLabel = (kind: PriceKind) =>
    t(`comparator.pk.${PRICE_KIND_I18N_SUFFIX[kind]}`);

  const togglePriceKind = (kind: PriceKind) => {
    const pf = state.priceKindFilters;
    const has = pf.includes(kind);
    if (has && pf.length <= 1) return;
    const nextPf = has ? pf.filter((k) => k !== kind) : [...pf, kind];
    const nextCountries = state.countries.filter((c) =>
      countryMatchesPriceKindFilter(c, nextPf),
    );
    setState({ priceKindFilters: nextPf, countries: nextCountries });
  };

  const visibleCountries =
    filters?.countries?.filter((c) =>
      countryMatchesPriceKindFilter(c.Country, state.priceKindFilters),
    ) ?? [];

  return (
    <div className="glass-panel rounded-2xl p-4 mb-4">
      {/* Drug Search */}
      <div className="relative mb-3">
        {state.drugId ? (
          <div className="flex items-center justify-between bg-[#FDFCF7] border border-[#b1b3a9]/20 rounded-xl px-4 py-2.5 shadow-sm">
            <div>
              <span className="text-sm font-semibold text-[#31332c]">{state.drugLabel}</span>
              <span className="text-xs text-[#5e6058] ml-2 font-mono">{state.drugId}</span>
            </div>
            <button onClick={clearDrug} className="text-[#8c8f85] hover:text-[#31332c] transition-colors">
              <X size={16} />
            </button>
          </div>
        ) : (
          <div className="relative">
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#8c8f85]" />
            <input
              type="text"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder={locale === 'zh' ? '搜索药品 (INN / ATC / 商品名)...' : 'Search drug (INN / ATC / brand)...'}
              className="w-full pl-9 pr-4 py-2.5 rounded-xl border border-[#b1b3a9]/30 bg-white/80 text-sm focus:outline-none focus:ring-1 focus:ring-[#8c8f85] focus:border-[#8c8f85] backdrop-blur-sm transition-all text-[#31332c] placeholder:text-[#a0a399]"
            />
          </div>
        )}

        {/* Drug dropdown */}
        {showDrugDD && hits.length > 0 && (
          <div className="absolute z-50 top-full mt-1 w-full bg-white border border-[#b1b3a9]/20 rounded-xl shadow-lg max-h-72 overflow-y-auto animate-fade-in">
            {hits.map(h => (
              <button
                key={h.drug_id}
                className="w-full text-left px-4 py-2.5 hover:bg-[#FDFCF7] transition-colors text-sm border-b border-[#f0f0ed] last:border-0"
                onClick={() => {
                  selectDrug(h.drug_id, `${h.generic_name_en} (${h.brand_name_global || h.drug_id})`);
                  setShowDrugDD(false);
                  setQuery('');
                }}
              >
                <div className="font-medium text-[#31332c]">{h.generic_name_en}</div>
                <div className="text-xs text-[#5e6058]">{h.generic_name_cn} · {h.brand_name_global} · <span className="font-mono">{h.drug_id}</span></div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Collapse toggle */}
      <button onClick={() => setCollapsed(!collapsed)} className="flex items-center gap-1 text-xs text-[#8c8f85] hover:text-[#31332c] mb-2 transition-colors font-medium">
        {collapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
        {collapsed ? (locale === 'zh' ? '展开筛选' : 'Expand Filters') : (locale === 'zh' ? '收起筛选' : 'Collapse Filters')}
      </button>

      {!collapsed && (
        <div className="space-y-3 animate-fade-in">
          {/* Price type → filter which countries appear */}
          <div>
            <div className="text-xs font-semibold text-[#8c8f85] uppercase tracking-wider mb-1">
              {t('comparator.priceKindFilter')}
            </div>
            <p className="text-[10px] text-[#8c8f85] leading-snug mb-2">{t('comparator.priceKindHint')}</p>
            <div className="flex flex-wrap gap-1.5">
              {PRICE_KINDS_ALL.map((kind) => {
                const active = state.priceKindFilters.includes(kind);
                return (
                  <button
                    key={kind}
                    type="button"
                    onClick={() => togglePriceKind(kind)}
                    title={
                      locale === 'zh'
                        ? `${kind}（taxonomy）`
                        : `${priceKindLabel(kind)} (see priceSemantics.ts)`
                    }
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200 ${
                      active
                        ? 'bg-[#4a5568] text-[#f7f7ff] shadow-sm'
                        : 'bg-white/70 text-[#5e6058] border border-[#b1b3a9]/30 hover:bg-white opacity-65'
                    }`}
                  >
                    {priceKindLabel(kind)}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Country checkboxes */}
          {filters?.countries && filters.countries.length > 0 && (
            <div>
              <div className="text-xs font-semibold text-[#8c8f85] uppercase tracking-wider mb-1.5">
                {locale === 'zh' ? '国家' : 'Countries'}
                {visibleCountries.length < filters.countries.length && (
                  <span className="normal-case font-normal text-[#b1b3a9] ml-1">
                    ({visibleCountries.length}/{filters.countries.length})
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {visibleCountries.map(c => {
                  const active = state.countries.includes(c.Country);
                  return (
                    <button
                      key={c.Country}
                      onClick={() => toggleCountry(c.Country)}
                      className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200 ${
                        active
                          ? 'bg-[#565e71] text-[#f7f7ff] shadow-sm'
                          : 'bg-white/70 text-[#5e6058] border border-[#b1b3a9]/30 hover:bg-white'
                      }`}
                    >
                      {getCountryLabel(c.Country)} {filters.countryLabels[c.Country] || c.Country}
                      <span className={`text-[10px] ml-1 ${active ? 'opacity-70' : 'text-[#8c8f85]'}`}>({c.cnt})</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Drug Type checkboxes */}
          {filters?.drugTypes && filters.drugTypes.length > 0 && (
            <div className="mt-4">
              <div className="text-xs font-semibold text-[#8c8f85] uppercase tracking-wider mb-1.5">Drug Type</div>
              <div className="flex flex-wrap gap-1.5">
                {filters.drugTypes.map(dt => {
                  const active = state.drugTypes.includes(dt.name);
                  return (
                    <button
                      key={dt.name}
                      onClick={() => setState({
                        drugTypes: active
                          ? state.drugTypes.filter(x => x !== dt.name)
                          : [...state.drugTypes, dt.name]
                      })}
                      className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200 ${
                        active ? 'bg-[#5c7a6e] text-white shadow-sm' : 'bg-white/70 text-[#5e6058] border border-[#b1b3a9]/30 hover:bg-white'
                      }`}
                    >
                      {dt.name} <span className={`text-[10px] ml-1 ${active ? 'opacity-70' : 'text-[#8c8f85]'}`}>({dt.count})</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="mt-4">
            <div className="text-xs font-semibold text-[#8c8f85] uppercase tracking-wider mb-1.5">{locale === 'zh' ? '汇率模式' : 'FX Mode'}</div>
            <div className="flex gap-1 bg-[#FDFCF7] p-1 rounded-lg border border-[#b1b3a9]/20 w-fit">
              {FX_MODES.map(m => (
                <button
                  key={m.mode}
                  onClick={() => setState(normalizeFxSelection(m.mode, state.targetCurrency))}
                  className={`px-3 py-1 rounded-md text-xs font-medium transition-all duration-200 ${
                    state.fxMode === m.mode
                      ? 'bg-white text-[#31332c] shadow-sm border border-[#e2e3d9]'
                      : 'text-[#8c8f85] hover:text-[#5e6058] hover:bg-black/5'
                  }`}
                >
                  {locale === 'zh' ? m.zh : m.en}
                </button>
              ))}
            </div>
            {state.fxMode !== 'raw' && (
              <select
                value={state.targetCurrency}
                onChange={e => setState(normalizeFxSelection(state.fxMode, e.target.value))}
                className="mt-2 text-xs border border-[#b1b3a9]/30 rounded-lg px-2 py-1.5 bg-white/80 focus:ring-1 focus:ring-[#8c8f85] focus:border-[#8c8f85] outline-none text-[#31332c]"
              >
                {targetCurrencies.map(c => (
                  <option key={c} value={c}>{c === 'INTL' ? 'PPP International $' : c}</option>
                ))}
              </select>
            )}
          </div>

          <div className="mt-4">
            <div className="text-xs font-semibold text-[#8c8f85] uppercase tracking-wider mb-2">{locale === 'zh' ? '优化选项' : 'Optimizations'}</div>
            <div className="flex flex-col gap-1.5">
              {[
                { key: 'itExf' as const, en: 'IT: Retail→ExF (÷1.65)', zh: '意大利: 零售→出厂' },
                { key: 'ukPaf' as const, en: 'UK: NIC→Net PAF', zh: '英国: PAF 折扣' },
                { key: 'analyzeCombo' as const, en: 'Analyze Combos', zh: '复方药分析' },
                { key: 'splitByDrugType' as const, en: 'Orig. vs Generic', zh: '原研 vs 仿制' },
                { key: 'showCnAvg' as const, en: 'CN Avg. Overlay', zh: 'CN 省均价叠加' },
              ].map(opt => (
                <label key={opt.key} className="flex items-center gap-2 text-xs text-[#5e6058] cursor-pointer select-none group">
                  <div className="relative flex items-center justify-center">
                    <input
                      type="checkbox"
                      checked={state[opt.key]}
                      onChange={() => setState({ [opt.key]: !state[opt.key] })}
                      className="w-4 h-4 rounded border-[#b1b3a9]/40 text-[#565e71] focus:ring-[#565e71] focus:ring-opacity-50 transition-all cursor-pointer peer appearance-none checked:bg-[#565e71] checked:border-[#565e71]"
                    />
                    <svg className="absolute w-2.5 h-2.5 text-white pointer-events-none opacity-0 peer-checked:opacity-100" viewBox="0 0 14 10" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <polyline points="1.5 6 4.5 9 10.5 1"></polyline>
                    </svg>
                  </div>
                  <span className="group-hover:text-[#31332c] transition-colors">{locale === 'zh' ? opt.zh : opt.en}</span>
                </label>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
