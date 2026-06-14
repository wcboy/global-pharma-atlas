/**
 * Allowlist for user-facing markdown link targets (T4.4).
 *
 * Blocks javascript:, data:, vbscript: and other dangerous schemes while
 * permitting normal web/mail links and in-app hash/relative navigation.
 */

const BLOCKED_SCHEME_RE = /^(javascript|data|vbscript|file):/i;

/** True when `href` is safe to render on an `<a>` element. */
export function isSafeHref(href: string | undefined | null): boolean {
  if (href == null) return false;
  const trimmed = href.trim();
  if (!trimmed) return false;
  if (BLOCKED_SCHEME_RE.test(trimmed)) return false;
  // Allow fragment-only and same-origin relative paths.
  if (trimmed.startsWith("#") || trimmed.startsWith("/")) return true;
  try {
    const parsed = new URL(trimmed, "https://example.invalid");
    const scheme = parsed.protocol.replace(":", "").toLowerCase();
    return scheme === "http" || scheme === "https" || scheme === "mailto";
  } catch {
    return false;
  }
}

/** Returns a safe href or `undefined` (render as plain text, no link). */
export function sanitizeHref(href: string | undefined | null): string | undefined {
  return isSafeHref(href) ? href!.trim() : undefined;
}
