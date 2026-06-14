/**
 * Correlation id for cross-service requests (T4.5).
 *
 * One id per browser tab session so BOT003 Flask + BOT050 FastAPI logs
 * can be joined. Stored in sessionStorage (survives reload within tab).
 */

const STORAGE_KEY = "bot003.requestId";

export function getRequestId(): string {
  if (typeof sessionStorage === "undefined") {
    return crypto.randomUUID();
  }
  let id = sessionStorage.getItem(STORAGE_KEY);
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem(STORAGE_KEY, id);
  }
  return id;
}

export function requestIdHeaders(): Record<string, string> {
  return { "X-Request-ID": getRequestId() };
}
