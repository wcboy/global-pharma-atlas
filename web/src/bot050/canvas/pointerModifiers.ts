/** True when pointer event should toggle `selectedEntityIdsForGroup` (Shift / Meta / Ctrl). */
export function pointerIndicatesEntityGroupToggle(
  original: MouseEvent | TouchEvent,
): boolean {
  return (
    original instanceof MouseEvent &&
    (original.shiftKey || original.metaKey || original.ctrlKey)
  );
}
