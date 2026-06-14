/**
 * Defensive ISO parsing for timestamps received from the backend.
 *
 * The backend uses Pydantic's `UtcDatetime` shim (see
 * backend/src/bot050/api/schemas/_types.py) to emit `Z`-suffixed ISO
 * strings, but historical persisted state and tests can still hand us
 * naive strings like `"2026-04-27T15:53:46.321"`. Plain
 * `new Date(naiveIso)` would parse those as **local** time, silently
 * shifting every relative-time display by the user's UTC offset.
 *
 * This helper detects a missing TZ marker and appends `Z` so naive
 * strings are always interpreted as UTC.
 */
const TZ_SUFFIX = /(?:Z|[+-]\d{2}:?\d{2})$/;

export function parseBackendIso(iso: string): Date {
  return new Date(TZ_SUFFIX.test(iso) ? iso : `${iso}Z`);
}
