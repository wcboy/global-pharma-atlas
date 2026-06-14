import type Graph from "graphology";
import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import type { GraphIssueAnchorMaps } from "./graphRenderModel";
import { highestSeverity, severityVisualFor } from "./issueVisuals";
import { LAYOUT_NODE_WIDTH, VIEWPORT_NODE_HEIGHT } from "./layout";
import { topLeftFromNodeGraphCenter } from "./nodeGraphGeometry";
import type { Severity } from "../store/types";

/** One clickable issue badge in graph coordinates for Sigma HTML overlay. */
export interface SigmaIssueAnchorPlacement {
  id: string;
  graphX: number;
  graphY: number;
  severity: Severity;
  count: number;
  primaryIssueId: string;
  title: string;
}

function entityTopLeftForAnchors(
  nodeId: string,
  seedPos: { x: number; y: number },
  graph?: Graph,
): { x: number; y: number } {
  if (graph?.hasNode(nodeId)) {
    return topLeftFromNodeGraphCenter({
      x: graph.getNodeAttribute(nodeId, "x") as number,
      y: graph.getNodeAttribute(nodeId, "y") as number,
    });
  }
  return seedPos;
}

/**
 * Derives entity (top-left offset, matching {@link PolicyNode}) and relation
 * (edge midpoint between node centers) placements from the same seed as RF.
 * When `graph` is passed (Sigma live graphology), uses current node centers so
 * dots stay aligned after drag.
 */
export function buildSigmaIssueAnchorPlacements(
  seed: ReactFlowGraphSeed,
  anchorMaps: GraphIssueAnchorMaps,
  graph?: Graph,
): SigmaIssueAnchorPlacement[] {
  const out: SigmaIssueAnchorPlacement[] = [];
  const nodeById = new Map(seed.mergedNodes.map((n) => [n.id, n]));

  for (const n of seed.mergedNodes) {
    const anchors = anchorMaps.byEntity.get(n.id);
    if (!anchors?.length) continue;
    const sev = highestSeverity(anchors);
    if (!sev) continue;
    const tl = entityTopLeftForAnchors(n.id, n.position, graph);
    out.push({
      id: `sigma-ia-entity-${n.id}`,
      graphX: tl.x - 8,
      graphY: tl.y - 8,
      severity: sev,
      count: anchors.length,
      primaryIssueId: anchors[0].issueId,
      title: anchors.map((a) => `[${severityVisualFor(a.severity).label}] ${a.label}`).join("\n"),
    });
  }

  for (const e of seed.baseEdges) {
    if (e.type === "containment") continue;
    const anchors = anchorMaps.byRelation.get(e.id);
    if (!anchors?.length) continue;
    const src = nodeById.get(e.source as string);
    const tgt = nodeById.get(e.target as string);
    if (!src || !tgt) continue;
    const sev = highestSeverity(anchors);
    if (!sev) continue;
    const srcTl = entityTopLeftForAnchors(src.id, src.position, graph);
    const tgtTl = entityTopLeftForAnchors(tgt.id, tgt.position, graph);
    const cs = {
      x: srcTl.x + LAYOUT_NODE_WIDTH / 2,
      y: srcTl.y + VIEWPORT_NODE_HEIGHT / 2,
    };
    const ct = {
      x: tgtTl.x + LAYOUT_NODE_WIDTH / 2,
      y: tgtTl.y + VIEWPORT_NODE_HEIGHT / 2,
    };
    out.push({
      id: `sigma-ia-rel-${e.id}`,
      graphX: (cs.x + ct.x) / 2,
      graphY: (cs.y + ct.y) / 2,
      severity: sev,
      count: anchors.length,
      primaryIssueId: anchors[0].issueId,
      title: anchors.map((a) => `[${severityVisualFor(a.severity).label}] ${a.label}`).join("\n"),
    });
  }

  return out;
}
