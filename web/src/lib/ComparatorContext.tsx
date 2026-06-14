/**
 * ComparatorContext — State management for the Cross-Country Comparator module.
 * Manages selected drug, countries, FX mode, optimizations, and filter states.
 */
import { useState, useEffect, useCallback, type ReactNode } from 'react';

import { apiUrl } from '@/lib/apiBase';
import { PRICE_KINDS_ALL } from '@/lib/priceSemantics';
import type { FxRatesData, PppData } from '@/lib/priceConversion';
import {
  ComparatorCtx,
  INITIAL_COMPARATOR_STATE,
  type ComparatorState,
  type FilterOptions,
} from '@/lib/comparatorContextValue';

export type { ComparatorState } from '@/lib/comparatorContextValue';

export function ComparatorProvider({ children }: { children: ReactNode }) {
  const [state, _setState] = useState<ComparatorState>(INITIAL_COMPARATOR_STATE);
  const [filters, setFilters] = useState<FilterOptions | null>(null);
  const [fxRates, setFxRates] = useState<FxRatesData | null>(null);
  const [pppFactors, setPppFactors] = useState<PppData | null>(null);
  const [loading, setLoading] = useState(false);

  const setState = useCallback((patch: Partial<ComparatorState>) => {
    _setState(prev => ({ ...prev, ...patch }));
  }, []);

  const selectDrug = useCallback((drugId: string, label: string) => {
    _setState(prev => ({ ...prev, drugId, drugLabel: label }));
  }, []);

  const clearDrug = useCallback(() => {
    _setState(prev => ({
      ...prev,
      drugId: null,
      drugLabel: '',
      countries: [],
      brands: [],
      provinces: [],
      priceKindFilters: [...PRICE_KINDS_ALL],
    }));
  }, []);

  const toggleCountry = useCallback((c: string) => {
    _setState(prev => ({
      ...prev,
      countries: prev.countries.includes(c)
        ? prev.countries.filter(x => x !== c)
        : [...prev.countries, c],
    }));
  }, []);
  const selectedCountries = state.countries;

  // Load FX + PPP on mount
  useEffect(() => {
    Promise.all([
      fetch(apiUrl('/api/fx_rates')).then(r => r.json()),
      fetch(apiUrl('/api/ppp_factors')).then(r => r.json()),
    ]).then(([fx, pp]) => { setFxRates(fx); setPppFactors(pp); })
      .catch(e => console.error('Failed to load FX/PPP:', e));
  }, []);

  // Load filter options when drug changes
  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) setLoading(true);
    });
    const params = new URLSearchParams();
    if (state.drugId) params.set('drug', state.drugId);
    selectedCountries.forEach(c => params.append('country', c));
    fetch(apiUrl(`/api/filters?${params}`))
      .then(r => r.json())
      .then(data => {
        if (!cancelled) {
          setFilters({
            countries: data.countries || [],
            brands: data.brands || [],
            provinces: data.provinces || [],
            drugTypes: data.drug_types || [],
            dosageForms: data.dosage_forms || [],
            routeGroups: data.route_groups || [],
            countryLabels: data.country_labels || {},
          });
        }
      })
      .catch(e => { if (!cancelled) console.error('Filters load failed:', e); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [state.drugId, selectedCountries]);

  return (
    <ComparatorCtx.Provider value={{ state, filters, fxRates, pppFactors, loading, setState, selectDrug, clearDrug, toggleCountry }}>
      {children}
    </ComparatorCtx.Provider>
  );
}
