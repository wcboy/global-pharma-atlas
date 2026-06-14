import { useEffect } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useStore } from "zustand";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Entity, Group, Relation } from "../../store";
import { GroupMembershipDeck } from "../GroupMembershipDeck";
import { PolicyGraphCanvas } from "../PolicyGraphCanvas";

function entity(id: string, label: string): Entity {
  return {
    id,
    label,
    node_kind: "actor",
    actor_type: "payer",
    description_short: null,
    aliases: [],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Entity;
}

function relation(id: string, src: string, dst: string): Relation {
  return {
    id,
    src_id: src,
    dst_id: dst,
    scene_ids: ["sc_1"],
    label: "pays",
    interaction_type: "money_flow",
    direction: "directed",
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

function group(id: string, members: string[]): Group {
  return {
    id,
    label: "Payment chain",
    member_node_ids: members,
    scene_ids: ["sc_1"],
    description: null,
    semantic_type: "process",
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Group;
}

function SeedVisibleGroup() {
  const store = usePolicyGraphStore();

  useEffect(() => {
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_a", entity("ent_a", "Payer")],
        ["ent_b", entity("ent_b", "Provider")],
      ]),
      relations: new Map([["rel_a", relation("rel_a", "ent_a", "ent_b")]]),
      groups: new Map([["grp_a", group("grp_a", ["ent_a", "ent_b"])]]),
    });
  }, [store]);

  return null;
}

function SelectionProbe() {
  const store = usePolicyGraphStore();
  const selection = useStore(store, (state) => state.selection);
  const selectedEntityIdsForGroup = useStore(store, (state) => state.selectedEntityIdsForGroup);

  return (
    <>
      <output aria-label="Selection state">
        {selection.type ?? "none"}:{selection.id ?? "none"}
      </output>
      <output aria-label="Group entity selection">
        {Array.from(selectedEntityIdsForGroup).join(",") || "none"}
      </output>
    </>
  );
}

function renderCanvas(seedVisibleGroup = false) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });

  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <div style={{ width: 800, height: 600 }}>
            {seedVisibleGroup ? <SeedVisibleGroup /> : null}
            <SelectionProbe />
            <PolicyGraphCanvas />
            <GroupMembershipDeck />
          </div>
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("PolicyGraphCanvas", () => {
  it("renders an empty state when no scene graph is visible", () => {
    renderCanvas();

    expect(
      screen.getByText(
        "Select or create a scene with relations to render the policy graph.",
      ),
    ).toBeInTheDocument();
  });

  it("renders bottom deck chip for visible scene groups", async () => {
    renderCanvas(true);

    expect(await screen.findByRole("region", { name: /归属组织/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Payment chain" })).toBeInTheDocument();
  });

  it("selects an entity when a node is clicked", async () => {
    renderCanvas(true);

    fireEvent.click(await screen.findByTestId("rf__node-ent_a"));

    expect(screen.getByLabelText("Selection state")).toHaveTextContent("entity:ent_a");
  });

  it("toggles group entity ids when nodes are clicked with shift", async () => {
    renderCanvas(true);

    fireEvent.click(await screen.findByTestId("rf__node-ent_a"), { shiftKey: true });
    fireEvent.click(await screen.findByTestId("rf__node-ent_b"), { shiftKey: true });

    expect(screen.getByLabelText("Group entity selection")).toHaveTextContent("ent_a,ent_b");
  });
});
