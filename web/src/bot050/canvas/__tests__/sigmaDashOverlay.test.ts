import { describe, expect, it } from "vitest";
import type { DisplayGraph } from "../../store/selectors";
import type { Entity, Relation } from "../../store/types";
import { buildReactFlowSeedFromRenderModel } from "../buildReactFlowSeedFromRenderModel";
import { computeHighlightSets } from "../highlight";
import type { PolicyGraphRenderModel } from "../graphRenderModel";
import { seedToSigmaGraph } from "../seedToSigmaGraph";
import { buildSigmaDashEdgeSpecs, policyEdgeUsesDashOverlay } from "../sigmaDashOverlay";

const ISO = "2026-01-01T00:00:00Z";

function tinyEntity(id: string): Entity {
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

function tinyRelation(
  id: string,
  src_id: string,
  dst_id: string,
  interaction_type: Relation["interaction_type"],
  direction: Relation["direction"],
): Relation {
  return {
    id,
    src_id,
    dst_id,
    scene_ids: ["s1"],
    label: "r",
    interaction_type,
    direction,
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

function modelWithGraph(displayGraph: DisplayGraph): PolicyGraphRenderModel {
  return {
    activeSceneId: "s1",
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
  };
}

describe("policyEdgeUsesDashOverlay", () => {
  it("is true for drafts and dashed interaction types", () => {
    const contractual = tinyRelation("r1", "a", "b", "contractual", "directed");
    expect(policyEdgeUsesDashOverlay(contractual, false)).toBe(true);
    expect(policyEdgeUsesDashOverlay(contractual, true)).toBe(true);
    const money = tinyRelation("r2", "a", "b", "money_flow", "directed");
    expect(policyEdgeUsesDashOverlay(money, false)).toBe(false);
    expect(policyEdgeUsesDashOverlay(money, true)).toBe(true);
  });
});

describe("buildSigmaDashEdgeSpecs + seedToSigmaGraph", () => {
  it("omits dashed policy edges from WebGL graph and lists them for SVG overlay", () => {
    const rel = tinyRelation("rel_c", "a", "b", "contractual", "directed");
    const displayGraph: DisplayGraph = {
      entities: [tinyEntity("a"), tinyEntity("b")],
      relations: [rel],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const model = modelWithGraph(displayGraph);
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(model.selection, displayGraph.relations, model.groups);
    const g = seedToSigmaGraph(seed!, hl);
    expect(g.hasEdge("rel_c")).toBe(false);

    const specs = buildSigmaDashEdgeSpecs(seed!, hl, model.selection);
    expect(specs).toHaveLength(1);
    expect(specs[0]!.id).toBe("rel_c");
    expect(specs[0]!.directed).toBe(true);
  });
});
