import { fireEvent, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Entity } from "../../store";
import type { ReactFlowGraphSeed } from "../buildReactFlowSeedFromRenderModel";
import { SigmaHtmlNodeCardsLayer } from "../SigmaHtmlNodeCardsLayer";
import { themeMutedFillFor } from "../visuals";

const sigmaMock = vi.hoisted(() => {
  const camera = { on: vi.fn(), off: vi.fn() };
  const sigma = {
    getCamera: vi.fn(() => camera),
    on: vi.fn(),
    off: vi.fn(),
    getGraph: vi.fn(() => ({
      hasNode: vi.fn(() => false),
      getNodeAttribute: vi.fn(),
    })),
    graphToViewport: vi.fn((point: { x: number; y: number }) => point),
  };
  return { sigma, camera };
});

vi.mock("@react-sigma/core", () => ({
  useSigma: () => sigmaMock.sigma,
}));

const ISO = "2026-01-01T00:00:00Z";

function entity(overrides: Partial<Entity> = {}): Entity {
  return {
    id: "ent_parent",
    label: "政府监管",
    node_kind: "actor",
    actor_type: "government",
    description_short: null,
    aliases: [],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: ISO,
    updated_at: ISO,
    ...overrides,
  };
}

type CapturedStore = ReturnType<typeof usePolicyGraphStore>;

function StoreProbe({ onStore }: { onStore: (store: CapturedStore) => void }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    onStore(store);
  }, [onStore, store]);
  return null;
}

function renderLayer(seed: ReactFlowGraphSeed) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  let capturedStore: CapturedStore | null = null;
  const result = render(
    <ApiProvider client={client}>
      <StoreProvider>
        <StoreProbe
          onStore={(store) => {
            capturedStore = store;
          }}
        />
        <SigmaHtmlNodeCardsLayer seed={seed} graphSyncKey={0} />
      </StoreProvider>
    </ApiProvider>,
  );
  return {
    ...result,
    getStore: () => {
      if (!capturedStore) throw new Error("store probe did not mount");
      return capturedStore;
    },
  };
}

describe("SigmaHtmlNodeCardsLayer", () => {
  it("caps dense-scene HTML cards and keeps high-degree nodes labeled", () => {
    const seed: ReactFlowGraphSeed = {
      mergedNodes: Array.from({ length: 285 }, (_, index) => ({
        id: `ent_${index}`,
        type: "policy",
        position: { x: index * 4, y: index * 3 },
        data: {
          entity: entity({
            id: `ent_${index}`,
            label: `Entity ${index}`,
            actor_type: index === 284 ? "government" : "payer",
          }),
          relationshipDegree: index,
          relationshipScale: 1,
        },
      })),
      baseEdges: [],
      positions: {},
    };

    renderLayer(seed);

    expect(screen.getAllByTestId(/^sigma-policy-node-/)).toHaveLength(260);
    expect(screen.getByTestId("sigma-policy-node-ent_284")).toBeInTheDocument();
    expect(screen.queryByTestId("sigma-policy-node-ent_0")).not.toBeInTheDocument();
  });

  it("renders and toggles sub-entity footer controls on Sigma cards", () => {
    const seed: ReactFlowGraphSeed = {
      mergedNodes: [
        {
          id: "ent_parent",
          type: "policy",
          position: { x: 0, y: 0 },
          data: {
            entity: entity({ sub_entity_ids: ["ent_child_a", "ent_child_b"] }),
            childrenExpanded: false,
          },
        },
      ],
      baseEdges: [],
      positions: { ent_parent: { x: 0, y: 0 } },
    };

    const { getStore } = renderLayer(seed);

    const toggle = screen.getByRole("button", { name: "展开子实体", hidden: true });
    expect(toggle).toHaveTextContent("2 子实体");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(getStore().getState().expandedParentIds.has("ent_parent")).toBe(false);

    fireEvent.click(toggle);

    expect(getStore().getState().expandedParentIds.has("ent_parent")).toBe(true);
  });

  it("tints parent Sigma cards with the actor theme color", () => {
    const seed: ReactFlowGraphSeed = {
      mergedNodes: [
        {
          id: "ent_parent",
          type: "policy",
          position: { x: 0, y: 0 },
          data: {
            entity: entity({ sub_entity_ids: ["ent_child_a"] }),
            childrenExpanded: false,
          },
        },
      ],
      baseEdges: [],
      positions: { ent_parent: { x: 0, y: 0 } },
    };

    renderLayer(seed);

    expect(screen.getByTestId("sigma-policy-node-ent_parent")).toHaveAttribute(
      "data-parent-node",
      "true",
    );
    expect(screen.getByTestId("sigma-policy-node-ent_parent")).toHaveStyle({
      backgroundColor: themeMutedFillFor("#9333ea"),
    });
  });
});
