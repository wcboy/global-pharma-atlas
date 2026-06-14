import Graph, { MultiDirectedGraph } from "graphology";
import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import { SIGMA_HTML_CARD_HEIGHT, SIGMA_HTML_CARD_WIDTH } from "./canvasConstants";
import type { HighlightSets } from "./highlight";
import { nodeGraphCenterFromTopLeft } from "./nodeGraphGeometry";
import { edgeStyleFor } from "./policyEdgeStyle";
import type { PolicyEdgeData } from "./types";
import { policyEdgeUsesDashOverlay } from "./sigmaDashOverlay";
import { edgeVisualFor, nodeVisualFor } from "./visuals";

/**
 * Picking uses a circle; the card is a centered rectangle in graph space
 * ({@link SIGMA_HTML_CARD_WIDTH} × {@link SIGMA_HTML_CARD_HEIGHT}).
 * Use the **inscribed** radius min(w,h)/2 so the disc stays inside the card
 * at every zoom (taller-than-wide cards use width; current card uses height).
 */
const NODE_HIT_RADIUS_GRAPH = Math.min(SIGMA_HTML_CARD_WIDTH, SIGMA_HTML_CARD_HEIGHT) / 2;
const EDGE_BASE = "#868e96";
const EDGE_DIM = "#343a40";
/** Matches {@link ContainmentEdge} stroke. */
const CONTAINMENT_COLOR = "#94a3b8";

const POLICY_EDGE_SIZE = 2;

/**
 * Applies the same opacity semantics as {@link edgeStyleFor} (draft 0.7,
 * dimmed 0.15) to a hex stroke color for Sigma, which reads `color` only.
 */
function sigmaStrokeColor(hexStroke: string, opacity: number): string {
  if (opacity >= 0.999) return hexStroke;
  const m = /^#([0-9a-f]{6})$/i.exec(hexStroke.trim());
  if (!m) return hexStroke;
  const h = m[1];
  const r = Number.parseInt(h.slice(0, 2), 16);
  const g = Number.parseInt(h.slice(2, 4), 16);
  const b = Number.parseInt(h.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${opacity})`;
}

/**
 * Builds a graphology graph for Sigma from the same seed as React Flow,
 * applying Slice-I dimming via {@link HighlightSets}.
 *
 * Policy edges use {@link edgeVisualFor} + {@link edgeStyleFor} for color
 * and opacity; Sigma `type` is `arrow` for directed relations and `line`
 * for undirected. Dashed / draft strokes are drawn in
 * {@link SigmaDashedEdgesLayer} (SVG) and omitted here so they are not
 * doubled under WebGL.
 */
export function seedToSigmaGraph(seed: ReactFlowGraphSeed, highlight: HighlightSets): Graph {
  /** Matches {@link SigmaPolicyGraphView} `SigmaContainer graph={MultiDirectedGraph}` for `import()`. */
  const g = new MultiDirectedGraph();

  for (const n of seed.mergedNodes) {
    const { id, position: pos } = n;
    const c = nodeGraphCenterFromTopLeft(pos);
    const relationshipScale = n.data.relationshipScale ?? 1;
    const entity = n.data.entity;
    const visual = nodeVisualFor(entity.node_kind, entity.actor_type ?? "other");
    const dim = highlight.nodes !== null && !highlight.nodes.has(id);
    g.addNode(id, {
      x: c.x,
      y: c.y,
      label: entity.label,
      size: NODE_HIT_RADIUS_GRAPH * relationshipScale,
      color: dim ? sigmaStrokeColor(visual.color, 0.24) : visual.color,
    });
  }

  for (const e of seed.baseEdges) {
    const src = e.source as string;
    const tgt = e.target as string;
    if (!g.hasNode(src) || !g.hasNode(tgt)) continue;
    const eid = e.id;
    if (e.type === "containment") {
      try {
        g.addEdgeWithKey(eid, src, tgt, {
          type: "line",
          size: 1.25,
          color: CONTAINMENT_COLOR,
        });
      } catch {
        /* duplicate */
      }
    } else {
      const dim = highlight.edges !== null && !highlight.edges.has(eid);
      const pdata = e.data as PolicyEdgeData | undefined;
      const relation = pdata?.relation;
      const isDraft = pdata?.isDraft ?? false;
      try {
        if (relation) {
          if (policyEdgeUsesDashOverlay(relation, isDraft)) continue;
          const style = edgeStyleFor(relation, isDraft, dim);
          const stroke =
            typeof style.stroke === "string" ? style.stroke : edgeVisualFor(relation.interaction_type).color;
          const opacity = typeof style.opacity === "number" ? style.opacity : 1;
          const color = sigmaStrokeColor(stroke, opacity);
          const type = relation.direction === "undirected" ? "line" : "arrow";
          g.addEdgeWithKey(eid, src, tgt, {
            type,
            size: POLICY_EDGE_SIZE,
            color,
          });
        } else {
          g.addEdgeWithKey(eid, src, tgt, {
            type: "line",
            size: 1.5,
            color: dim ? EDGE_DIM : EDGE_BASE,
          });
        }
      } catch {
        /* duplicate */
      }
    }
  }

  return g;
}
