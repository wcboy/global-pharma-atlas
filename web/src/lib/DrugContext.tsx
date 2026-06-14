import { useState, type ReactNode } from 'react';

import { DrugContext, type DrugInfo } from '@/lib/drugContextValue';

export type { DrugInfo } from '@/lib/drugContextValue';

export function DrugProvider({ children }: { children: ReactNode }) {
  const [drugId, setDrugId] = useState<string | null>(null);
  const [drugInfo, setDrugInfo] = useState<DrugInfo | null>(null);
  const [selectedCountry, setSelectedCountry] = useState<string | null>(null);
  const [yearRange, setYearRange] = useState<[number, number]>([2021, 2024]);

  return (
    <DrugContext.Provider value={{
      drugId, drugInfo, setDrugId, setDrugInfo,
      selectedCountry, setSelectedCountry,
      yearRange, setYearRange,
    }}>
      {children}
    </DrugContext.Provider>
  );
}
