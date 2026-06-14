import type Sigma from "sigma";
import { useEffect, useRef } from "react";

export type ContainmentPair = { child: string; parent: string };

/**
 * When containment gains children, briefly move new nodes from their
 * parent's position to layout targets (parity with `PolicyGraphCanvas`
 * spawn animation).
 */
export function useSigmaContainmentExpandMotion(
  sigma: Sigma,
  containmentPairs: readonly ContainmentPair[],
  activeSceneId: string | null,
) {
  const didInitRef = useRef(false);
  const prevChildSetRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    didInitRef.current = false;
    prevChildSetRef.current = new Set();
  }, [activeSceneId]);

  useEffect(() => {
    const g = sigma.getGraph();
    if (!g || g.order === 0) return;

    const nextChildSet = new Set(containmentPairs.map((p) => p.child));
    if (!didInitRef.current) {
      didInitRef.current = true;
      prevChildSetRef.current = nextChildSet;
      return;
    }

    const prev = prevChildSetRef.current;
    const added = [...nextChildSet].filter((id) => !prev.has(id));
    prevChildSetRef.current = nextChildSet;
    if (added.length === 0) return;

    const childToParent = new Map(containmentPairs.map((p) => [p.child, p.parent]));
    const targets = new Map<string, { x: number; y: number }>();
    const sources = new Map<string, { x: number; y: number }>();

    for (const childId of added) {
      const parentId = childToParent.get(childId);
      if (!parentId || !g.hasNode(childId) || !g.hasNode(parentId)) continue;
      targets.set(childId, {
        x: g.getNodeAttribute(childId, "x") as number,
        y: g.getNodeAttribute(childId, "y") as number,
      });
      sources.set(childId, {
        x: g.getNodeAttribute(parentId, "x") as number,
        y: g.getNodeAttribute(parentId, "y") as number,
      });
      const src = sources.get(childId)!;
      g.setNodeAttribute(childId, "x", src.x);
      g.setNodeAttribute(childId, "y", src.y);
    }
    sigma.refresh();

    const duration = 320;
    const start = performance.now();
    let raf = 0;
    const easeOut = (t: number) => 1 - (1 - t) ** 3;

    const tick = (now: number) => {
      const g2 = sigma.getGraph();
      const t = Math.min(1, (now - start) / duration);
      const e = easeOut(t);
      for (const childId of added) {
        const tg = targets.get(childId);
        const src = sources.get(childId);
        if (!tg || !src || !g2.hasNode(childId)) continue;
        g2.setNodeAttribute(childId, "x", src.x + (tg.x - src.x) * e);
        g2.setNodeAttribute(childId, "y", src.y + (tg.y - src.y) * e);
      }
      sigma.refresh();
      if (t < 1) raf = requestAnimationFrame(tick);
    };

    raf = requestAnimationFrame(() => requestAnimationFrame(tick));
    return () => cancelAnimationFrame(raf);
  }, [sigma, containmentPairs]);
}
