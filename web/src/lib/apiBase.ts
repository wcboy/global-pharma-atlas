/**
 * Build the dashboard API URL for fetch().
 *
 * Default (no VITE_API_BASE): same-origin paths like `/api/health`. In dev, Vite
 * proxies `/api` to the Flask app so the browser does not depend on a hard-coded
 * :5001 origin (avoids CORS and mismatched localhost vs 127.0.0.1).
 *
 * Set `VITE_API_BASE=http://127.0.0.1:5001` in `web/.env.development.local` to
 * call Flask directly (e.g. if you run the UI without Vite).
 */
export function apiUrl(path: string): string {
  const raw = import.meta.env.VITE_API_BASE as string | undefined;
  const trimmed =
    raw != null && String(raw).trim() !== '' ? String(raw).trim().replace(/\/$/, '') : '';
  const rel = path.startsWith('/') ? path : `/${path}`;
  return trimmed ? `${trimmed}${rel}` : rel;
}
