import type { CanvasEngineId } from "./graphRenderModel";

/**
 * Reads `import.meta.env.VITE_CANVAS_ENGINE` (`xyflow` | `sigma`).
 * When unset, defaults to `sigma` (WebGL). Unknown / empty values fall back to `xyflow`.
 */
export function normalizeCanvasEngine(
  raw: string | undefined,
): CanvasEngineId {
  const v = (raw ?? "sigma").trim().toLowerCase();
  if (v === "sigma") return "sigma";
  return "xyflow";
}

export function getCanvasEngine(): CanvasEngineId {
  return normalizeCanvasEngine(import.meta.env.VITE_CANVAS_ENGINE);
}
