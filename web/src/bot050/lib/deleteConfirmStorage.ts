const STORAGE_KEY = "bot050.deleteConfirm.silentUntilMs";

export function isDeleteConfirmSilenced(): boolean {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return false;
    const until = Number(raw);
    return Number.isFinite(until) && Date.now() < until;
  } catch {
    return false;
  }
}

export function armDeleteSilenceMinutes(minutes: number): void {
  const ms = Math.max(1, minutes) * 60_000;
  try {
    localStorage.setItem(STORAGE_KEY, String(Date.now() + ms));
  } catch {
    /* private mode / quota */
  }
}

export function clearDeleteConfirmSilence(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
}
