import { useState, useEffect, useRef } from 'react';
import { Search, X } from 'lucide-react';
import { searchDrugs, fetchDrugMeta, type SearchResult } from '@/lib/api';
import { useDrug } from '@/lib/drugContextValue';
import { useLocale } from '@/lib/localeContext';

/** Human-readable source labels for chain-search matches */
const SOURCE_LABELS: Record<string, string> = {
  'Detail_JP.JP_ProductName': 'JP Product',
  'Detail_AU.AU_Brand_Name': 'AU Brand',
  'Detail_FR.FR_Drug_Name': 'FR Drug',
  'Detail_KR.KR_Ingredient_Name': 'KR Name',
  'Detail_TW.TW_Drug_Name_EN': 'TW Drug',
  'Detail_US.US_labeler_name': 'US Labeler',
};

export function Omnibar() {
  const { setDrugId, setDrugInfo } = useDrug();
  const { t } = useLocale();
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchResult[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [selectedIdx, setSelectedIdx] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  // Track the in-flight search so a new keystroke aborts the previous fetch
  // and a stale 500ms-old response doesn't overwrite the current results.
  const searchAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    // Cancel any in-flight search from the previous keystroke.
    searchAbortRef.current?.abort();
    if (!query || query.length < 2) {
      setResults([]);
      setIsOpen(false);
      return;
    }
    debounceRef.current = setTimeout(async () => {
      const controller = new AbortController();
      searchAbortRef.current = controller;
      setLoading(true);
      try {
        const data = await searchDrugs(query, { signal: controller.signal });
        // Only commit if the user didn't move on while we were waiting.
        if (controller.signal.aborted) return;
        setResults(data);
        setIsOpen(data.length > 0);
        setSelectedIdx(-1);
      } catch (err) {
        if ((err as Error)?.name === 'AbortError') return;
        setResults([]);
      } finally {
        if (searchAbortRef.current === controller) {
          searchAbortRef.current = null;
        }
        setLoading(false);
      }
    }, 250);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
      // Component unmount or query change: abort any pending request so the
      // setLoading(false) above doesn't fire after we're gone.
      searchAbortRef.current?.abort();
    };
  }, [query]);

  const selectDrug = async (drug: SearchResult) => {
    setQuery(`${drug.generic_name_en} (${drug.drug_id})`);
    setIsOpen(false);
    setDrugId(drug.drug_id);

    // Fetch full metadata
    try {
      const meta = await fetchDrugMeta(drug.drug_id);
      setDrugInfo(meta);
    } catch (err) {
      console.error('Failed to load drug meta:', err);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (!isOpen || results.length === 0) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIdx(i => Math.min(i + 1, results.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIdx(i => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && selectedIdx >= 0) {
      e.preventDefault();
      selectDrug(results[selectedIdx]);
    } else if (e.key === 'Escape') {
      setIsOpen(false);
    }
  };

  const clearSearch = () => {
    setQuery('');
    setResults([]);
    setIsOpen(false);
    setDrugId(null);
    setDrugInfo(null);
    inputRef.current?.focus();
  };

  /** Check if result came from a Detail table chain-search */
  const isChainMatch = (drug: SearchResult): boolean => {
    return !!drug.match_source && drug.match_source.startsWith('Detail_');
  };

  return (
    <div className="relative w-full max-w-2xl mx-auto my-6 z-50">
      <div className="relative bg-[#FDFCF7]/60 backdrop-blur-xl border border-[#b1b3a9]/30 shadow-sm rounded-2xl overflow-hidden transition-all focus-within:shadow-md focus-within:bg-[#FDFCF7]/90">
        <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none z-10">
          <Search className="text-[#8c8f85]" size={20} />
        </div>
        <input
          ref={inputRef}
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          onFocus={() => results.length > 0 && setIsOpen(true)}
          className="w-full bg-transparent text-[#31332c] placeholder-[#8c8f85] py-4 pl-12 pr-12 text-lg focus:outline-none"
          placeholder={t('omnibar.placeholder')}
        />
        {query && (
          <button
            onClick={clearSearch}
            className="absolute inset-y-0 right-0 pr-4 flex items-center text-[#8c8f85] hover:text-[#31332c] transition-colors duration-200"
          >
            <X size={18} />
          </button>
        )}
      </div>

      {/* Loading indicator */}
      {loading && (
        <div className="absolute top-full left-0 right-0 mt-2 bg-[#FDFCF7]/80 backdrop-blur-md rounded-xl shadow-sm border border-[#b1b3a9]/10 p-3 text-[#5e6058] text-sm animate-fade-in-fast">
          {t('omnibar.searching')}
        </div>
      )}

      {/* Dropdown results */}
      {isOpen && !loading && results.length > 0 && (
        <div className="absolute top-full left-0 right-0 mt-2 bg-[#FDFCF7] shadow-xl border border-[#b1b3a9]/30 max-h-80 overflow-y-auto z-50 animate-slide-down custom-scrollbar"
             style={{ borderRadius: '16px' }}>
          {results.map((drug, idx) => (
            <button
              key={`${drug.drug_id}-${drug.match_source || idx}`}
              onClick={() => selectDrug(drug)}
              className={`w-full text-left px-4 py-3 flex items-center gap-3 transition-all duration-200 border-b border-[#b1b3a9]/10 last:border-0 ${
                idx === selectedIdx
                  ? 'bg-[#e2e3d9] text-[#31332c]'
                  : 'hover:bg-[#efeee6] text-[#5e6058]'
              }`}
              style={{ transitionTimingFunction: 'var(--ease-spring)' }}
            >
              <span className="text-xs font-mono text-[#565e71] bg-[#e8e9e0] px-2 py-0.5 rounded-lg shrink-0">
                {drug.drug_id}
              </span>
              <div className="flex-1 min-w-0">
                <div className="text-sm font-medium truncate">
                  {drug.generic_name_en}
                  {drug.generic_name_cn && (
                    <span className="text-slate-400 ml-2">{drug.generic_name_cn}</span>
                  )}
                </div>
                <div className="flex items-center gap-2 mt-0.5">
                  {drug.brand_name_global && (
                    <span className="text-xs text-amber-600 font-medium truncate">
                      ® {drug.brand_name_global}
                    </span>
                  )}
                  {/* Chain-search match badge */}
                  {isChainMatch(drug) && (
                    <span className="text-[10px] text-emerald-600 bg-emerald-50 px-1.5 py-0.5 rounded-md font-medium shrink-0 flex items-center gap-1">
                      {SOURCE_LABELS[drug.match_source!] || drug.match_source}
                      {drug.match_detail && (
                        <span className="text-emerald-500 max-w-[120px] truncate">
                          → {drug.match_detail}
                        </span>
                      )}
                    </span>
                  )}
                </div>
              </div>
              <span className="text-xs text-slate-400 font-mono shrink-0">{drug.atc_code}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
