import { createContext, useContext } from 'react';

import { PRICE_KINDS_ALL, type PriceKind } from '@/lib/priceSemantics';
import type { FxMode, FxRatesData, PppData } from '@/lib/priceConversion';

export type { FxMode } from '@/lib/priceConversion';

export interface ComparatorState {
  // Drug selection
  drugId: string | null;
  drugLabel: string;
  // Multi-select filters
  countries: string[];
  brands: string[];
  drugTypes: string[];
  provinces: string[];
  // FX conversion
  fxMode: FxMode;
  targetCurrency: string;
  // Optimization toggles
  itExf: boolean;
  ukPaf: boolean;
  analyzeCombo: boolean;
  splitByDrugType: boolean;
  showCnAvg: boolean;
  /** 价格类型多选：至少保留一项；用于筛选可选国家列表 */
  priceKindFilters: PriceKind[];
  // Spec filters
  specUnit: string;
  dosageForm: string;
  routeGroup: string;
}

export interface FilterOptions {
  countries: { Country: string; cnt: number }[];
  brands: string[];
  provinces: string[];
  drugTypes: { name: string; count: number }[];
  dosageForms: string[];
  routeGroups: string[];
  countryLabels: Record<string, string>;
}

export interface ComparatorContextValue {
  state: ComparatorState;
  filters: FilterOptions | null;
  fxRates: FxRatesData | null;
  pppFactors: PppData | null;
  loading: boolean;
  setState: (patch: Partial<ComparatorState>) => void;
  selectDrug: (drugId: string, label: string) => void;
  clearDrug: () => void;
  toggleCountry: (c: string) => void;
}

export const INITIAL_COMPARATOR_STATE: ComparatorState = {
  drugId: null, drugLabel: '',
  countries: [], brands: [], drugTypes: [], provinces: [],
  fxMode: 'raw', targetCurrency: 'USD',
  itExf: false, ukPaf: false, analyzeCombo: false, splitByDrugType: false, showCnAvg: false,
  priceKindFilters: [...PRICE_KINDS_ALL],
  specUnit: '', dosageForm: '', routeGroup: '',
};

export const ComparatorCtx = createContext<ComparatorContextValue | null>(null);

export function useComparator(): ComparatorContextValue {
  const ctx = useContext(ComparatorCtx);
  if (!ctx) throw new Error('useComparator must be inside ComparatorProvider');
  return ctx;
}
