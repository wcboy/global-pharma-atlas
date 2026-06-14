import type Sigma from "sigma";
import type { GroupOverlayBounds } from "./types";

/**
 * Maps a group rectangle in **graph coordinates** to a pixel box in the
 * Sigma container viewport (handles pan/zoom via {@link Sigma.graphToViewport}).
 */
export function overlayBoundsToViewportBox(
  sigma: Sigma,
  overlay: GroupOverlayBounds,
): { left: number; top: number; width: number; height: number } {
  const { x, y, width, height } = overlay;
  const corners = [
    sigma.graphToViewport({ x, y }),
    sigma.graphToViewport({ x: x + width, y }),
    sigma.graphToViewport({ x: x + width, y: y + height }),
    sigma.graphToViewport({ x, y: y + height }),
  ];
  const xs = corners.map((c) => c.x);
  const ys = corners.map((c) => c.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  return {
    left: minX,
    top: minY,
    width: Math.max(maxX - minX, 1),
    height: Math.max(maxY - minY, 1),
  };
}
