/**
 * Shared country-flag emoji table.
 *
 * Used by the Archive list, Pipeline panel, Explorer per-country aggregate
 * cards, and any future UI that wants to badge a country code with a flag.
 * Was previously duplicated in 3 files (ArchiveModule, PipelinePanel,
 * ExplorerModule) — phase B9 of the BOT003 slimming plan consolidated them.
 *
 * Country code → emoji glyph. `FR(2)` is the legacy duplicate code from
 * pre-merge BOT001 data where France had a second source variant; kept here
 * so old WASHED_DATA listings still render with a flag.
 */
export const COUNTRY_FLAGS: Record<string, string> = {
  AU: "🇦🇺",
  CA_BC: "🇨🇦",
  CN: "🇨🇳",
  DE: "🇩🇪",
  FR: "🇫🇷",
  "FR(2)": "🇫🇷",
  IT: "🇮🇹",
  JP: "🇯🇵",
  KR: "🇰🇷",
  TW: "🇹🇼",
  UK: "🇬🇧",
  US: "🇺🇸",
};

/** Returns the country flag emoji, or a generic 🌍 globe when the code is unknown. */
export function getCountryFlag(code: string): string {
  return COUNTRY_FLAGS[code] || "🌍";
}
