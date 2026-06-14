import { useEffect } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Narrative, Selection } from "../../store";
import { NarrativeList } from "../NarrativeList";

function narrative(id: string, text: string): Narrative {
  return {
    id,
    parent_type: "entity",
    parent_id: "ent_a",
    scene_id: "sc_1",
    text,
    source_ref: null,
    content_hash: null,
    schema_version: 1,
    attributes: {},
    extra: {},
    extracted_at: "2026-04-26T00:00:00Z",
  };
}

function SeedNarratives({
  selection,
  loadNarrativesForSelection = vi.fn(async () => undefined),
  selectedNarratives = [],
}: {
  selection: Selection;
  loadNarrativesForSelection?: () => Promise<void>;
  selectedNarratives?: Narrative[];
}) {
  const store = usePolicyGraphStore();

  useEffect(() => {
    store.setState({
      selection,
      selectedNarratives,
      loadNarrativesForSelection,
    });
  }, [loadNarrativesForSelection, selectedNarratives, selection, store]);

  return null;
}

function renderNarrativeList(props: Parameters<typeof SeedNarratives>[0]) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <SeedNarratives {...props} />
        <NarrativeList />
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("NarrativeList", () => {
  it("loads narratives for entity selection", async () => {
    const loadNarrativesForSelection = vi.fn(async () => undefined);
    renderNarrativeList({
      selection: { type: "entity", id: "ent_a" },
      loadNarrativesForSelection,
    });

    await waitFor(() => {
      expect(loadNarrativesForSelection).toHaveBeenCalled();
    });
  });

  it("renders selected narratives", async () => {
    renderNarrativeList({
      selection: { type: "entity", id: "ent_a" },
      selectedNarratives: [narrative("nar_1", "Hospitals argue the payment rule is too strict.")],
    });

    expect(await screen.findByText(/payment rule is too strict/i)).toBeInTheDocument();
  });

  it("shows empty copy for group or null selection", async () => {
    renderNarrativeList({ selection: { type: "group", id: "grp_a" } });

    expect(await screen.findByText(/no narratives for this selection/i)).toBeInTheDocument();
  });
});
