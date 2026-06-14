/**
 * Kernel density estimation for the relation-density heatmap layer.
 *
 * Pure functions only — the Sigma-bound DOM rendering lives in
 * SigmaDensityHeatmapLayer.tsx. Splitting the math out lets us unit-test
 * the KDE accumulator + viridis ramp without spinning up jsdom + WebGL.
 */

export interface DensityPoint {
  x: number;
  y: number;
  weight: number;
}

export interface DensityGrid {
  cols: number;
  rows: number;
  cell: number;
  grid: Float32Array;
  max: number;
}

export interface ComputeDensityGridOptions {
  width: number;
  height: number;
  /** Pixel size of a single KDE cell. Smaller = smoother, slower. */
  cell?: number;
  /** Bandwidth override. If omitted, falls back to sqrt(area/N) * 1.5. */
  bandwidth?: number;
  /** Cells whose Gaussian contribution sum is below this threshold (relative to max) are zeroed. */
  noiseFloor?: number;
}

const DEFAULT_CELL = 16;
const DEFAULT_NOISE_FLOOR = 0.05;

export function defaultBandwidth(
  width: number,
  height: number,
  pointCount: number,
): number {
  if (pointCount <= 0) return 1;
  const area = Math.max(1, width * height);
  return Math.sqrt(area / pointCount) * 1.5;
}

/**
 * Gaussian KDE on a regular grid. Returns the raw accumulator + max so
 * the renderer can normalize to [0, 1] and the noise floor is applied on
 * the relative scale.
 */
export function computeDensityGrid(
  points: readonly DensityPoint[],
  opts: ComputeDensityGridOptions,
): DensityGrid {
  const cell = opts.cell ?? DEFAULT_CELL;
  const noise = opts.noiseFloor ?? DEFAULT_NOISE_FLOOR;
  const width = Math.max(1, opts.width);
  const height = Math.max(1, opts.height);
  const cols = Math.max(1, Math.ceil(width / cell));
  const rows = Math.max(1, Math.ceil(height / cell));
  const grid = new Float32Array(cols * rows);

  if (points.length === 0) {
    return { cols, rows, cell, grid, max: 0 };
  }

  const bw = opts.bandwidth ?? defaultBandwidth(width, height, points.length);
  const twoBwSq = 2 * bw * bw;
  // Truncate Gaussian at 3σ — contributions beyond that are < 1.2% of peak.
  const cutoff = bw * 3;
  const cutoffSq = cutoff * cutoff;

  let max = 0;
  for (let r = 0; r < rows; r += 1) {
    const cy = r * cell + cell / 2;
    for (let c = 0; c < cols; c += 1) {
      const cx = c * cell + cell / 2;
      let sum = 0;
      for (const p of points) {
        if (p.weight <= 0) continue;
        const dx = p.x - cx;
        const dy = p.y - cy;
        const d2 = dx * dx + dy * dy;
        if (d2 > cutoffSq) continue;
        sum += p.weight * Math.exp(-d2 / twoBwSq);
      }
      grid[r * cols + c] = sum;
      if (sum > max) max = sum;
    }
  }

  if (max > 0 && noise > 0) {
    const floor = max * noise;
    for (let i = 0; i < grid.length; i += 1) {
      if (grid[i] < floor) grid[i] = 0;
    }
  }

  return { cols, rows, cell, grid, max };
}

/**
 * 8-stop viridis ramp (Bands at 0, 0.125, ..., 1.0). Linear interpolation
 * between adjacent stops; clamped outside [0, 1].
 */
const VIRIDIS_STOPS: readonly (readonly [number, number, number])[] = [
  [68, 1, 84],
  [72, 36, 117],
  [64, 67, 135],
  [52, 94, 141],
  [41, 120, 142],
  [32, 144, 140],
  [34, 167, 132],
  [253, 231, 36],
];

export function viridisColor(t: number): { r: number; g: number; b: number } {
  const clamped = Math.min(1, Math.max(0, t));
  if (clamped === 0) return { r: VIRIDIS_STOPS[0][0], g: VIRIDIS_STOPS[0][1], b: VIRIDIS_STOPS[0][2] };
  if (clamped === 1) {
    const last = VIRIDIS_STOPS[VIRIDIS_STOPS.length - 1];
    return { r: last[0], g: last[1], b: last[2] };
  }
  const seg = (VIRIDIS_STOPS.length - 1) * clamped;
  const idx = Math.floor(seg);
  const frac = seg - idx;
  const a = VIRIDIS_STOPS[idx];
  const b = VIRIDIS_STOPS[Math.min(idx + 1, VIRIDIS_STOPS.length - 1)];
  return {
    r: Math.round(a[0] + (b[0] - a[0]) * frac),
    g: Math.round(a[1] + (b[1] - a[1]) * frac),
    b: Math.round(a[2] + (b[2] - a[2]) * frac),
  };
}

export interface DrawDensityHeatmapOptions {
  /** Global alpha multiplier applied to every cell (default 0.55). */
  alpha?: number;
}

export function drawDensityHeatmap(
  ctx: CanvasRenderingContext2D,
  density: DensityGrid,
  opts: DrawDensityHeatmapOptions = {},
): void {
  const { grid, cols, rows, cell, max } = density;
  if (max <= 0) return;
  const alpha = opts.alpha ?? 0.55;
  const prev = ctx.globalAlpha;
  ctx.globalAlpha = alpha;
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      const v = grid[r * cols + c];
      if (v <= 0) continue;
      const t = v / max;
      const { r: cr, g, b } = viridisColor(t);
      ctx.fillStyle = `rgb(${cr},${g},${b})`;
      ctx.fillRect(c * cell, r * cell, cell, cell);
    }
  }
  ctx.globalAlpha = prev;
}
