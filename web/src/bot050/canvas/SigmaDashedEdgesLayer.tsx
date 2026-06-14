import { useSigma } from "@react-sigma/core";
import { useCallback, useEffect, useState } from "react";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { SigmaDashEdgeSpec } from "./sigmaDashOverlay";

export interface SigmaDashedEdgesLayerProps {
  specs: readonly SigmaDashEdgeSpec[];
}

function markerDomId(edgeId: string): string {
  return `bot050-dash-arr-${edgeId.replace(/[^a-zA-Z0-9_-]/g, "_")}`;
}

/**
 * SVG dashed policy edges (draft + interaction dash styles) above the
 * WebGL canvas, aligned with pan/zoom. Solid policy edges stay in Sigma.
 */
export function SigmaDashedEdgesLayer({ specs }: SigmaDashedEdgesLayerProps) {
  const sigma = useSigma();
  const store = usePolicyGraphStore();
  const [, setTick] = useState(0);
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
  }, [sigma, bump, specs]);

  if (specs.length === 0) return null;

  const graph = sigma.getGraph();
  const segments: {
    spec: SigmaDashEdgeSpec;
    x1: number;
    y1: number;
    x2: number;
    y2: number;
  }[] = [];

  for (const spec of specs) {
    if (!graph.hasNode(spec.source) || !graph.hasNode(spec.target)) continue;
    const sx = graph.getNodeAttribute(spec.source, "x") as number;
    const sy = graph.getNodeAttribute(spec.source, "y") as number;
    const tx = graph.getNodeAttribute(spec.target, "x") as number;
    const ty = graph.getNodeAttribute(spec.target, "y") as number;
    if (![sx, sy, tx, ty].every(Number.isFinite)) continue;
    const p1 = sigma.graphToViewport({ x: sx, y: sy });
    const p2 = sigma.graphToViewport({ x: tx, y: ty });
    if (![p1.x, p1.y, p2.x, p2.y].every(Number.isFinite)) continue;
    segments.push({ spec, x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y });
  }

  return (
    <svg
      className="pointer-events-none absolute inset-0 z-[8] h-full w-full overflow-hidden"
      aria-hidden
    >
      <defs>
        {specs
          .filter((s) => s.directed)
          .map((s) => (
            <marker
              key={`mk-${s.id}`}
              id={markerDomId(s.id)}
              markerWidth="9"
              markerHeight="9"
              refX="8"
              refY="4.5"
              orient="auto"
              markerUnits="userSpaceOnUse"
            >
              <path d="M0,0 L9,4.5 L0,9 z" fill={s.stroke} fillOpacity={s.opacity} />
            </marker>
          ))}
      </defs>
      {segments.map(({ spec, x1, y1, x2, y2 }) => (
        <line
          key={spec.id}
          x1={x1}
          y1={y1}
          x2={x2}
          y2={y2}
          stroke={spec.stroke}
          strokeOpacity={spec.opacity}
          strokeWidth={spec.strokeWidth}
          strokeDasharray={spec.strokeDasharray}
          strokeLinecap="round"
          markerEnd={spec.directed ? `url(#${markerDomId(spec.id)})` : undefined}
          className="pointer-events-none"
        />
      ))}
      {segments.map(({ spec, x1, y1, x2, y2 }) => (
        <line
          key={`${spec.id}-hit`}
          x1={x1}
          y1={y1}
          x2={x2}
          y2={y2}
          stroke="transparent"
          strokeWidth={14}
          className="pointer-events-auto cursor-pointer"
          onClick={(e) => {
            e.stopPropagation();
            store.getState().setSelection({ type: "relation", id: spec.id });
          }}
        />
      ))}
    </svg>
  );
}
