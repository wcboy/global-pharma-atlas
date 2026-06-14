/**
 * Price Database shell — horizontal sub-views (formerly separate sidebar entries).
 * Single i18n prefix: `pricedb.tab.*` (see i18n.tsx).
 *
 * Backend routes are implemented under `src/bot003` / Flask; this file is the
 * front-end index of which HTTP surfaces each tab touches.
 */
export type PriceDbTabId = 'browse' | 'explorer' | 'classcompare' | 'comparator';

export const PRICE_DB_TAB_ORDER: readonly PriceDbTabId[] = [
  'browse',
  'explorer',
  'classcompare',
  'comparator',
] as const;

/** i18n key per tab (values in `i18n.tsx` under `pricedb.tab.*`). */
export const PRICE_DB_TAB_LABEL_KEY: Record<PriceDbTabId, string> = {
  browse: 'pricedb.tab.browse',
  explorer: 'pricedb.tab.explorer',
  classcompare: 'pricedb.tab.classcompare',
  comparator: 'pricedb.tab.comparator',
};

/**
 * Primary `/api/*` routes used by each sub-page (for refactors & agent context).
 * Secondary routes (e.g. search reused inside comparator) are listed on the consumer tab.
 */
export const PRICE_DB_TAB_API_ROUTES: Record<PriceDbTabId, readonly string[]> = {
  browse: [
    '/api/last_updated',
    '/api/search',
    '/api/drug/{drug_id}',
    '/api/metrics/absolute_timeline',
    '/api/metrics/premium_ratio',
    '/api/country/{CC}/summary',
    '/api/country/CN/detail',
    '/api/country/CN/summary',
    '/api/country/CN/provinces',
    '/api/country/UK/tariff_summary',
  ],
  explorer: ['/api/explorer/schema', '/api/explorer/browse', '/api/explorer/aggregate'],
  classcompare: ['/api/atc_class', '/api/class_comparison'],
  comparator: [
    '/api/search',
    '/api/filters',
    '/api/fx_rates',
    '/api/ppp_factors',
    '/api/pricing',
    '/api/chart',
    '/api/cn_average',
  ],
};
