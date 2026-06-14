import { BaseEdge, getBezierPath, type EdgeProps } from "@xyflow/react";
import { memo } from "react";

/**
 * Slice K — visual nesting link from a parent entity to one of its
 * children when the parent is expanded. Pure decoration: dashed,
 * non-selectable, no marker. Lower z-order than policy edges so policy
 * relations stay on top.
 */
function ContainmentEdgeInner(props: EdgeProps) {
  const [edgePath] = getBezierPath(props);
  return (
    <BaseEdge
      path={edgePath}
      style={{
        stroke: "#94a3b8",
        strokeWidth: 1.25,
        strokeDasharray: "4 3",
        opacity: 0.7,
      }}
    />
  );
}

export const ContainmentEdge = memo(ContainmentEdgeInner);
