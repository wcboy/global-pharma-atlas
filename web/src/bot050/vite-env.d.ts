/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Main policy graph renderer: `xyflow` (default) or `sigma` (placeholder until parity). */
  /** `sigma` (default) | `xyflow` — see `getCanvasEngine` / `canvasEngine.ts`. */
  readonly VITE_CANVAS_ENGINE?: string;
  /** Default BOT050 API base URL (used before session is saved). */
  readonly VITE_BOT050_API_URL?: string;
  /** GitHub Pages subpath, e.g. `/BOT050/` (set in CI only). */
  readonly VITE_PAGES_BASE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
