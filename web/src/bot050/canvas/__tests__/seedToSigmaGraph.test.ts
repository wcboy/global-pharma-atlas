import { describe, expect, it } from "vitest";
import type { DisplayGraph } from "../../store/selectors";
import type { Entity, Relation } from "../../store/types";
import { buildSyntheticDisplayGraphFromPreset } from "../benchmark/syntheticDisplayGraph";
import { buildReactFlowSeedFromRenderModel } from "../buildReactFlowSeedFromRenderModel";
import { SIGMA_HTML_CARD_HEIGHT, SIGMA_HTML_CARD_WIDTH } from "../canvasConstants";
import { computeHighlightSets } from "../highlight";
import type { PolicyGraphRenderModel } from "../graphRenderModel";
import { seedToSigmaGraph } from "../seedToSigmaGraph";
import { EDGE_VISUAL } from "../visuals";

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

function modelWithGraph(displayGraph: DisplayGraph, selection: PolicyGraphRenderModel["selection"]): PolicyGraphRenderModel {
  return {
    activeSceneId: "s1",
    displayGraph,
    groups: [],
    selection,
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

function benchModel(): PolicyGraphRenderModel {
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
  };
}

describe("seedToSigmaGraph", () => {
  it("creates a graph with the same order as merged RF nodes", () => {
    const model = benchModel();
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(
      { type: null, id: null },
      model.displayGraph.relations,
      model.groups,
    );
    const g = seedToSigmaGraph(seed!, hl);
    expect(g.order).toBe(seed!.mergedNodes.length);
    expect(g.size).toBeGreaterThan(0);
    const expectedHitRadius = Math.min(SIGMA_HTML_CARD_WIDTH, SIGMA_HTML_CARD_HEIGHT) / 2;
    const firstId = seed!.mergedNodes[0]?.id;
    expect(firstId).toBeDefined();
    const firstScale = seed!.mergedNodes[0]?.data.relationshipScale ?? 1;
    expect(g.getNodeAttribute(firstId!, "size")).toBeCloseTo(expectedHitRadius * firstScale, 5);
  });

  it("uses relationship scale to make high-degree nodes larger than low-degree nodes", () => {
    const displayGraph: DisplayGraph = {
      entities: [tinyEntity("hub"), tinyEntity("a"), tinyEntity("b"), tinyEntity("solo")],
      relations: [
        tinyRelation("r_ha", "hub", "a", "policy_flow", "directed"),
        tinyRelation("r_hb", "hub", "b", "policy_flow", "directed"),
      ],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const model = modelWithGraph(displayGraph, { type: null, id: null });
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(model.selection, displayGraph.relations, model.groups);
    const g = seedToSigmaGraph(seed!, hl);
    expect(g.getNodeAttribute("hub", "size")).toBeGreaterThan(g.getNodeAttribute("solo", "size"));
  });

  it("keeps Sigma nodes visually discoverable when dense HTML cards are capped", () => {
    const displayGraph: DisplayGraph = {
      entities: [tinyEntity("payer_node")],
      relations: [],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const model = modelWithGraph(displayGraph, { type: null, id: null });
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(model.selection, displayGraph.relations, model.groups);
    const g = seedToSigmaGraph(seed!, hl);

    expect(g.getNodeAttribute("payer_node", "label")).toBe("payer_node");
    expect(g.getNodeAttribute("payer_node", "color")).toBe("#ea580c");
  });

  it("maps policy edges to Sigma arrow + edgeVisualFor color when highlight spares edges", () => {
    const rel = tinyRelation("rel1", "a", "b", "money_flow", "directed");
    const displayGraph: DisplayGraph = {
      entities: [tinyEntity("a"), tinyEntity("b")],
      relations: [rel],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const model = modelWithGraph(displayGraph, { type: "issue", id: "i1" });
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(model.selection, displayGraph.relations, model.groups);
    const g = seedToSigmaGraph(seed!, hl);
    expect(g.hasEdge("rel1")).toBe(true);
    expect(g.getEdgeAttribute("rel1", "type")).toBe("arrow");
    expect(g.getEdgeAttribute("rel1", "color")).toBe(EDGE_VISUAL.money_flow.color);
  });

  it("keeps parallel policy relations between the same endpoints (multi-graph)", () => {
    const rel1 = tinyRelation("rel_1", "a", "b", "money_flow", "directed");
    const rel2 = tinyRelation("rel_2", "a", "b", "information_flow", "directed");
    const displayGraph: DisplayGraph = {
      entities: [tinyEntity("a"), tinyEntity("b")],
      relations: [rel1, rel2],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const model = modelWithGraph(displayGraph, { type: null, id: null });
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(model.selection, displayGraph.relations, model.groups);
    const g = seedToSigmaGraph(seed!, hl);
    expect(g.hasEdge("rel_1")).toBe(true);
    expect(g.hasEdge("rel_2")).toBe(true);
  });

  it("uses line type for undirected relations", () => {
    const rel = tinyRelation("rel_u", "a", "b", "information_flow", "undirected");
    const displayGraph: DisplayGraph = {
      entities: [tinyEntity("a"), tinyEntity("b")],
      relations: [rel],
      containmentEdges: [],
      childToParent: new Map(),
    };
    const model = modelWithGraph(displayGraph, { type: "issue", id: "i1" });
    const seed = buildReactFlowSeedFromRenderModel(model);
    expect(seed).not.toBeNull();
    const hl = computeHighlightSets(model.selection, displayGraph.relations, model.groups);
    const g = seedToSigmaGraph(seed!, hl);
    expect(g.getEdgeAttribute("rel_u", "type")).toBe("line");
  });
});
