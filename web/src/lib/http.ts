/**
 * Shared HTTP helpers for the BOT003 dashboard frontend.
 *
 * Adds three things that vanilla `fetch()` doesn't:
 *
 *   1. **Timeout**. Without an `AbortController`-driven timeout, a hung
 *      Flask backend leaves the UI in a permanent "loading" spinner.
 *      Default 30s; long writes (export, pipeline trigger) opt for longer.
 *
 *   2. **Bounded retries on transient failures**. For idempotent GETs we
 *      retry once on network errors and 5xx + warehouse-503; mutating
 *      requests (POST / PUT / DELETE / PATCH) never retry by default.
 *
 *   3. **Structured `ApiError`**. The Flask layer (post-T2.2 / T2.3)
 *      returns `{status, message, reason?}` JSON for 4xx/5xx. We expose
 *      that as a typed exception so UI code can switch on
 *      `err.reason === 'warehouse_missing'` instead of grepping strings.
 *
 * Scope: only used by the BOT003 dashboard layer (`lib/api.ts`,
 * `components/explorer/*`, `components/Omnibar.tsx`, etc.). BOT050 and
 * BOT100 clients keep their own HTTP wrappers because those services are
 * still on a WIP branch and we don't want to thrash their contracts.
 */

import { apiUrl } from '@/lib/apiBase';
import { requestIdHeaders } from '@/lib/requestId';

export interface ApiErrorBody {
  status?: string;
  reason?: string;
  message?: string;
  error?: unknown;
}

export class ApiError extends Error {
  public readonly status: number;
  public readonly reason?: string;
  public readonly url: string;
  public readonly body?: ApiErrorBody;

  constructor(opts: {
    status: number;
    reason?: string;
    message: string;
    url: string;
    body?: ApiErrorBody;
  }) {
    super(opts.message);
    this.name = 'ApiError';
    this.status = opts.status;
    this.reason = opts.reason;
    this.url = opts.url;
    this.body = opts.body;
  }

  /** Convenience: warehouse-unreachable 503 from the Flask layer (T2.3). */
  get isServiceUnavailable(): boolean {
    return this.status === 503;
  }
}

export class TimeoutError extends Error {
  public readonly url: string;
  public readonly timeoutMs: number;

  constructor(url: string, timeoutMs: number) {
    super(`Request to ${url} timed out after ${timeoutMs}ms`);
    this.name = 'TimeoutError';
    this.url = url;
    this.timeoutMs = timeoutMs;
  }
}

export interface ApiFetchOptions {
  /**
   * Per-call timeout in milliseconds. Defaults to 30_000 (30 s).
   *
   * Long-running write endpoints (XLSX export, pipeline trigger) should
   * pass a higher value rather than disabling the timeout — a hung backend
   * still needs to surface eventually, otherwise the loading state is
   * permanent.
   */
  timeoutMs?: number;

  /**
   * Number of retry attempts on transient failures (network errors, 502,
   * 503, 504). Default 1 for GET/HEAD, 0 for everything else (mutating
   * requests aren't safe to retry blindly).
   */
  retries?: number;

  /** Exponential backoff base in ms. Default 400 → 400, 800, 1600 … */
  backoffMs?: number;

  /**
   * Optional caller-supplied AbortSignal. When you also pass `timeoutMs`,
   * we wire BOTH: the request aborts on whichever fires first. Useful
   * for debounced Omnibar searches that want to abort an in-flight
   * fetch when the user keeps typing.
   */
  signal?: AbortSignal;

  /** Standard fetch init options (body, headers, method, ...). */
  init?: RequestInit;
}

const DEFAULT_TIMEOUT_MS = 30_000;
const DEFAULT_BACKOFF_MS = 400;
const RETRYABLE_STATUSES = new Set([502, 503, 504]);

function isIdempotent(method: string): boolean {
  return method === 'GET' || method === 'HEAD';
}

function withTimeoutSignal(
  timeoutMs: number,
  caller?: AbortSignal,
): { signal: AbortSignal; cleanup: () => void; timedOut: () => boolean } {
  const controller = new AbortController();
  let timedOutFlag = false;
  const timer = setTimeout(() => {
    timedOutFlag = true;
    controller.abort();
  }, timeoutMs);

  // Forward caller-side aborts (e.g. user navigates away, Omnibar restarts).
  const onCallerAbort = () => controller.abort();
  if (caller) {
    if (caller.aborted) controller.abort();
    else caller.addEventListener('abort', onCallerAbort, { once: true });
  }

  return {
    signal: controller.signal,
    cleanup: () => {
      clearTimeout(timer);
      caller?.removeEventListener?.('abort', onCallerAbort);
    },
    timedOut: () => timedOutFlag,
  };
}

async function parseErrorBody(res: Response): Promise<ApiErrorBody | undefined> {
  // Best-effort JSON decode; if the server returned HTML / plain text we
  // just return undefined and let the caller render `res.statusText`.
  const ct = res.headers.get('content-type') || '';
  if (!ct.includes('application/json')) return undefined;
  try {
    return (await res.json()) as ApiErrorBody;
  } catch {
    return undefined;
  }
}

/**
 * Core fetch wrapper. Resolves to the parsed JSON body (typed via `T`).
 * Throws `ApiError` for non-2xx and `TimeoutError` when the request budget
 * is exceeded.
 *
 * Pass a relative path (`/api/...`) — it goes through `apiUrl()` and picks
 * up `VITE_API_BASE` for non-Vite deployments. Pass an absolute URL only
 * for cross-origin calls you've already vetted.
 */
export async function apiFetch<T = unknown>(
  path: string,
  opts: ApiFetchOptions = {},
): Promise<T> {
  const {
    timeoutMs = DEFAULT_TIMEOUT_MS,
    backoffMs = DEFAULT_BACKOFF_MS,
    signal: callerSignal,
    init = {},
  } = opts;

  const method = (init.method || 'GET').toUpperCase();
  const retries = opts.retries ?? (isIdempotent(method) ? 1 : 0);
  const url = /^https?:\/\//i.test(path) ? path : apiUrl(path);

  let lastError: unknown;
  for (let attempt = 0; attempt <= retries; attempt += 1) {
    const { signal, cleanup, timedOut } = withTimeoutSignal(timeoutMs, callerSignal);
    try {
      const headers = new Headers(init.headers ?? {});
      for (const [key, value] of Object.entries(requestIdHeaders())) {
        if (!headers.has(key)) headers.set(key, value);
      }
      const res = await fetch(url, { ...init, method, signal, headers });
      if (!res.ok) {
        const body = await parseErrorBody(res);
        const apiErr = new ApiError({
          status: res.status,
          reason: body?.reason,
          message: body?.message || res.statusText || `HTTP ${res.status}`,
          url,
          body,
        });
        if (
          attempt < retries &&
          (RETRYABLE_STATUSES.has(res.status) || res.status === 0)
        ) {
          lastError = apiErr;
          await new Promise((r) => setTimeout(r, backoffMs * 2 ** attempt));
          continue;
        }
        throw apiErr;
      }
      // Parse JSON. 204/empty bodies parse as null.
      if (res.status === 204) return null as T;
      return (await res.json()) as T;
    } catch (err) {
      if ((err as Error)?.name === 'AbortError') {
        if (timedOut()) {
          const timeoutErr = new TimeoutError(url, timeoutMs);
          if (attempt < retries) {
            lastError = timeoutErr;
            await new Promise((r) => setTimeout(r, backoffMs * 2 ** attempt));
            continue;
          }
          throw timeoutErr;
        }
        // Caller-driven abort — don't retry, propagate as-is.
        throw err;
      }
      if (err instanceof ApiError || err instanceof TimeoutError) {
        // Already wrapped; rethrow or retry per the loop logic above.
        throw err;
      }
      // Network-level failure (TypeError: Failed to fetch).
      if (attempt < retries) {
        lastError = err;
        await new Promise((r) => setTimeout(r, backoffMs * 2 ** attempt));
        continue;
      }
      throw err;
    } finally {
      cleanup();
    }
  }
  // Logically unreachable — the loop either returns or throws — but TypeScript
  // can't prove that, so we surface the last seen error.
  throw lastError instanceof Error
    ? lastError
    : new Error('apiFetch: retry budget exhausted with no specific error');
}
