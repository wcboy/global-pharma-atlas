import { fireEvent, render, screen } from "@testing-library/react";
import { ReactFlowProvider, Position } from "@xyflow/react";
import { describe, expect, it } from "vitest";
import { useStore } from "zustand";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Relation } from "../../store";
import { PolicyEdge } from "../PolicyEdge";
import { edgeMarkerFor, edgeStyleFor } from "../policyEdgeStyle";

function relation(type = "money_flow", direction: "directed" | "undirected" = "directed"): Relation {
  return {
    id: "rel_a",
    src_id: "ent_a",
    dst_id: "ent_b",
    scene_ids: ["sc_1"],
    label: "pays",
    interaction_type: type,
    direction,
    description_short: null,
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Relation;
}

describe("PolicyEdge helpers", () => {
  it("maps interaction type to stroke style", () => {
    expect(edgeStyleFor(relation("contractual"))).toMatchObject({
      stroke: "#888888",
      strokeDasharray: "5,3",
    });
  });

  it("omits marker for undirected relations", () => {
    expect(edgeMarkerFor(relation("money_flow", "undirected"))).toBeUndefined();
    expect(edgeMarkerFor(relation("money_flow", "directed"))).toBeDefined();
  });
});

function SelectionProbe() {
  const store = usePolicyGraphStore();
  const selection = useStore(store, (state) => state.selection);

  return (
    <output aria-label="Selection state">
      {selection.type ?? "none"}:{selection.id ?? "none"}
    </output>
  );
}

function renderPolicyEdge() {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <ReactFlowProvider>
            <SelectionProbe />
            <svg>
              <PolicyEdge
              id="rel_a"
              source="ent_a"
              target="ent_b"
              sourceX={0}
              sourceY={0}
              targetX={100}
              targetY={0}
              sourcePosition={Position.Right}
              targetPosition={Position.Left}
              selected={false}
              animated={false}
              markerEnd={undefined}
              data={{ relation: relation() }}
            />
            </svg>
          </ReactFlowProvider>
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("PolicyEdge", () => {
  it("selects the relation when its label is clicked", async () => {
    const { container } = renderPolicyEdge();
    const edgeTarget = container.querySelector('[data-testid="policy-edge-rel_a"]');

    expect(edgeTarget).not.toBeNull();
    fireEvent.click(edgeTarget as Element);

    expect(screen.getByLabelText("Selection state")).toHaveTextContent("relation:rel_a");
  });
});
