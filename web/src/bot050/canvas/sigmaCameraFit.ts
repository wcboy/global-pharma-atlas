import type Graph from "graphology";
import type { Extent } from "sigma/types";
import type Sigma from "sigma";
import { graphExtent } from "sigma/utils";
import { LAYOUT_NODE_WIDTH, VIEWPORT_NODE_HEIGHT } from "./layout";

const PADDING_RATIO = 0.12;
const PADDING_MIN = 48;

/** Graph node x/y are card centers; extent must include full node rectangles. */
export const NODE_HULL_PAD_X = LAYOUT_NODE_WIDTH / 2;
export const NODE_HULL_PAD_Y = VIEWPORT_NODE_HEIGHT / 2;

/** Axis-aligned hull of all node centers expanded by half a policy card. */
export function graphExtentWithNodeHull(graph: Graph): { x: Extent; y: Extent } {
  const ext = graphExtent(graph);
  return {
    x: [ext.x[0] - NODE_HULL_PAD_X, ext.x[1] + NODE_HULL_PAD_X] as Extent,
    y: [ext.y[0] - NODE_HULL_PAD_Y, ext.y[1] + NODE_HULL_PAD_Y] as Extent,
  };
}

/**
 * Padded graph extent in **graph coordinates** for Sigma
 * {@link Sigma.setCustomBBox} so the default camera (`animatedReset`) leaves
 * margin around the furthest nodes (dagre pixel coordinates).
 */
export function paddedGraphBBoxForFit(graph: Graph): { x: Extent; y: Extent } {
  const hull = graphExtentWithNodeHull(graph);
  const [xmin, xmax] = hull.x;
  const [ymin, ymax] = hull.y;
  const gw = Math.max(xmax - xmin, 1e-6);
  const gh = Math.max(ymax - ymin, 1e-6);
  const padX = Math.max(gw * PADDING_RATIO, PADDING_MIN);
  const padY = Math.max(gh * PADDING_RATIO, PADDING_MIN);
  return {
    x: [xmin - padX, xmax + padX],
    y: [ymin - padY, ymax + padY],
  };
}

export interface FitSigmaCameraOptions {
  /** Camera animation duration in ms (Sigma `AnimateOptions`). */
  duration?: number;
}

/**
 * Fits the Sigma viewport to the full graph: clears any stale custom bbox,
 * applies a padded bbox from {@link paddedGraphBBoxForFit}, refreshes, then
 * runs the default framed-graph camera reset (center + unit ratio).
 *
 * Call after {@link useLoadGraph} has imported the graph and refreshed, e.g.
 * on the next animation frame so extents are indexed.
 */
export function fitSigmaCameraToGraph(
  sigma: Sigma,
  graph: Graph,
  options: FitSigmaCameraOptions = {},
): void {
  const duration = options.duration ?? 220;
  sigma.setCustomBBox(null);
  sigma.setCustomBBox(paddedGraphBBoxForFit(graph));
  sigma.refresh();
  void sigma.getCamera().animatedReset({ duration });
}
