import { createContext, useContext } from 'react';

export interface DrugInfo {
  drug_id: string;
  generic_name_en: string;
  generic_name_cn: string;
  brand_name_global: string;
  atc_code: string;
  ddd: number | null;
  ddd_uom: string | null;
  manufacturer: string | null;
  country_counts?: Record<string, number>;
  /** MIN(Year)..MAX(Year) in Fact_Pricing per Country for this drug */
  country_year_ranges?: Record<string, { min_year: number; max_year: number }>;
}

export interface DrugContextType {
  drugId: string | null;
  drugInfo: DrugInfo | null;
  setDrugId: (id: string | null) => void;
  setDrugInfo: (info: DrugInfo | null) => void;
  selectedCountry: string | null;
  setSelectedCountry: (c: string | null) => void;
  yearRange: [number, number];
  setYearRange: (r: [number, number]) => void;
}

export const DrugContext = createContext<DrugContextType | null>(null);

export function useDrug(): DrugContextType {
  const ctx = useContext(DrugContext);
  if (!ctx) throw new Error('useDrug must be used within DrugProvider');
  return ctx;
}
