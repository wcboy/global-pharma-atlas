import { useSigma } from "@react-sigma/core";
import type Graph from "graphology";
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { fitSigmaCameraToGraph, graphExtentWithNodeHull } from "./sigmaCameraFit";

const W = 132;
const H = 92;
const PAD = 4;

function clamp(n: number, lo: number, hi: number) {
  return Math.max(lo, Math.min(hi, n));
}

export interface SigmaMiniMapProps {
  graph: Graph;
}

/**
 * Lightweight overview + viewport indicator; click zooms to a window
 * around the mapped graph point, double-click restores padded full fit.
 */
export function SigmaMiniMap({ graph }: SigmaMiniMapProps) {
  const sigma = useSigma();
  const [renderTick, setTick] = useState(0);
  const bump = useCallback(() => setTick((t) => t + 1), []);
  const rootRef = useRef<HTMLDivElement>(null);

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
  }, [sigma, bump]);

  const bbox = useMemo(() => graphExtentWithNodeHull(graph), [graph]);
  const gw = Math.max(bbox.x[1] - bbox.x[0], 1e-6);
  const gh = Math.max(bbox.y[1] - bbox.y[0], 1e-6);
  const scale = Math.min((W - 2 * PAD) / gw, (H - 2 * PAD) / gh);

  const toMini = useCallback(
    (gx: number, gy: number) => ({
      x: PAD + (gx - bbox.x[0]) * scale,
      y: PAD + (gy - bbox.y[0]) * scale,
    }),
    [bbox, scale],
  );

  const viewRect = useMemo(() => {
    void renderTick;
    try {
      const vr = sigma.viewRectangle();
      const c1 = toMini(vr.x1, vr.y1);
      const c2 = toMini(vr.x2, vr.y2);
      const xs = [c1.x, c2.x];
      const ys = [c1.y, c2.y];
      return {
        x: Math.min(...xs),
        y: Math.min(...ys),
        width: Math.max(Math.abs(c2.x - c1.x), 2),
        height: Math.max(Math.abs(c2.y - c1.y), 2),
      };
    } catch {
      return null;
    }
  }, [sigma, toMini, renderTick]);

  const onMiniMapClick = (e: MouseEvent<HTMLDivElement>) => {
    e.stopPropagation();
    const el = rootRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    if (mx < PAD || my < PAD || mx > W - PAD || my > H - PAD) return;

    const gx = bbox.x[0] + (mx - PAD) / scale;
    const gy = bbox.y[0] + (my - PAD) / scale;

    const winW = gw * 0.38;
    const winH = gh * 0.38;
    const x1 = clamp(gx - winW / 2, bbox.x[0], bbox.x[1] - winW);
    const y1 = clamp(gy - winH / 2, bbox.y[0], bbox.y[1] - winH);
    sigma.setCustomBBox({
      x: [x1, x1 + winW],
      y: [y1, y1 + winH],
    });
    sigma.refresh();
    void sigma.getCamera().animatedReset({ duration: 220 });
  };

  const onDoubleClick = (e: MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    fitSigmaCameraToGraph(sigma, graph, { duration: 280 });
  };

  return (
    <div
      ref={rootRef}
      className="pointer-events-auto absolute bottom-2 left-2 z-[32] overflow-hidden rounded border border-black/15 bg-white/90 shadow-sm dark:border-white/15 dark:bg-zinc-900/90"
      style={{ width: W, height: H }}
      onClick={onMiniMapClick}
      onDoubleClick={onDoubleClick}
      title="单击缩放到该区域 · 双击恢复全图"
      role="presentation"
    >
      <svg width={W} height={H} className="block">
        {graph.edges().map((eid) => {
          try {
            const [s, t] = graph.extremities(eid);
            const x1 = graph.getNodeAttribute(s, "x") as number;
            const y1 = graph.getNodeAttribute(s, "y") as number;
            const x2 = graph.getNodeAttribute(t, "x") as number;
            const y2 = graph.getNodeAttribute(t, "y") as number;
            const p1 = toMini(x1, y1);
            const p2 = toMini(x2, y2);
            return (
              <line
                key={eid}
                x1={p1.x}
                y1={p1.y}
                x2={p2.x}
                y2={p2.y}
                stroke="rgba(100,116,139,0.35)"
                strokeWidth={0.55}
                className="pointer-events-none"
              />
            );
          } catch {
            return null;
          }
        })}
        {graph.nodes().map((id) => {
          const x = graph.getNodeAttribute(id, "x") as number;
          const y = graph.getNodeAttribute(id, "y") as number;
          const p = toMini(x, y);
          return (
            <circle
              key={id}
              cx={p.x}
              cy={p.y}
              r={1.6}
              className="pointer-events-none fill-sky-600/85 dark:fill-sky-400/85"
            />
          );
        })}
        {viewRect ? (
          <rect
            x={viewRect.x}
            y={viewRect.y}
            width={viewRect.width}
            height={viewRect.height}
            fill="none"
            stroke="rgb(14 165 233)"
            strokeWidth={1}
            className="pointer-events-none"
          />
        ) : null}
      </svg>
    </div>
  );
}
