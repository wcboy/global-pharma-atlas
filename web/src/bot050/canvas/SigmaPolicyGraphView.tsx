import "@react-sigma/core/lib/style.css";
import {
  ControlsContainer,
  SigmaContainer,
  useLoadGraph,
  useSigma,
  ZoomControl,
} from "@react-sigma/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import Graph, { MultiDirectedGraph } from "graphology";
import type { Settings } from "sigma/settings";
import { buildReactFlowSeedFromRenderModel } from "./buildReactFlowSeedFromRenderModel";
import { MINIMAP_MAX_GRAPH_ELEMENTS } from "./canvasConstants";
import { computeHighlightSets } from "./highlight";
import { seedToSigmaGraph } from "./seedToSigmaGraph";
import { buildSigmaDashEdgeSpecs } from "./sigmaDashOverlay";
import { fitSigmaCameraToGraph } from "./sigmaCameraFit";
import { SigmaParentSectorLayer } from "./ParentSectorLayer";
import { parentSectorCenterFromNodes } from "./parentSectorGeometry";
import { SigmaDashedEdgesLayer } from "./SigmaDashedEdgesLayer";
import { SigmaDensityHeatmapLayer } from "./SigmaDensityHeatmapLayer";
import { SigmaHtmlNodeCardsLayer } from "./SigmaHtmlNodeCardsLayer";
import { SigmaIssueAnchorsLayer } from "./SigmaIssueAnchorsLayer";
import { SigmaMiniMap } from "./SigmaMiniMap";
import { usePolicyGraphRenderModel } from "./usePolicyGraphRenderModel";
import { useSigmaContainmentExpandMotion } from "./useSigmaContainmentExpandMotion";
import { useSigmaGraphInteractions } from "./useSigmaGraphInteractions";

const SIGMA_SETTINGS: Partial<Settings> = {
  enableEdgeEvents: true,
  /** Keeps WebGL hit discs in graph space so they shrink with zoom (avoids huge fixed-px circles). */
  itemSizesReference: "positions",
};

function SigmaGraphController({
  graph,
  activeSceneId,
  containmentPairs,
  onGraphPositionsMutated,
}: {
  graph: Graph;
  activeSceneId: string | null;
  containmentPairs: readonly { child: string; parent: string }[];
  onGraphPositionsMutated?: () => void;
}) {
  const loadGraph = useLoadGraph();
  const sigma = useSigma();

  useEffect(() => {
    loadGraph(graph, true);
    const id = requestAnimationFrame(() => {
      fitSigmaCameraToGraph(sigma, graph, { duration: 0 });
    });
    return () => cancelAnimationFrame(id);
  }, [graph, loadGraph, sigma]);

  useSigmaContainmentExpandMotion(sigma, containmentPairs, activeSceneId);
  useSigmaGraphInteractions(activeSceneId, { onGraphPositionsMutated });

  return null;
}

/**
 * WebGL policy graph (Sigma) driven by the same pipeline as React Flow:
 * {@link usePolicyGraphRenderModel} → {@link buildReactFlowSeedFromRenderModel}
 * → {@link seedToSigmaGraph}. Pan/zoom, picking, Slice-I dimming, node drag→
 * {@link savePositions}, Delete/Backspace (see `useSigmaGraphInteractions`).
 */
export function SigmaPolicyGraphView({ densityEnabled = false }: { densityEnabled?: boolean } = {}) {
  const model = usePolicyGraphRenderModel();
  const {
    activeSceneId,
    displayGraph,
    selection,
    groups,
    layoutNonce,
    anchorMaps,
  } = model;
  const { entities, relations, containmentEdges: containmentPairs } = displayGraph;

  const showMiniMap =
    entities.length + relations.length + containmentPairs.length <= MINIMAP_MAX_GRAPH_ELEMENTS;
  const [graphSyncKey, setGraphSyncKey] = useState(0);
  const bumpGraphSync = useCallback(() => setGraphSyncKey((k) => k + 1), []);

  const seed = useMemo(
    () => buildReactFlowSeedFromRenderModel(model),
    // Match PolicyGraphCanvas layout effect: topology + layoutNonce only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [activeSceneId, entities, relations, containmentPairs, layoutNonce, model.layoutStrategy],
  );

  const highlight = useMemo(
    () => computeHighlightSets(selection, relations, groups, model.issues),
    [selection, relations, groups, model.issues],
  );

  const graph = useMemo(() => {
    if (!seed) return null;
    return seedToSigmaGraph(seed, highlight);
  }, [seed, highlight]);

  const sectorCenter = useMemo(
    () => (model.layoutStrategy === "circle" && seed ? parentSectorCenterFromNodes(seed.mergedNodes) : null),
    [model.layoutStrategy, seed],
  );

  const dashEdgeSpecs = useMemo(() => {
    if (!seed) return [];
    return buildSigmaDashEdgeSpecs(seed, highlight, selection);
  }, [seed, highlight, selection]);

  if (!activeSceneId || entities.length === 0 || !seed || !graph) {
    return (
      <div className="flex h-full w-full items-center justify-center text-xs opacity-60">
        Select or create a scene with relations to render the policy graph.
      </div>
    );
  }

  return (
    <div className="relative h-full w-full overflow-hidden" data-testid="sigma-policy-graph">
      <SigmaContainer
        key={activeSceneId}
        /** Default Sigma graph is simple `Graph()`; `import()` would drop parallel edges. */
        graph={MultiDirectedGraph}
        className="relative !size-full overflow-hidden !bg-black/5 dark:!bg-white/5"
        settings={SIGMA_SETTINGS}
        aria-label="Policy graph (Sigma.js WebGL)"
      >
        <SigmaGraphController
          graph={graph}
          activeSceneId={activeSceneId}
          containmentPairs={containmentPairs}
          onGraphPositionsMutated={bumpGraphSync}
        />
        <SigmaParentSectorLayer
          enabled={model.layoutStrategy === "circle"}
          seed={seed}
          containmentPairs={containmentPairs}
          graphSyncKey={graphSyncKey}
          center={sectorCenter}
        />
        <SigmaDashedEdgesLayer specs={dashEdgeSpecs} />
        <SigmaDensityHeatmapLayer enabled={densityEnabled} seed={seed} graphSyncKey={graphSyncKey} />
        <SigmaHtmlNodeCardsLayer seed={seed} graphSyncKey={graphSyncKey} highlightSets={highlight} />
        <SigmaIssueAnchorsLayer seed={seed} anchorMaps={anchorMaps} graphSyncKey={graphSyncKey} />
        <ControlsContainer position="bottom-right">
          <ZoomControl />
        </ControlsContainer>
        {showMiniMap ? <SigmaMiniMap graph={graph} /> : null}
      </SigmaContainer>
      <p
        className={[
          "pointer-events-none absolute bottom-[4.5rem] text-[10px] text-zinc-500",
          showMiniMap ? "left-[148px]" : "left-2",
        ].join(" ")}
      >
        Sigma — drag nodes to reposition (saved per scene); dashed relations use SVG overlay; MiniMap when graph is
        small
      </p>
    </div>
  );
}
