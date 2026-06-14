import { MarkerType, type EdgeMarker } from "@xyflow/react";
import type { CSSProperties } from "react";

import type { Relation } from "../store";
import { edgeVisualFor } from "./visuals";

export function edgeStyleFor(
  relation: Relation,
  isDraft = false,
  isDimmed = false,
): CSSProperties {
  const visual = edgeVisualFor(relation.interaction_type);
  // Drafts always render dashed regardless of the interaction-type's
  // own dasharray. We override with a thicker dash + lower opacity so
  // they read clearly even on the busiest interaction styles.
  const strokeDasharray = isDraft ? "6 4" : visual.strokeDasharray;
  let opacity = 1;
  if (isDraft) opacity = 0.7;
  if (isDimmed) opacity = 0.15;
  return {
    stroke: visual.color,
    strokeWidth: 2,
    strokeDasharray,
    opacity,
  };
}

export function edgeMarkerFor(relation: Relation): EdgeMarker | undefined {
  if (relation.direction === "undirected") return undefined;

  return {
    type: MarkerType.ArrowClosed,
    color: edgeVisualFor(relation.interaction_type).color,
  };
}
