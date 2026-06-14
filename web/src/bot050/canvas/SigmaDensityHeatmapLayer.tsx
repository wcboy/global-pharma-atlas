import { useSigma } from "@react-sigma/core";
import { useEffect, useMemo, useRef } from "react";
import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import {
  computeDensityGrid,
  drawDensityHeatmap,
  type DensityPoint,
} from "./densityHeatmap";
import { relationDegreeByNode } from "./layout";

export interface SigmaDensityHeatmapLayerProps {
  enabled: boolean;
  seed: ReactFlowGraphSeed;
  /** Bumped when graph node coordinates change (e.g. drag) so KDE re-reads positions. */
  graphSyncKey: number;
}

/**
 * Overlays a viridis-tinted Gaussian KDE heatmap on top of the Sigma
 * WebGL canvas. Each node contributes weight = relation degree from
 * {@link ReactFlowGraphSeed.degreeByNode}; the kernel bandwidth is
 * 1.5x the average node spacing in viewport pixels.
 *
 * Tracks pan/zoom/resize and the same `graphSyncKey` Sigma layers use,
 * so the heatmap stays glued to the underlying graph after camera moves
 * and after node drags.
 */
export function SigmaDensityHeatmapLayer({
  enabled,
  seed,
  graphSyncKey,
}: SigmaDensityHeatmapLayerProps) {
  const sigma = useSigma();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const degreeByNode = useMemo(
    () =>
      relationDegreeByNode(
        seed.mergedNodes.map((n) => n.id),
        seed.baseEdges,
      ),
    [seed.mergedNodes, seed.baseEdges],
  );

  useEffect(() => {
    if (!enabled) return;
    const canvas = canvasRef.current;
    if (!canvas) return;

    function draw() {
      const c = canvasRef.current;
      if (!c) return;
      const ctx = c.getContext("2d");
      if (!ctx) return;

      const container = sigma.getContainer();
      const rect = container.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      c.width = Math.max(1, Math.round(rect.width * dpr));
      c.height = Math.max(1, Math.round(rect.height * dpr));
      c.style.width = `${rect.width}px`;
      c.style.height = `${rect.height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, rect.width, rect.height);

      const graph = sigma.getGraph();
      const points: DensityPoint[] = [];
      for (const nodeId of graph.nodes()) {
        const weight = degreeByNode.get(nodeId) ?? 0;
        if (weight <= 0) continue;
        const x = graph.getNodeAttribute(nodeId, "x");
        const y = graph.getNodeAttribute(nodeId, "y");
        if (typeof x !== "number" || typeof y !== "number") continue;
        const vp = sigma.graphToViewport({ x, y });
        points.push({ x: vp.x, y: vp.y, weight });
      }

      const density = computeDensityGrid(points, {
        width: rect.width,
        height: rect.height,
      });
      drawDensityHeatmap(ctx, density);
    }

    const cam = sigma.getCamera();
    cam.on("updated", draw);
    sigma.on("resize", draw);
    sigma.on("afterRender", draw);
    draw();
    return () => {
      cam.off("updated", draw);
      sigma.off("resize", draw);
      sigma.off("afterRender", draw);
    };
  }, [enabled, sigma, graphSyncKey, degreeByNode]);

  if (!enabled) return null;
  return (
    <canvas
      ref={canvasRef}
      data-testid="sigma-density-heatmap"
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-[15]"
    />
  );
}
