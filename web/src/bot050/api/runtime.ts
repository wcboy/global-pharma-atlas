/**
 * Shared base URL + bearer token for `chat/api.ts` fetches (outside ApiClient).
 * Configured from {@link PolicyGraphPanel} when the shell mounts.
 */

function envApiUrl(): string | undefined {
  const v = (import.meta as { env?: Record<string, string | undefined> }).env?.VITE_BOT050_API_URL?.trim();
  return v && v.length > 0 ? v : undefined;
}

const isBrowserDevServer =
  Boolean((import.meta as { env?: Record<string, string | boolean | undefined> }).env?.DEV) &&
  (import.meta as { env?: Record<string, string | boolean | undefined> }).env?.MODE !== "test";

export const DEFAULT_BOT050_API_BASE = isBrowserDevServer
  ? "/bot050-api"
  : "http://127.0.0.1:8050";

const defaultBase = envApiUrl() ?? DEFAULT_BOT050_API_BASE;

let baseUrl = defaultBase.replace(/\/+$/, "");
let getBearer: () => string | null = () => null;

export function configureApiRuntime(opts: {
  baseUrl: string;
  getBearer?: () => string | null;
}): void {
  baseUrl = opts.baseUrl.replace(/\/+$/, "");
  getBearer = opts.getBearer ?? (() => null);
}

export function getApiBaseUrl(): string {
  return baseUrl;
}

export function jsonAuthHeaders(): Record<string, string> {
  const h: Record<string, string> = { "content-type": "application/json" };
  const t = getBearer();
  if (t) h.Authorization = `Bearer ${t}`;
  return h;
}

export function authHeaders(): Record<string, string> {
  const t = getBearer();
  return t ? { Authorization: `Bearer ${t}` } : {};
}
