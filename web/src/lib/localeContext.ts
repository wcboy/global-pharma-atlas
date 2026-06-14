import { createContext, useContext } from 'react';

export type Locale = 'en' | 'zh';

export interface LocaleCtx {
  locale: Locale;
  setLocale: (l: Locale) => void;
  t: (key: string) => string;
}

export const LocaleContext = createContext<LocaleCtx>({
  locale: 'en',
  setLocale: () => {},
  t: (k) => k,
});

export function useLocale(): LocaleCtx {
  return useContext(LocaleContext);
}
