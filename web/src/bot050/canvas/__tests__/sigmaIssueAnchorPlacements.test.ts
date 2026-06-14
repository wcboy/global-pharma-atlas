import { describe, expect, it } from "vitest";
import { buildSyntheticDisplayGraphFromPreset } from "../benchmark/syntheticDisplayGraph";
import { buildReactFlowSeedFromRenderModel } from "../buildReactFlowSeedFromRenderModel";
import type { PolicyGraphRenderModel } from "../graphRenderModel";
import type { IssueAnchor } from "../issueVisuals";
import { buildSigmaIssueAnchorPlacements } from "../sigmaIssueAnchorPlacements";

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

const anchor: IssueAnchor = {
  issueId: "iss1",
  severity: "high",
  status: "open",
  label: "Test issue",
};

describe("buildSigmaIssueAnchorPlacements", () => {
  it("places entity dot at PolicyNode-style offset from node position", () => {
    const seed = buildReactFlowSeedFromRenderModel(benchModel())!;
    const first = seed.mergedNodes[0];
    const placements = buildSigmaIssueAnchorPlacements(seed, {
      byEntity: new Map([[first.id, [anchor]]]),
      byRelation: new Map(),
    });
    expect(placements).toHaveLength(1);
    expect(placements[0]!.id).toBe(`sigma-ia-entity-${first.id}`);
    expect(placements[0]!.graphX).toBe(first.position.x - 8);
    expect(placements[0]!.graphY).toBe(first.position.y - 8);
    expect(placements[0]!.primaryIssueId).toBe("iss1");
  });

  it("adds relation midpoint placement when relation has anchors", () => {
    const seed = buildReactFlowSeedFromRenderModel(benchModel())!;
    const policyEdge = seed.baseEdges.find((e) => e.type !== "containment");
    expect(policyEdge).toBeDefined();
    const placements = buildSigmaIssueAnchorPlacements(seed, {
      byEntity: new Map(),
      byRelation: new Map([[policyEdge!.id, [anchor]]]),
    });
    const rel = placements.find((p) => p.id === `sigma-ia-rel-${policyEdge!.id}`);
    expect(rel).toBeDefined();
    expect(Number.isFinite(rel!.graphX)).toBe(true);
    expect(Number.isFinite(rel!.graphY)).toBe(true);
  });
});
