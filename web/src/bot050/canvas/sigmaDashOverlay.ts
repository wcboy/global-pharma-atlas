import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import type { HighlightSets } from "./highlight";
import { edgeStyleFor } from "./policyEdgeStyle";
import type { PolicyEdgeData } from "./types";
import type { Relation } from "../store/types";
import { edgeVisualFor } from "./visuals";

export interface SigmaDashEdgeSpec {
  readonly id: string;
  readonly source: string;
  readonly target: string;
  readonly directed: boolean;
  readonly stroke: string;
  readonly strokeWidth: number;
  readonly strokeDasharray: string;
  readonly opacity: number;
  readonly selected: boolean;
}

function dashStringForSvg(dash: string | number | undefined): string {
  if (dash === undefined || dash === null) return "4 3";
  return String(dash).replace(/,/g, " ");
}

/**
 * Policy edges that use a non-solid stroke in React Flow (draft or
 * interaction-type dash) are omitted from the Sigma WebGL graph and drawn
 * with SVG in {@link SigmaDashedEdgesLayer}.
 */
export function policyEdgeUsesDashOverlay(relation: Relation, isDraft: boolean): boolean {
  if (isDraft) return true;
  const dash = edgeVisualFor(relation.interaction_type).strokeDasharray;
  const s = String(dash ?? "")
    .replace(/\s/g, "")
    .toLowerCase();
  if (!s || s === "0" || s === "none") return false;
  return true;
}

/**
 * Builds dashed SVG overlay specs aligned with {@link seedToSigmaGraph}
 * policy-edge coloring (dim / draft opacity).
 */
export function buildSigmaDashEdgeSpecs(
  seed: ReactFlowGraphSeed,
  highlight: HighlightSets,
  selection: { type: string | null; id: string | null },
): SigmaDashEdgeSpec[] {
  const out: SigmaDashEdgeSpec[] = [];

  for (const e of seed.baseEdges) {
    if (e.type === "containment") continue;
    const src = e.source as string;
    const tgt = e.target as string;
    const eid = e.id;
    const pdata = e.data as PolicyEdgeData | undefined;
    const relation = pdata?.relation;
    if (!relation) continue;
    const isDraft = pdata?.isDraft ?? false;
    if (!policyEdgeUsesDashOverlay(relation, isDraft)) continue;

    const dim = highlight.edges !== null && !highlight.edges.has(eid);
    const style = edgeStyleFor(relation, isDraft, dim);
    const stroke =
      typeof style.stroke === "string" ? style.stroke : edgeVisualFor(relation.interaction_type).color;
    const opacity = typeof style.opacity === "number" ? style.opacity : 1;
    const dashRaw = isDraft ? "6 4" : edgeVisualFor(relation.interaction_type).strokeDasharray;
    const strokeDasharray = dashStringForSvg(dashRaw);

    out.push({
      id: eid,
      source: src,
      target: tgt,
      directed: relation.direction !== "undirected",
      stroke,
      strokeWidth: selection.type === "relation" && selection.id === eid ? 3.2 : 2.2,
      strokeDasharray,
      opacity,
      selected: selection.type === "relation" && selection.id === eid,
    });
  }

  return out;
}
