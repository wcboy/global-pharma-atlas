export const COUNTRY_NAMES: Record<string, string> = {
  AU: 'Australia',
  CA_BC: 'Canada BC',
  CN: 'China',
  DE: 'Germany',
  FR: 'France',
  IT: 'Italy',
  JP: 'Japan',
  KR: 'Korea',
  TW: 'Taiwan',
  UK: 'United Kingdom',
  US: 'United States',
};

export const BADGE_LABELS: Record<string, string> = {
  AU: 'AU', CA_BC: 'BC', CN: 'CN', DE: 'DE', FR: 'FR',
  IT: 'IT', JP: 'JP', KR: 'KR', TW: 'TW', UK: 'UK', US: 'US',
};

export const COUNTRY_ACCENTS: Record<string, { bg: string; text: string; border: string }> = {
  AU:    { bg: '#fff8e1', text: '#8d6e1f', border: '#e6d18a' },
  CA_BC: { bg: '#fce4ec', text: '#a3182b', border: '#e89faa' },
  CN:    { bg: '#ffebee', text: '#b71c1c', border: '#ef9a9a' },
  DE:    { bg: '#fff3e0', text: '#8a5400', border: '#e6b96e' },
  FR:    { bg: '#e8eaf6', text: '#283593', border: '#9fa8da' },
  IT:    { bg: '#e8f5e9', text: '#2e7d32', border: '#a5d6a7' },
  JP:    { bg: '#fce4ec', text: '#ad1457', border: '#f48fb1' },
  KR:    { bg: '#e3f2fd', text: '#1565c0', border: '#90caf9' },
  TW:    { bg: '#e0f2f1', text: '#00695c', border: '#80cbc4' },
  UK:    { bg: '#ede7f6', text: '#4527a0', border: '#b39ddb' },
  US:    { bg: '#e8eaf6', text: '#1a237e', border: '#7986cb' },
};

export function getCountryLabel(code: string): string {
  return BADGE_LABELS[code] || code;
}

export function getCountryName(code: string): string {
  return COUNTRY_NAMES[code] || code;
}
