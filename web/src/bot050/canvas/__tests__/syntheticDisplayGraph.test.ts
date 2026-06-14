import { describe, expect, it } from "vitest";
import {
  BENCHMARK_PRESETS,
  buildSyntheticDisplayGraph,
  buildSyntheticDisplayGraphFromPreset,
} from "../benchmark/syntheticDisplayGraph";

describe("buildSyntheticDisplayGraph", () => {
  it("creates the requested node count", () => {
    const g = buildSyntheticDisplayGraph({
      nodeCount: 12,
      relationCount: 20,
      seed: 42,
    });
    expect(g.entities).toHaveLength(12);
    expect(g.containmentEdges).toHaveLength(0);
    expect(g.childToParent.size).toBe(0);
  });

  it("reaches target relation count for medium preset wiring", () => {
    const { nodeCount, relationCount } = BENCHMARK_PRESETS.medium;
    const g = buildSyntheticDisplayGraph({
      nodeCount,
      relationCount,
      seed: 1,
    });
    expect(g.relations.length).toBe(relationCount);
  });

  it("preset large matches plan book numbers", () => {
    const g = buildSyntheticDisplayGraphFromPreset("large");
    expect(g.entities).toHaveLength(500);
    expect(g.relations).toHaveLength(800);
  });
});
