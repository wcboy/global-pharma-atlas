import type { Edge, Node } from "@xyflow/react";
import {
  buildContainmentEdges,
  buildFlowEdges,
  buildFlowNodes,
} from "./graphElements";
import type { PolicyGraphRenderModel } from "./graphRenderModel";
import {
  applySavedPositions,
  clusteredLayout,
  circularLayout,
  forceDirectedLayoutFromRandomSeed,
  layoutRngSeed,
  loadPositions,
  mulberry32,
  relationDegreeByNode,
  relationshipScaleForTier,
  relationshipSizeTier,
  savePositions,
  type PositionMap,
} from "./layout";
import { edgeMarkerFor } from "./policyEdgeStyle";
import type { PolicyNodeData } from "./types";

/** Same threshold as legacy `PolicyGraphCanvas` — DOM edge labels drop above this count. */
export const DENSE_POLICY_EDGE_THRESHOLD = 72;

function dedupeNodesById(nodes: Node<PolicyNodeData>[]): Node<PolicyNodeData>[] {
  const seen = new Set<string>();
  const out: Node<PolicyNodeData>[] = [];
  for (const n of nodes) {
    if (seen.has(n.id)) continue;
    seen.add(n.id);
    out.push(n);
  }
  return out;
}

function dedupeEdgesById(edges: Edge[]): Edge[] {
  const seen = new Set<string>();
  const out: Edge[] = [];
  for (const e of edges) {
    if (seen.has(e.id)) continue;
    seen.add(e.id);
    out.push(e);
  }
  return out;
}

function hasSavedPositionsForExactVisibleSet(
  nodes: readonly Node<PolicyNodeData>[],
  saved: PositionMap,
): boolean {
  if (nodes.length === 0) return false;
  const visibleIds = new Set(nodes.map((node) => node.id));
  const savedIds = Object.keys(saved);
  if (savedIds.length !== visibleIds.size) return false;
  return savedIds.every((id) => visibleIds.has(id)) && nodes.every((node) => saved[node.id]);
}

export interface ReactFlowGraphSeed {
  mergedNodes: Node<PolicyNodeData>[];
  baseEdges: Edge[];
  positions: PositionMap;
}

/**
 * Pipeline: {@link PolicyGraphRenderModel} → layout,
 * merged with saved drag positions, React Flow `Node` / `Edge` seeds.
 *
 * `network_density`: when the saved coordinate set does not exactly match
 * the current visible node set, runs {@link forceDirectedLayoutFromRandomSeed}
 * then **persists** the result via {@link savePositions}. Expanding/collapsing
 * children therefore triggers a fresh relationship-density arrangement.
 *
 * `circle`: when the visible node set changes (including parent expand/collapse),
 * runs {@link circularLayout} again and persists the new non-overlapping circle.
 */
export function buildReactFlowSeedFromRenderModel(
  model: PolicyGraphRenderModel,
  denseEdgeThreshold: number = DENSE_POLICY_EDGE_THRESHOLD,
): ReactFlowGraphSeed | null {
  const {
    activeSceneId,
    displayGraph,
    draftEntityIds,
    draftRelationIds,
    expandedParentIds,
    anchorMaps,
    layoutStrategy,
    layoutNonce,
  } = model;
  const { entities, relations, containmentEdges: containmentPairs } = displayGraph;

  if (!activeSceneId || entities.length === 0) {
    return null;
  }

  const visibleEntityIds = new Set(entities.map((e) => e.id));
  const policyRelationCount = relations.filter(
    (r) => visibleEntityIds.has(r.src_id) && visibleEntityIds.has(r.dst_id),
  ).length;
  const useLitePolicyEdges = policyRelationCount >= denseEdgeThreshold;
  const degreeByNode = relationDegreeByNode(
    entities.map((entity) => entity.id),
    relations
      .filter((r) => visibleEntityIds.has(r.src_id) && visibleEntityIds.has(r.dst_id))
      .map((r) => ({ source: r.src_id, target: r.dst_id })),
  );
  const maxDegree = Math.max(0, ...Array.from(degreeByNode.values()));

  const baseNodes = buildFlowNodes(entities, draftEntityIds).map((n) => ({
    ...n,
    data: {
      ...n.data,
      relationshipDegree: degreeByNode.get(n.id) ?? 0,
      relationshipSizeTier: relationshipSizeTier(degreeByNode.get(n.id) ?? 0, maxDegree),
      relationshipScale: relationshipScaleForTier(
        relationshipSizeTier(degreeByNode.get(n.id) ?? 0, maxDegree),
      ),
      visibleSubEntityCount: displayGraph.childIdsByParent?.get(n.id)?.length ?? 0,
      issueAnchors: [...(anchorMaps.byEntity.get(n.id) ?? [])],
      childrenExpanded: expandedParentIds.has(n.id),
    },
  }));

  const policyEdgeType = useLitePolicyEdges ? ("policyLite" as const) : ("policy" as const);
  const policyEdges = buildFlowEdges(relations, visibleEntityIds, draftRelationIds).map(
    (edge) => ({
      ...edge,
      type: policyEdgeType,
      data: edge.data
        ? {
            ...edge.data,
            issueAnchors: [...(anchorMaps.byRelation.get(edge.id) ?? [])],
          }
        : edge.data,
      markerEnd: edge.data ? edgeMarkerFor(edge.data.relation) : undefined,
    }),
  );

  const containmentEdgeList =
    layoutStrategy === "circle" ? [] : buildContainmentEdges(containmentPairs);
  const baseEdges: Edge[] = dedupeEdgesById([...containmentEdgeList, ...policyEdges]);

  const savedBefore = loadPositions(activeSceneId);

  let laidOut: Node<PolicyNodeData>[];
  if (layoutStrategy === "network_density") {
    const sortedIds = [...baseNodes.map((n) => n.id)].sort();
    if (hasSavedPositionsForExactVisibleSet(baseNodes, savedBefore)) {
      laidOut = baseNodes.map((n) => ({ ...n, position: savedBefore[n.id]! }));
    } else {
      const rng = mulberry32(layoutRngSeed(activeSceneId, layoutNonce, sortedIds));
      laidOut = forceDirectedLayoutFromRandomSeed(baseNodes, baseEdges, { rng });
      savePositions(
        activeSceneId,
        Object.fromEntries(laidOut.map((node) => [node.id, node.position])),
      );
    }
  } else if (layoutStrategy === "circle") {
    if (hasSavedPositionsForExactVisibleSet(baseNodes, savedBefore)) {
      laidOut = baseNodes.map((n) => ({ ...n, position: savedBefore[n.id]! }));
    } else {
      laidOut = circularLayout(baseNodes, { containmentPairs });
      savePositions(
        activeSceneId,
        Object.fromEntries(laidOut.map((node) => [node.id, node.position])),
      );
    }
  } else {
    laidOut = clusteredLayout(baseNodes, { containmentPairs });
  }

  const saved = loadPositions(activeSceneId);
  const mergedNodes = dedupeNodesById(applySavedPositions(laidOut, saved));
  const positions: PositionMap = Object.fromEntries(
    mergedNodes.map((n) => [n.id, n.position]),
  );

  return { mergedNodes, baseEdges, positions };
}
