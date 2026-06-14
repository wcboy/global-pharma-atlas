import { useSigma } from "@react-sigma/core";
import { useViewport, type Node } from "@xyflow/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import { topLeftFromNodeGraphCenter } from "./nodeGraphGeometry";
import {
  buildParentSectorSpecs,
  sectorPathFromProjector,
  type ParentSectorNode,
} from "./parentSectorGeometry";
import type { PolicyNodeData } from "./types";

export interface ReactFlowParentSectorLayerProps {
  enabled: boolean;
  nodes: readonly Node<PolicyNodeData>[];
  containmentPairs: readonly { parent: string; child: string }[];
  center: { x: number; y: number } | null;
}

export function ReactFlowParentSectorLayer({
  enabled,
  nodes,
  containmentPairs,
  center,
}: ReactFlowParentSectorLayerProps) {
  const viewport = useViewport();
  const specs = useMemo(
    () => (enabled ? buildParentSectorSpecs(nodes, containmentPairs, center) : []),
    [enabled, nodes, containmentPairs, center],
  );

  if (specs.length === 0) return null;

  const project = (point: { x: number; y: number }) => ({
    x: point.x * viewport.zoom + viewport.x,
    y: point.y * viewport.zoom + viewport.y,
  });

  return (
    <svg
      data-testid="parent-sector-layer"
      className="pointer-events-none absolute inset-0 z-[1] h-full w-full overflow-hidden"
      aria-hidden="true"
    >
      {specs.map((spec) => (
        <path
          key={spec.parentId}
          d={sectorPathFromProjector(spec, project)}
          fill={spec.fill}
          stroke={spec.fill}
          strokeWidth={1}
          className="pointer-events-none"
        />
      ))}
    </svg>
  );
}

export interface SigmaParentSectorLayerProps {
  enabled: boolean;
  seed: ReactFlowGraphSeed;
  containmentPairs: readonly { parent: string; child: string }[];
  graphSyncKey: number;
  center: { x: number; y: number } | null;
}

export function SigmaParentSectorLayer({
  enabled,
  seed,
  containmentPairs,
  graphSyncKey,
  center,
}: SigmaParentSectorLayerProps) {
  const sigma = useSigma();
  const [renderTick, setTick] = useState(0);
  const bump = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    const cam = sigma.getCamera();
    const onChange = () => bump();
    cam.on("updated", onChange);
    sigma.on("resize", onChange);
    sigma.on("afterRender", onChange);
    onChange();
    return () => {
      cam.off("updated", onChange);
      sigma.off("resize", onChange);
      sigma.off("afterRender", onChange);
    };
  }, [sigma, bump, seed, graphSyncKey]);

  const specs = useMemo(() => {
    if (!enabled) return [];
    void graphSyncKey;
    void renderTick;
    const graph = sigma.getGraph();
    const liveNodes: ParentSectorNode[] = seed.mergedNodes.map((node) => {
      if (!graph.hasNode(node.id)) return node;
      return {
        id: node.id,
        data: node.data,
        position: topLeftFromNodeGraphCenter({
          x: graph.getNodeAttribute(node.id, "x") as number,
          y: graph.getNodeAttribute(node.id, "y") as number,
        }),
      };
    });
    return buildParentSectorSpecs(liveNodes, containmentPairs, center);
  }, [enabled, sigma, seed, containmentPairs, center, graphSyncKey, renderTick]);

  if (specs.length === 0) return null;

  return (
    <svg
      data-testid="sigma-parent-sector-layer"
      className="pointer-events-none absolute inset-0 z-[5] h-full w-full overflow-hidden"
      aria-hidden="true"
    >
      {specs.map((spec) => (
        <path
          key={spec.parentId}
          d={sectorPathFromProjector(spec, (point) => sigma.graphToViewport(point))}
          fill={spec.fill}
          stroke={spec.fill}
          strokeWidth={1}
          className="pointer-events-none"
        />
      ))}
    </svg>
  );
}
