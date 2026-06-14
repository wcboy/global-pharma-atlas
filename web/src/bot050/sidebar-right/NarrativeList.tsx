import { useEffect } from "react";
import { useStore } from "zustand";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";

export function NarrativeList() {
  const store = usePolicyGraphStore();
  const selection = useStore(store, (state) => state.selection);
  const selectedNarratives = useStore(store, (state) => state.selectedNarratives);
  const canHaveNarratives = selection.type === "entity" || selection.type === "relation";

  useEffect(() => {
    void store.getState().loadNarrativesForSelection();
  }, [selection.id, selection.type, store]);

  if (!canHaveNarratives || selectedNarratives.length === 0) {
    return <p className="text-xs opacity-50">No narratives for this selection.</p>;
  }

  return (
    <ul className="flex flex-col gap-2">
      {selectedNarratives.map((narrative) => (
        <li
          key={narrative.id}
          className="rounded-lg border border-black/10 p-3 text-xs leading-relaxed dark:border-white/10"
        >
          {narrative.text}
          {narrative.source_ref ? (
            <div className="mt-2 text-[10px] opacity-50">Source: {narrative.source_ref}</div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
