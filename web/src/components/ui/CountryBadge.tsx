/**
 * CountryBadge — replaces all emoji flags with uniform styled badge.
 * Uses CSS classes from index.css (.country-badge, .country-badge-{size}).
 * Renders ISO-2 country code in a visually consistent pill badge.
 */

import { MapPin } from 'lucide-react';

import { BADGE_LABELS, COUNTRY_ACCENTS, COUNTRY_NAMES } from './countryBadgeMeta';

interface CountryBadgeProps {
  code: string;
  size?: 'xs' | 'sm' | 'md' | 'lg';
  showName?: boolean;
  active?: boolean;
  className?: string;
}

export function CountryBadge({
  code,
  size = 'sm',
  showName = false,
  active = false,
  className = '',
}: CountryBadgeProps) {
  const accent = COUNTRY_ACCENTS[code];
  const label = BADGE_LABELS[code] || code;
  const name = COUNTRY_NAMES[code] || code;

  const style = accent && !active
    ? { background: accent.bg, color: accent.text, borderColor: accent.border }
    : undefined;

  return (
    <span
      className={`country-badge country-badge-${size} ${active ? 'country-badge-active' : ''} ${className}`}
      style={style}
      title={name}
    >
      {size === 'lg' && <MapPin size={12} className="mr-1 opacity-60" />}
      <span className="country-badge-code">{label}</span>
      {showName && <span className="ml-1.5 font-normal opacity-80">{name}</span>}
    </span>
  );
}
