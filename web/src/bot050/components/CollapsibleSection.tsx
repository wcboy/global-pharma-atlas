import { ChevronDown, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";

const STORAGE_PREFIX = "bot050:collapsed:";

function loadCollapsed(key: string, defaultCollapsed: boolean): boolean {
  if (typeof window === "undefined") return defaultCollapsed;
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFIX + key);
    if (raw === null) return defaultCollapsed;
    return raw === "1";
  } catch {
    return defaultCollapsed;
  }
}

function saveCollapsed(key: string, collapsed: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_PREFIX + key, collapsed ? "1" : "0");
  } catch {
    // quota / disabled — silently ignore
  }
}

interface Props {
  /** Storage key (must be unique per section). State persists in localStorage. */
  storageKey: string;
  title: string;
  defaultCollapsed?: boolean;
  /** Optional small text shown next to the title (e.g. item counts). */
  badge?: ReactNode;
  children: ReactNode;
}

/**
 * Section header with a chevron toggle. State persists per-key so the
 * user's choice survives reloads. Used by the right sidebar to keep
 * 文件 / 历史变动 closed by default and save vertical space.
 */
export function CollapsibleSection({
  storageKey,
  title,
  defaultCollapsed = false,
  badge,
  children,
}: Props) {
  const [collapsed, setCollapsed] = useState(() =>
    loadCollapsed(storageKey, defaultCollapsed),
  );

  useEffect(() => {
    saveCollapsed(storageKey, collapsed);
  }, [storageKey, collapsed]);

  const toggle = useCallback(() => setCollapsed((c) => !c), []);

  const Chevron = collapsed ? ChevronRight : ChevronDown;

  return (
    <section data-testid={`collapsible-${storageKey}`}>
      <button
        type="button"
        aria-expanded={!collapsed}
        onClick={toggle}
        className="mb-2 flex w-full items-center gap-1 text-xs font-semibold uppercase opacity-60 transition hover:opacity-100"
      >
        <Chevron className="h-3 w-3" aria-hidden />
        <span>{title}</span>
        {badge ? <span className="ml-auto opacity-80">{badge}</span> : null}
      </button>
      {collapsed ? null : <div>{children}</div>}
    </section>
  );
}
