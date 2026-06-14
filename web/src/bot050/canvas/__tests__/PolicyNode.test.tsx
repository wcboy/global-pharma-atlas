import { fireEvent, render, screen } from "@testing-library/react";
import { ReactFlowProvider } from "@xyflow/react";
import { useEffect } from "react";
import { describe, expect, it } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { useStore } from "zustand";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Entity } from "../../store";
import { PolicyNode } from "../PolicyNode";
import { themeMutedFillFor } from "../visuals";

function entity(
  actorType = "payer",
  overrides: Partial<Entity> = {},
): Entity {
  return {
    id: "ent_a",
    label: "Commercial payer",
    node_kind: "actor",
    actor_type: actorType,
    description_short: "Handles reimbursement",
    aliases: ["insurer"],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
    ...overrides,
  } as Entity;
}

let capturedStore: ReturnType<typeof usePolicyGraphStore> | null = null;

function StoreProbe() {
  const store = usePolicyGraphStore();
  useEffect(() => {
    capturedStore = store;
  }, [store]);
  return null;
}

function PolicyNodeHarness(props: { narrativeCount?: number; entity?: Entity }) {
  const ent = props.entity ?? entity();
  const policyStore = usePolicyGraphStore();
  const childrenExpanded = useStore(policyStore, (s) => s.expandedParentIds.has(ent.id));
  return (
    <PolicyNode
      id={ent.id}
      selected={false}
      selectable={false}
      deletable={false}
      draggable={false}
      type="policy"
      dragging={false}
      zIndex={0}
      isConnectable
      positionAbsoluteX={0}
      positionAbsoluteY={0}
      data={{
        entity: ent,
        narrativeCount: props.narrativeCount,
        childrenExpanded,
      }}
    />
  );
}

function renderPolicyNode(props: { narrativeCount?: number; entity?: Entity } = {}) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <StoreProbe />
          <ReactFlowProvider>
            <PolicyNodeHarness entity={props.entity} narrativeCount={props.narrativeCount} />
          </ReactFlowProvider>
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("PolicyNode", () => {
  it("renders actor label, type, description, and alias count", () => {
    renderPolicyNode();

    expect(screen.getByText("Commercial payer")).toBeInTheDocument();
    expect(screen.getByText("支付方")).toBeInTheDocument();
    expect(screen.getByText("Handles reimbursement")).toBeInTheDocument();
    expect(screen.getByText("1 别名")).toBeInTheDocument();
  });

  it("renders narrative badge when provided", () => {
    renderPolicyNode({ narrativeCount: 3 });

    expect(screen.getByText("3 笔记")).toBeInTheDocument();
  });

  it("renders an expand caret for parents with sub_entity_ids and toggles store state on click", () => {
    renderPolicyNode({
      entity: entity("provider", {
        id: "ent_a",
        label: "三甲医院",
        sub_entity_ids: ["ent_child_1", "ent_child_2"],
      } as Partial<Entity>),
    });
    const caret = screen.getByRole("button", { name: /展开子实体|折叠子实体/ });
    expect(caret).toHaveAttribute("aria-expanded", "false");
    expect(capturedStore).not.toBeNull();
    expect(capturedStore!.getState().expandedParentIds.has("ent_a")).toBe(false);

    fireEvent.click(caret);

    expect(capturedStore!.getState().expandedParentIds.has("ent_a")).toBe(true);
  });

  it("does not render the caret when there are no children", () => {
    renderPolicyNode();
    expect(
      screen.queryByRole("button", { name: /展开子实体|折叠子实体/ }),
    ).not.toBeInTheDocument();
  });

  // Slice L.3 — collapsed parents render as a thickened card stack with
  // a count badge. Thickness is bucketed (1 / 2-3 / 4-7 / 8+) so the
  // visual encodes magnitude without being noisy.
  describe("stacked-card visual (L.3)", () => {
    function parent(count: number, opts: { expanded?: boolean } = {}) {
      const ids = Array.from({ length: count }, (_, i) => `child_${i}`);
      const { container } = renderPolicyNode({
        entity: entity("provider", {
          id: "ent_p",
          label: "医院集团",
          sub_entity_ids: ids,
        } as Partial<Entity>),
      });
      if (opts.expanded) {
        capturedStore!.getState().toggleParentExpanded("ent_p");
      }
      return container;
    }

    it("renders no stack layers when no children", () => {
      const { container } = renderPolicyNode();
      expect(container.querySelectorAll('[data-testid="stack-shadow"]')).toHaveLength(0);
    });

    it("renders 1 layer for 1 child", () => {
      const c = parent(1);
      expect(c.querySelectorAll('[data-testid="stack-shadow"]')).toHaveLength(1);
    });

    it("renders 2 layers for 2-3 children", () => {
      const c = parent(3);
      expect(c.querySelectorAll('[data-testid="stack-shadow"]')).toHaveLength(2);
    });

    it("renders 3 layers for 4-7 children", () => {
      const c = parent(5);
      expect(c.querySelectorAll('[data-testid="stack-shadow"]')).toHaveLength(3);
    });

    it("caps at 4 layers for 8+ children", () => {
      const c = parent(20);
      expect(c.querySelectorAll('[data-testid="stack-shadow"]')).toHaveLength(4);
    });

    it("shows a child-count badge on the front card", () => {
      parent(7);
      expect(screen.getByTestId("sub-entity-count-badge")).toHaveTextContent("7");
    });

    it("tints the parent front card with the actor theme color", () => {
      parent(7);
      expect(screen.getByTestId("policy-node-ent_p")).toHaveAttribute("data-parent-node", "true");
      expect(screen.getByTestId("policy-node-ent_p")).toHaveStyle({
        backgroundColor: themeMutedFillFor("#059669"),
      });
    });

    it("hides stack layers when the parent is expanded", async () => {
      const c = parent(5, { expanded: true });
      await new Promise((r) => setTimeout(r, 0));
      expect(c.querySelectorAll('[data-testid="stack-shadow"]')).toHaveLength(0);
    });
  });
});
