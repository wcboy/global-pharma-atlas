import { Globe } from 'lucide-react';
import { useDrug } from '@/lib/drugContextValue';
import { useLocale } from '@/lib/localeContext';
import { getCountryName } from '@/components/ui/countryBadgeMeta';
import { CountryWidgetUK } from './CountryWidgetUK';
import { CountryWidgetCN } from './CountryWidgetCN';
import {
  CountryWidgetDE, CountryWidgetIT, CountryWidgetFR, CountryWidgetAU,
  CountryWidgetJP, CountryWidgetKR, CountryWidgetTW, CountryWidgetUS,
  CountryWidgetCA_BC,
} from './CountryWidgets';
import { AbsoluteTimelineWidget } from './AbsoluteTimelineWidget';
import { ChinaProvinceMapWidget } from './ChinaProvinceMapWidget';

const COUNTRY_WIDGETS: Record<string, React.FC> = {
  UK: CountryWidgetUK, CN: CountryWidgetCN, CA_BC: CountryWidgetCA_BC,
  DE: CountryWidgetDE, IT: CountryWidgetIT, FR: CountryWidgetFR,
  AU: CountryWidgetAU, JP: CountryWidgetJP, KR: CountryWidgetKR,
  TW: CountryWidgetTW, US: CountryWidgetUS,
};

const ALL_COUNTRIES = Object.keys(COUNTRY_WIDGETS);

export function CountryWidgetRouter() {
  const { drugId, selectedCountry, setSelectedCountry, drugInfo } = useDrug();
  const { t } = useLocale();

  const availableCountries = drugInfo
    ? Object.keys(drugInfo.country_counts || {}).filter(c => ALL_COUNTRIES.includes(c))
    : [];

  if (!drugId) {
    return (
      <div className="glass-card p-6">
        <h4 className="font-headline text-2xl font-medium flex items-center gap-2 mb-2">
          <Globe size={16} style={{ color: 'var(--apple-text-3)' }} />
          {t('meta.countries')}
        </h4>
        <p className="type-caption">{t('country.selectCountry')}</p>
      </div>
    );
  }

  const Widget = selectedCountry ? COUNTRY_WIDGETS[selectedCountry] : null;

  return (
    <div className="glass-card p-6 flex flex-col gap-4 animate-fade-in">
      <h4 className="font-headline text-2xl font-medium flex items-center gap-2">
        <Globe size={16} style={{ color: '#8c8f85' }} />
        {t('meta.countries')}
      </h4>

      {/* Country selector pills */}
      <div className="flex flex-wrap gap-2">
        {availableCountries.sort().map(c => {
          const isActive = selectedCountry === c;
          return (
            <button
              key={c}
              onClick={() => setSelectedCountry(isActive ? null : c)}
              className="flex items-center gap-2 px-3.5 py-2 rounded-xl transition-micro"
              style={{
                background: isActive ? '#d97757' : 'rgba(255,255,255,0.7)',
                color: isActive ? '#ffffff' : 'var(--apple-text-2)',
                border: isActive ? '1px solid #d97757' : '1px solid var(--apple-border-subtle)',
                boxShadow: isActive ? '0 4px 12px rgba(217, 119, 87, 0.25)' : 'none',
                fontWeight: isActive ? 600 : 400,
                fontSize: '13px',
                transitionTimingFunction: 'var(--ease-spring)',
              }}
            >
              <span>{getCountryName(c)}</span>
            </button>
          );
        })}
      </div>

      {/* Country-specific widget: CN gets Province Map, others get Absolute Timeline */}
      {Widget && selectedCountry && (
        <div className="flex flex-col gap-6 animate-fade-in">
          {selectedCountry === 'CN' ? (
            <ChinaProvinceMapWidget />
          ) : (
            <AbsoluteTimelineWidget country={selectedCountry} />
          )}
          <Widget />
        </div>
      )}
    </div>
  );
}
