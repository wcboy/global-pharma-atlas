import { beforeEach, describe, expect, it } from "vitest";
import type { DisplayGraph } from "../../store/selectors";
import type { Entity, Relation } from "../../store/types";
import { buildSyntheticDisplayGraphFromPreset } from "../benchmark/syntheticDisplayGraph";
import { buildReactFlowSeedFromRenderModel } from "../buildReactFlowSeedFromRenderModel";
import type { PolicyGraphRenderModel } from "../graphRenderModel";
import {
  LAYOUT_NODE_CARD_GAP,
  LAYOUT_NODE_WIDTH,
  savePositions,
  VIEWPORT_NODE_HEIGHT,
} from "../layout";

const ISO = "2026-01-01T00:00:00Z";

function entity(id: string): Entity {
  return {
    id,
    label: id,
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
    created_at: ISO,
    updated_at: ISO,
  };
}

function relation(id: string, source: string, target: string): Relation {
  return {
    id,
    src_id: source,
    dst_id: target,
    scene_ids: ["bench_scene"],
    label: id,
    interaction_type: "policy_flow",
    direction: "directed",
    description_short: null,
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: ISO,
    updated_at: ISO,
  };
}

function benchModel(
  overrides: Partial<PolicyGraphRenderModel> = {},
): PolicyGraphRenderModel {
  const displayGraph = buildSyntheticDisplayGraphFromPreset("small");
  return {
    activeSceneId: "bench_scene",
    displayGraph,
    groups: [],
    selection: { type: null, id: null },
    draftEntityIds: new Set(),
    draftRelationIds: new Set(),
    draftGroupIds: new Set(),
    layoutNonce: 0,
    layoutStrategy: "cluster",
    expandedParentIds: new Set(),
    issues: new Map(),
    anchorMaps: { byEntity: new Map(), byRelation: new Map() },
    issueSelectionAnchorIds: {
      entities: new Set(),
      relations: new Set(),
    },
    ...overrides,
  };
}

function centerOf(node: { position: { x: number; y: number } }): { x: number; y: number } {
  return {
    x: node.position.x + LAYOUT_NODE_WIDTH / 2,
    y: node.position.y + VIEWPORT_NODE_HEIGHT / 2,
  };
}

function expectNoAabbOverlap(nodes: { position: { x: number; y: number } }[]): void {
  const minDx = LAYOUT_NODE_WIDTH + LAYOUT_NODE_CARD_GAP;
  const minDy = VIEWPORT_NODE_HEIGHT + LAYOUT_NODE_CARD_GAP;
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const a = centerOf(nodes[i]!);
      const b = centerOf(nodes[j]!);
      expect(Math.abs(a.x - b.x) >= minDx || Math.abs(a.y - b.y) >= minDy).toBe(true);
    }
  }
}

function expectUniformCircle(nodes: { position: { x: number; y: number } }[]): void {
  const centers = nodes.map(centerOf);
  const centroid = {
    x: centers.reduce((sum, p) => sum + p.x, 0) / centers.length,
    y: centers.reduce((sum, p) => sum + p.y, 0) / centers.length,
  };
  const radii = centers.map((p) => Math.hypot(p.x - centroid.x, p.y - centroid.y));
  const firstRadius = radii[0]!;
  radii.forEach((radius) => expect(radius).toBeCloseTo(firstRadius, 5));
}

describe("buildReactFlowSeedFromRenderModel", () => {
  beforeEach(() => {
    const map = new Map<string, string>();
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: {
        getItem: (key: string) => (map.has(key) ? map.get(key)! : null),
        setItem: (key: string, value: string) => map.set(key, value),
        removeItem: (key: string) => map.delete(key),
        clear: () => map.clear(),
        key: (index: number) => Array.from(map.keys())[index] ?? null,
        get length() {
          return map.size;
        },
      },
    });
  });

  it("returns null when there is no active scene", () => {
    expect(buildReactFlowSeedFromRenderModel(benchModel({ activeSceneId: null }))).toBeNull();
  });

  it("returns null when the graph is empty", () => {
    const m = benchModel();
    m.displayGraph = {
      entities: [],
      relations: [],
      containmentEdges: [],
      childToParent: new Map(),
    };
    expect(buildReactFlowSeedFromRenderModel(m)).toBeNull();
  });

  it("builds nodes and edges for a synthetic display graph", () => {
    const seed = buildReactFlowSeedFromRenderModel(benchModel());
    expect(seed).not.toBeNull();
    expect(seed!.mergedNodes).toHaveLength(50);
    expect(seed!.baseEdges.length).toBeGreaterThan(0);
    expect(Object.keys(seed!.positions)).toHaveLength(50);
  });

  it("uses network_density positions when layoutStrategy is network_density", () => {
    const cluster = buildReactFlowSeedFromRenderModel(benchModel())!;
    const density = buildReactFlowSeedFromRenderModel(
      benchModel({ layoutStrategy: "network_density" }),
    )!;
    expect(cluster.mergedNodes[0].position).not.toEqual(density.mergedNodes[0].position);
  });

  it("uses circle positions when layoutStrategy is circle", () => {
    const seed = buildReactFlowSeedFromRenderModel(
      benchModel({ layoutStrategy: "circle" }),
    )!;

    expectUniformCircle(seed.mergedNodes);
    expectNoAabbOverlap(seed.mergedNodes);
  });

  it("omits parent-child containment edges in circle layout", () => {
    const displayGraph: DisplayGraph = {
      entities: [entity("parent"), entity("child")],
      relations: [],
      containmentEdges: [{ parent: "parent", child: "child" }],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent: new Map([["parent", ["child"]]]),
    };

    const seed = buildReactFlowSeedFromRenderModel(
      benchModel({
        displayGraph,
        layoutStrategy: "circle",
        expandedParentIds: new Set(["parent"]),
      }),
    )!;

    expect(seed.baseEdges.some((edge) => edge.type === "containment")).toBe(false);
  });

  it("annotates graph nodes with five relationship-size tiers", () => {
    const displayGraph: DisplayGraph = {
      entities: ["hub", "mid", "leaf", "solo", "tail"].map(entity),
      relations: [
        relation("r1", "hub", "mid"),
        relation("r2", "hub", "leaf"),
        relation("r3", "hub", "tail"),
        relation("r4", "mid", "leaf"),
      ],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const seed = buildReactFlowSeedFromRenderModel(
      benchModel({ displayGraph, layoutStrategy: "network_density" }),
    )!;
    const byId = new Map(seed.mergedNodes.map((node) => [node.id, node.data]));
    expect(byId.get("hub")?.relationshipDegree).toBe(3);
    expect(byId.get("solo")?.relationshipDegree).toBe(0);
    expect(byId.get("hub")?.relationshipSizeTier).toBe(5);
    expect(byId.get("solo")?.relationshipSizeTier).toBe(1);
    expect(byId.get("hub")?.relationshipScale).toBeGreaterThan(byId.get("solo")!.relationshipScale!);
  });

  it("keeps parent node coordinates stable when type layout expands children", () => {
    const parent = entity("parent");
    const child = entity("child");
    const sibling = entity("sibling");
    const childIdsByParent = new Map([["parent", ["child"]]]);
    const collapsedDisplayGraph: DisplayGraph = {
      entities: [parent, sibling],
      relations: [],
      containmentEdges: [],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent,
    };
    const expandedDisplayGraph: DisplayGraph = {
      entities: [parent, child, sibling],
      relations: [],
      containmentEdges: [{ parent: "parent", child: "child" }],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent,
    };

    const collapsed = buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "layout_stability",
        displayGraph: collapsedDisplayGraph,
        layoutStrategy: "cluster",
      }),
    )!;
    const expanded = buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "layout_stability",
        displayGraph: expandedDisplayGraph,
        layoutStrategy: "cluster",
        expandedParentIds: new Set(["parent"]),
      }),
    )!;

    const collapsedParent = collapsed.mergedNodes.find((node) => node.id === "parent")!;
    const expandedParent = expanded.mergedNodes.find((node) => node.id === "parent")!;
    const expandedChild = expanded.mergedNodes.find((node) => node.id === "child")!;

    expect(expandedParent.position).toEqual(collapsedParent.position);
    expect(expandedChild.position.x).toBeCloseTo(expandedParent.position.x, 5);
    expect(expandedChild.position.y).toBeGreaterThan(expandedParent.position.y);
  });

  it("re-runs relationship-density layout on expand instead of restoring stale expanded drag positions", () => {
    const parent = entity("parent");
    const child = entity("child");
    const sibling = entity("sibling");
    const childIdsByParent = new Map([["parent", ["child"]]]);
    const collapsedDisplayGraph: DisplayGraph = {
      entities: [parent, sibling],
      relations: [relation("r_parent_sibling", "parent", "sibling")],
      containmentEdges: [],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent,
    };
    const expandedDisplayGraph: DisplayGraph = {
      entities: [parent, child, sibling],
      relations: [
        relation("r_parent_sibling", "parent", "sibling"),
        relation("r_child_sibling", "child", "sibling"),
      ],
      containmentEdges: [{ parent: "parent", child: "child" }],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent,
    };

    buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "density_expansion",
        displayGraph: expandedDisplayGraph,
        layoutStrategy: "network_density",
        expandedParentIds: new Set(["parent"]),
      }),
    )!;
    savePositions("density_expansion", {
      parent: { x: 9000, y: 9000 },
      child: { x: 9300, y: 9000 },
      sibling: { x: 9600, y: 9000 },
    });

    buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "density_expansion",
        displayGraph: collapsedDisplayGraph,
        layoutStrategy: "network_density",
      }),
    )!;
    const expanded = buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "density_expansion",
        displayGraph: expandedDisplayGraph,
        layoutStrategy: "network_density",
        expandedParentIds: new Set(["parent"]),
      }),
    )!;

    const expandedParent = expanded.mergedNodes.find((node) => node.id === "parent")!;

    expect(expanded.mergedNodes).toHaveLength(3);
    expect(expandedParent.position.x).not.toBe(9000);
    expect(expandedParent.position.y).not.toBe(9000);
    expectNoAabbOverlap(expanded.mergedNodes);
  });

  it("re-runs the circle layout when expanding a parent reveals child nodes", () => {
    const parent = entity("parent");
    const child = entity("child");
    const sibling = entity("sibling");
    const childIdsByParent = new Map([["parent", ["child"]]]);
    const collapsedDisplayGraph: DisplayGraph = {
      entities: [parent, sibling],
      relations: [],
      containmentEdges: [],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent,
    };
    const expandedDisplayGraph: DisplayGraph = {
      entities: [parent, child, sibling],
      relations: [],
      containmentEdges: [{ parent: "parent", child: "child" }],
      childToParent: new Map([["child", "parent"]]),
      childIdsByParent,
    };

    const collapsed = buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "circle_expansion",
        displayGraph: collapsedDisplayGraph,
        layoutStrategy: "circle",
      }),
    )!;
    const expanded = buildReactFlowSeedFromRenderModel(
      benchModel({
        activeSceneId: "circle_expansion",
        displayGraph: expandedDisplayGraph,
        layoutStrategy: "circle",
        expandedParentIds: new Set(["parent"]),
      }),
    )!;

    expect(collapsed.mergedNodes).toHaveLength(2);
    expect(expanded.mergedNodes).toHaveLength(3);
    expectUniformCircle(expanded.mergedNodes);
    expectNoAabbOverlap(expanded.mergedNodes);
  });
});
