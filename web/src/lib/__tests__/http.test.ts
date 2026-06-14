import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, TimeoutError, apiFetch } from '@/lib/http';

const originalFetch = globalThis.fetch;

describe('apiFetch', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn() as unknown as typeof fetch;
  });
  afterEach(() => {
    globalThis.fetch = originalFetch;
    vi.useRealTimers();
  });

  it('returns parsed JSON for 200 responses', async () => {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ hello: 'world' }),
    });
    const out = await apiFetch<{ hello: string }>('/api/anything');
    expect(out).toEqual({ hello: 'world' });
  });

  it('throws ApiError with structured reason on 503', async () => {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
      ok: false,
      status: 503,
      statusText: 'Service Unavailable',
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({
        status: 'error',
        reason: 'warehouse_missing',
        message: 'service unavailable',
      }),
    });
    // Disable retries so the test doesn't time out trying again
    await expect(apiFetch('/api/health', { retries: 0 })).rejects.toMatchObject({
      name: 'ApiError',
      status: 503,
      reason: 'warehouse_missing',
    });
  });

  it('retries idempotent GETs once on transient 503 then succeeds', async () => {
    const fetchMock = globalThis.fetch as ReturnType<typeof vi.fn>;
    fetchMock
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        statusText: 'Service Unavailable',
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ status: 'error', reason: 'transient' }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        headers: new Headers({ 'content-type': 'application/json' }),
        json: async () => ({ ok: true }),
      });
    // Use small backoff so the test completes quickly
    const out = await apiFetch<{ ok: boolean }>('/api/foo', { backoffMs: 1 });
    expect(out).toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('does NOT retry POST on 503', async () => {
    const fetchMock = globalThis.fetch as ReturnType<typeof vi.fn>;
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 503,
      statusText: 'Service Unavailable',
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ status: 'error', reason: 'transient' }),
    });
    await expect(
      apiFetch('/api/foo', { init: { method: 'POST' } }),
    ).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('aborts and throws TimeoutError when the request exceeds timeoutMs', async () => {
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          // Reject when the controller signals abort; emulates a real fetch.
          init.signal?.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        }),
    );
    await expect(
      apiFetch('/api/slow', { timeoutMs: 5, retries: 0 }),
    ).rejects.toBeInstanceOf(TimeoutError);
  });

  it('propagates caller-side aborts without retry', async () => {
    const controller = new AbortController();
    (globalThis.fetch as ReturnType<typeof vi.fn>).mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () => {
            const err = new Error('aborted');
            err.name = 'AbortError';
            reject(err);
          });
        }),
    );
    const p = apiFetch('/api/search?q=foo', { signal: controller.signal });
    controller.abort();
    await expect(p).rejects.toMatchObject({ name: 'AbortError' });
  });
});
