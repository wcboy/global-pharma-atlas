import type { Edge, Node } from "@xyflow/react";
import { beforeEach, describe, expect, it } from "vitest";
import {
  ACTOR_TYPE_COLUMN_ORDER,
  clusteredLayout,
  circularLayout,
  forceDirectedLayoutFromRandomSeed,
  layoutRngSeed,
  LAYOUT_NODE_CARD_GAP,
  LAYOUT_NODE_WIDTH,
  loadPositions,
  migrateReplacementPositions,
  mulberry32,
  savePositions,
  VIEWPORT_NODE_HEIGHT,
} from "../layout";

// happy-dom's bundled localStorage is incomplete in this project's
// vitest config (no removeItem/clear). Patch a minimal in-memory
// shim before each test so layout.ts has a working store.
beforeEach(() => {
  const map = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (k: string) => (map.has(k) ? map.get(k)! : null),
      setItem: (k: string, v: string) => map.set(k, v),
      removeItem: (k: string) => map.delete(k),
      clear: () => map.clear(),
      key: (i: number) => Array.from(map.keys())[i] ?? null,
      get length() {
        return map.size;
      },
    },
  });
});

const SCENE = "sc_test";

type ClusterNodeData = {
  entity?: {
    actor_type?: string | null;
    node_kind?: string | null;
  };
  visibleSubEntityCount?: number;
  childrenExpanded?: boolean;
};

function mkNode(id: string, actorType: string | null): Node<ClusterNodeData> {
  return {
    id,
    type: "policy",
    position: { x: 0, y: 0 },
    data: { entity: { actor_type: actorType } },
  };
}

function centerOf(node: Node<ClusterNodeData>): { x: number; y: number } {
  return {
    x: node.position.x + LAYOUT_NODE_WIDTH / 2,
    y: node.position.y + VIEWPORT_NODE_HEIGHT / 2,
  };
}

function expectNoAabbOverlap(nodes: Node<ClusterNodeData>[]): void {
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

function withSubEntityCount(
  node: Node<ClusterNodeData>,
  visibleSubEntityCount: number,
): Node<ClusterNodeData> {
  return {
    ...node,
    data: {
      ...node.data,
      visibleSubEntityCount,
    },
  };
}

describe("clusteredLayout", () => {
  it("returns the input untouched when empty", () => {
    expect(clusteredLayout<ClusterNodeData>([])).toEqual([]);
  });

  it("places same-actor_type nodes in the same x column", () => {
    const out = clusteredLayout([
      mkNode("g1", "government"),
      mkNode("g2", "government"),
      mkNode("s1", "supplier"),
    ]);
    const xs = new Map(out.map((n) => [n.id, n.position.x]));
    expect(xs.get("g1")).toBe(xs.get("g2"));
    expect(xs.get("g1")).not.toBe(xs.get("s1"));
  });

  it("spaces stacked column nodes by at least VIEWPORT_NODE_HEIGHT + gap (no vertical overlap)", () => {
    const out = clusteredLayout([mkNode("g1", "government"), mkNode("g2", "government")]);
    const g1 = out.find((n) => n.id === "g1")!;
    const g2 = out.find((n) => n.id === "g2")!;
    const dy = Math.abs(g2.position.y - g1.position.y);
    expect(dy).toBeGreaterThanOrEqual(VIEWPORT_NODE_HEIGHT + 48);
  });

  it("orders columns left-to-right per ACTOR_TYPE_COLUMN_ORDER", () => {
    // government (0) < supplier (2) < intermediary (4)
    const out = clusteredLayout([
      mkNode("i1", "intermediary"),
      mkNode("s1", "supplier"),
      mkNode("g1", "government"),
    ]);
    const xs = new Map(out.map((n) => [n.id, n.position.x]));
    expect(xs.get("g1")).toBeLessThan(xs.get("s1")!);
    expect(xs.get("s1")).toBeLessThan(xs.get("i1")!);
  });

  it("appends unknown actor_types after the canonical columns, sorted", () => {
    const out = clusteredLayout([
      mkNode("a1", "zeta_unknown"),
      mkNode("a2", "alpha_unknown"),
      mkNode("g1", "government"),
    ]);
    const xs = new Map(out.map((n) => [n.id, n.position.x]));
    // government before either unknown
    expect(xs.get("g1")).toBeLessThan(xs.get("a2")!);
    // alphabetical within the unknown tail
    expect(xs.get("a2")).toBeLessThan(xs.get("a1")!);
  });

  it("buckets null actor_type into 'other' instead of crashing", () => {
    expect(ACTOR_TYPE_COLUMN_ORDER).toContain("other");
    const out = clusteredLayout([mkNode("n1", null)]);
    expect(out).toHaveLength(1);
    expect(out[0].position.x).toBeGreaterThanOrEqual(0);
  });

  it("keeps a parent in place and opens children downward in type layout", () => {
    const collapsed = clusteredLayout([
      withSubEntityCount(mkNode("parent", "government"), 2),
      mkNode("sibling", "government"),
    ]);
    const expanded = clusteredLayout(
      [
        withSubEntityCount(mkNode("parent", "government"), 2),
        mkNode("child_a", "provider"),
        mkNode("child_b", "supplier"),
        mkNode("sibling", "government"),
      ],
      {
        containmentPairs: [
          { parent: "parent", child: "child_a" },
          { parent: "parent", child: "child_b" },
        ],
      },
    );

    const collapsedById = new Map(collapsed.map((node) => [node.id, node]));
    const expandedById = new Map(expanded.map((node) => [node.id, node]));
    const parent = expandedById.get("parent")!;
    const childA = expandedById.get("child_a")!;
    const childB = expandedById.get("child_b")!;

    expect(parent.position).toEqual(collapsedById.get("parent")!.position);
    expect(childA.position.x).toBeCloseTo(parent.position.x, 5);
    expect(childB.position.x).toBeCloseTo(parent.position.x, 5);
    expect(childA.position.y).toBeGreaterThan(parent.position.y);
    expect(childB.position.y).toBeGreaterThan(childA.position.y);
    expect(expandedById.get("sibling")!.position.y).toBeGreaterThan(childB.position.y);
    expectNoAabbOverlap([parent, childA, childB, expandedById.get("sibling")!]);
  });

  it("continues expanded children downward below the parent", () => {
    const out = clusteredLayout(
      [
        withSubEntityCount(mkNode("parent", "government"), 4),
        mkNode("child_a", "provider"),
        mkNode("child_b", "supplier"),
        mkNode("child_c", "payer"),
        mkNode("child_d", "patient"),
      ],
      {
        containmentPairs: [
          { parent: "parent", child: "child_a" },
          { parent: "parent", child: "child_b" },
          { parent: "parent", child: "child_c" },
          { parent: "parent", child: "child_d" },
        ],
      },
    );
    const byId = new Map(out.map((node) => [node.id, node]));
    const parent = byId.get("parent")!;
    const children = ["child_a", "child_b", "child_c", "child_d"].map((id) => byId.get(id)!);

    children.forEach((child, index) => {
      expect(child.position.x).toBeCloseTo(parent.position.x, 5);
      expect(child.position.y).toBeCloseTo(
        parent.position.y + (index + 1) * (VIEWPORT_NODE_HEIGHT + 48),
        5,
      );
    });
    expectNoAabbOverlap(out);
  });

  it("keeps high-level parent nodes parallel even when they own many children", () => {
    const out = clusteredLayout([
      withSubEntityCount(mkNode("government_parent", "government"), 12),
      withSubEntityCount(mkNode("payer_parent", "payer"), 9),
      withSubEntityCount(mkNode("provider_parent", "provider"), 15),
      withSubEntityCount(mkNode("supplier_parent", "supplier"), 8),
    ]);
    const yById = new Map(out.map((node) => [node.id, node.position.y]));

    expect(yById.get("government_parent")).toBe(yById.get("payer_parent"));
    expect(yById.get("government_parent")).toBe(yById.get("provider_parent"));
    expect(yById.get("government_parent")).toBe(yById.get("supplier_parent"));
  });
});

describe("circularLayout", () => {
  it("returns the input untouched when empty", () => {
    expect(circularLayout<ClusterNodeData>([])).toEqual([]);
  });

  it("places visible nodes on one evenly spaced circle", () => {
    const nodes = Array.from({ length: 12 }, (_, idx) => mkNode(`n${idx}`, "other"));
    const out = circularLayout(nodes);
    const centers = out.map(centerOf);
    const centroid = {
      x: centers.reduce((sum, p) => sum + p.x, 0) / centers.length,
      y: centers.reduce((sum, p) => sum + p.y, 0) / centers.length,
    };
    const radii = centers.map((p) => Math.hypot(p.x - centroid.x, p.y - centroid.y));
    const firstRadius = radii[0]!;

    radii.forEach((radius) => {
      expect(radius).toBeGreaterThan(0);
      expect(radius).toBeCloseTo(firstRadius, 5);
    });
  });

  it("places expanded children immediately clockwise after their parent on the circle", () => {
    const out = circularLayout(
      [
        mkNode("parent", "government"),
        mkNode("sibling", "payer"),
        mkNode("child_a", "provider"),
        mkNode("child_b", "supplier"),
      ],
      {
        containmentPairs: [
          { parent: "parent", child: "child_a" },
          { parent: "parent", child: "child_b" },
        ],
      },
    );
    const centers = out.map(centerOf);
    const centroid = {
      x: centers.reduce((sum, p) => sum + p.x, 0) / centers.length,
      y: centers.reduce((sum, p) => sum + p.y, 0) / centers.length,
    };
    const clockwiseIds = out
      .map((node) => {
        const c = centerOf(node);
        return {
          id: node.id,
          angle: Math.atan2(c.y - centroid.y, c.x - centroid.x),
        };
      })
      .sort((a, b) => a.angle - b.angle)
      .map((entry) => entry.id);

    expect(clockwiseIds.slice(0, 3)).toEqual(["parent", "child_a", "child_b"]);
  });

  it("scales the circle radius enough to avoid card overlap for dense scenes", () => {
    const nodes = Array.from({ length: 80 }, (_, idx) => mkNode(`dense_${idx}`, "other"));
    const out = circularLayout(nodes);

    expectNoAabbOverlap(out);
  });
});

describe("forceDirectedLayoutFromRandomSeed", () => {
  it("returns the input untouched when empty", () => {
    expect(forceDirectedLayoutFromRandomSeed<ClusterNodeData>([], [])).toEqual([]);
  });

  it("layoutRngSeed is stable for the same inputs", () => {
    expect(layoutRngSeed("sc1", 3, ["b", "a"])).toBe(layoutRngSeed("sc1", 3, ["b", "a"]));
    expect(layoutRngSeed("sc1", 3, ["b", "a"])).not.toBe(layoutRngSeed("sc1", 4, ["b", "a"]));
  });

  it("keeps axis-aligned node boxes separated (no overlap on centers + half extents)", () => {
    const mk = (id: string) =>
      ({
        id,
        type: "policy",
        position: { x: 0, y: 0 },
        data: { entity: { actor_type: "other" } },
      }) as Node<ClusterNodeData>;
    const nodes = [mk("a"), mk("b"), mk("c")];
    const edges: Edge[] = [
      { id: "e1", source: "a", target: "b", type: "policy" },
      { id: "e2", source: "b", target: "c", type: "policy" },
    ];
    const rng = mulberry32(layoutRngSeed("scene_x", 1, ["a", "b", "c"]));
    const out = forceDirectedLayoutFromRandomSeed(nodes, edges, { rng, iterations: 200 });
    const minDx = LAYOUT_NODE_WIDTH + LAYOUT_NODE_CARD_GAP;
    const minDy = VIEWPORT_NODE_HEIGHT + LAYOUT_NODE_CARD_GAP;
    const centers = out.map((n) => ({
      id: n.id,
      cx: n.position.x + LAYOUT_NODE_WIDTH / 2,
      cy: n.position.y + VIEWPORT_NODE_HEIGHT / 2,
    }));
    for (let i = 0; i < centers.length; i++) {
      for (let j = i + 1; j < centers.length; j++) {
        const p = centers[i]!;
        const q = centers[j]!;
        const dx = Math.abs(p.cx - q.cx);
        const dy = Math.abs(p.cy - q.cy);
        expect(dx >= minDx || dy >= minDy).toBe(true);
      }
    }
  });

  it("shortens average edge length vs trivial spread seed (chain)", () => {
    const mk = (id: string) =>
      ({
        id,
        type: "policy",
        position: { x: 0, y: 0 },
        data: { entity: { actor_type: "other" } },
      }) as Node<ClusterNodeData>;
    const nodes = [mk("a"), mk("b"), mk("c"), mk("d")];
    const edges: Edge[] = [
      { id: "e1", source: "a", target: "b", type: "policy" },
      { id: "e2", source: "b", target: "c", type: "policy" },
      { id: "e3", source: "c", target: "d", type: "policy" },
    ];
    const rng = mulberry32(layoutRngSeed("sc2", 2, ["a", "b", "c", "d"]));
    const spread: Node<ClusterNodeData>[] = nodes.map((n, idx) => ({
      ...n,
      position: { x: 24 + idx * 400, y: 24 },
    }));
    const meanLen = (arr: Node<ClusterNodeData>[]) => {
      const c = (n: Node<ClusterNodeData>) => ({
        x: n.position.x + LAYOUT_NODE_WIDTH / 2,
        y: n.position.y + VIEWPORT_NODE_HEIGHT / 2,
      });
      const m = new Map(arr.map((n) => [n.id, c(n)]));
      let s = 0;
      for (const e of edges) {
        const p0 = m.get(e.source as string)!;
        const p1 = m.get(e.target as string)!;
        s += Math.hypot(p0.x - p1.x, p0.y - p1.y);
      }
      return s / edges.length;
    };
    const relaxed = forceDirectedLayoutFromRandomSeed(spread, edges, { rng, iterations: 200 });
    expect(meanLen(relaxed)).toBeLessThan(meanLen(spread));
  });

  it("places the highest-degree node closest to the layout center", () => {
    const mk = (id: string) =>
      ({
        id,
        type: "policy",
        position: { x: 0, y: 0 },
        data: { entity: { actor_type: "other" } },
      }) as Node<ClusterNodeData>;
    const nodes = ["hub", "a", "b", "c", "d", "e", "f"].map(mk);
    const edges: Edge[] = ["a", "b", "c", "d", "e", "f"].map((id, idx) => ({
      id: `e_${idx}`,
      source: "hub",
      target: id,
      type: "policy",
    }));
    const rng = mulberry32(layoutRngSeed("degree_center", 1, nodes.map((n) => n.id).sort()));
    const out = forceDirectedLayoutFromRandomSeed(nodes, edges, { rng, iterations: 220 });
    const centers = new Map(
      out.map((n) => [
        n.id,
        {
          x: n.position.x + LAYOUT_NODE_WIDTH / 2,
          y: n.position.y + VIEWPORT_NODE_HEIGHT / 2,
        },
      ]),
    );
    const centroid = {
      x: Array.from(centers.values()).reduce((sum, p) => sum + p.x, 0) / centers.size,
      y: Array.from(centers.values()).reduce((sum, p) => sum + p.y, 0) / centers.size,
    };
    const dist = (id: string) => {
      const p = centers.get(id)!;
      return Math.hypot(p.x - centroid.x, p.y - centroid.y);
    };
    const hubDist = dist("hub");
    const leafDistances = ["a", "b", "c", "d", "e", "f"].map(dist);
    expect(hubDist).toBeLessThanOrEqual(Math.min(...leafDistances));
  });
});

describe("migrateReplacementPositions", () => {
  it("re-keys a draft's saved position onto the original committed id", () => {
    savePositions(SCENE, { draft_y: { x: 100, y: 200 } });

    migrateReplacementPositions(
      SCENE,
      new Map([["draft_y", "ent_w"]]),
    );

    const after = loadPositions(SCENE);
    expect(after).toEqual({ ent_w: { x: 100, y: 200 } });
    expect(after.draft_y).toBeUndefined();
  });

  it("leaves unrelated positions untouched", () => {
    savePositions(SCENE, {
      draft_y: { x: 100, y: 200 },
      ent_other: { x: 5, y: 6 },
    });

    migrateReplacementPositions(SCENE, new Map([["draft_y", "ent_w"]]));

    const after = loadPositions(SCENE);
    expect(after.ent_other).toEqual({ x: 5, y: 6 });
    expect(after.ent_w).toEqual({ x: 100, y: 200 });
  });

  it("is a no-op when the draft has no saved position (user never dragged)", () => {
    savePositions(SCENE, { ent_other: { x: 5, y: 6 } });

    migrateReplacementPositions(SCENE, new Map([["draft_y", "ent_w"]]));

    expect(loadPositions(SCENE)).toEqual({ ent_other: { x: 5, y: 6 } });
  });

  it("draft position wins when both keys exist (user's most recent intent)", () => {
    savePositions(SCENE, {
      draft_y: { x: 100, y: 200 },
      ent_w: { x: 0, y: 0 },
    });

    migrateReplacementPositions(SCENE, new Map([["draft_y", "ent_w"]]));

    expect(loadPositions(SCENE)).toEqual({ ent_w: { x: 100, y: 200 } });
  });

  it("handles multiple replacements in one call", () => {
    savePositions(SCENE, {
      draft_a: { x: 1, y: 1 },
      draft_b: { x: 2, y: 2 },
      ent_other: { x: 9, y: 9 },
    });

    migrateReplacementPositions(
      SCENE,
      new Map([
        ["draft_a", "ent_alpha"],
        ["draft_b", "ent_beta"],
      ]),
    );

    expect(loadPositions(SCENE)).toEqual({
      ent_alpha: { x: 1, y: 1 },
      ent_beta: { x: 2, y: 2 },
      ent_other: { x: 9, y: 9 },
    });
  });

  it("does nothing on an empty mapping", () => {
    savePositions(SCENE, { ent_a: { x: 1, y: 1 } });
    migrateReplacementPositions(SCENE, new Map());
    expect(loadPositions(SCENE)).toEqual({ ent_a: { x: 1, y: 1 } });
  });
});
