import { useSigma } from "@react-sigma/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import type { GraphIssueAnchorMaps } from "./graphRenderModel";
import { severityVisualFor } from "./issueVisuals";
import { buildSigmaIssueAnchorPlacements } from "./sigmaIssueAnchorPlacements";

export interface SigmaIssueAnchorsLayerProps {
  seed: ReactFlowGraphSeed;
  anchorMaps: GraphIssueAnchorMaps;
  /** Bumped when graph node coordinates change (e.g. drag) so placements re-read the graph. */
  graphSyncKey: number;
}

/**
 * Small severity-colored dots for issues anchored on entities/relations,
 * positioned with {@link Sigma.graphToViewport} so they track pan/zoom.
 * Uses live graphology positions so anchors stay aligned after Sigma drag.
 */
export function SigmaIssueAnchorsLayer({ seed, anchorMaps, graphSyncKey }: SigmaIssueAnchorsLayerProps) {
  const sigma = useSigma();
  const store = usePolicyGraphStore();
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

  const placements = useMemo(() => {
    void graphSyncKey;
    void renderTick;
    const graph = sigma.getGraph();
    const all = buildSigmaIssueAnchorPlacements(seed, anchorMaps, graph);
    // Entity issues show inside SigmaHtmlNodeCardsLayer (2/11/13 style).
    return all.filter((p) => !p.id.startsWith("sigma-ia-entity-"));
  }, [sigma, seed, anchorMaps, graphSyncKey, renderTick]);

  if (placements.length === 0) return null;

  return (
    <div
      className="pointer-events-none absolute inset-0 z-[25] overflow-hidden"
      aria-hidden="true"
    >
      {placements.map((dot) => {
        const p = sigma.graphToViewport({ x: dot.graphX, y: dot.graphY });
        const visual = severityVisualFor(dot.severity);
        return (
          <button
            key={dot.id}
            type="button"
            aria-label={`查看问题（${dot.count} 条锚点）`}
            title={dot.title}
            className="pointer-events-auto absolute flex h-3.5 min-w-3.5 cursor-pointer items-center justify-center rounded-full border-2 border-white px-0.5 text-[9px] font-bold text-white shadow-md"
            style={{
              left: p.x,
              top: p.y,
              transform: "translate(-50%, -50%)",
              backgroundColor: visual.color,
            }}
            onClick={(event) => {
              event.stopPropagation();
              store.getState().setSelection({ type: "issue", id: dot.primaryIssueId });
            }}
          >
            {dot.count > 1 ? dot.count : ""}
          </button>
        );
      })}
    </div>
  );
}
