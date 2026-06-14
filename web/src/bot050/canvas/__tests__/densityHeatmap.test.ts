import { describe, expect, it } from "vitest";
import {
  computeDensityGrid,
  defaultBandwidth,
  viridisColor,
  type DensityPoint,
} from "../densityHeatmap";

describe("defaultBandwidth", () => {
  it("scales as sqrt(area / n) * 1.5", () => {
    expect(defaultBandwidth(100, 100, 4)).toBeCloseTo(Math.sqrt(2500) * 1.5);
  });
  it("returns 1 for zero points (avoid div-by-zero)", () => {
    expect(defaultBandwidth(100, 100, 0)).toBe(1);
  });
});

describe("computeDensityGrid", () => {
  it("returns zero-max empty grid for no points", () => {
    const d = computeDensityGrid([], { width: 100, height: 100, cell: 10 });
    expect(d.cols).toBe(10);
    expect(d.rows).toBe(10);
    expect(d.max).toBe(0);
    expect(d.grid.every((v) => v === 0)).toBe(true);
  });

  it("peak intensity is at the single point and decreases with distance", () => {
    const points: DensityPoint[] = [{ x: 50, y: 50, weight: 1 }];
    const d = computeDensityGrid(points, {
      width: 100,
      height: 100,
      cell: 10,
      bandwidth: 20,
      noiseFloor: 0,
    });
    const idxAt = (col: number, row: number) => row * d.cols + col;
    const center = d.grid[idxAt(5, 5)];
    const corner = d.grid[idxAt(0, 0)];
    expect(center).toBeGreaterThan(corner);
    expect(d.max).toBeGreaterThan(0);
  });

  it("sums weighted contributions from two points (linearity)", () => {
    const a = computeDensityGrid([{ x: 30, y: 30, weight: 2 }], {
      width: 80,
      height: 80,
      cell: 10,
      bandwidth: 25,
      noiseFloor: 0,
    });
    const b = computeDensityGrid([{ x: 60, y: 60, weight: 3 }], {
      width: 80,
      height: 80,
      cell: 10,
      bandwidth: 25,
      noiseFloor: 0,
    });
    const both = computeDensityGrid(
      [
        { x: 30, y: 30, weight: 2 },
        { x: 60, y: 60, weight: 3 },
      ],
      { width: 80, height: 80, cell: 10, bandwidth: 25, noiseFloor: 0 },
    );
    for (let i = 0; i < both.grid.length; i += 1) {
      expect(both.grid[i]).toBeCloseTo(a.grid[i] + b.grid[i], 4);
    }
  });

  it("noise floor zeros cells below threshold of max", () => {
    const points: DensityPoint[] = [{ x: 50, y: 50, weight: 1 }];
    const d = computeDensityGrid(points, {
      width: 200,
      height: 200,
      cell: 20,
      bandwidth: 25,
      noiseFloor: 0.2,
    });
    const floor = d.max * 0.2;
    for (let i = 0; i < d.grid.length; i += 1) {
      const v = d.grid[i];
      // either it's zeroed, or it's at least at the floor
      expect(v === 0 || v >= floor).toBe(true);
    }
  });

  it("ignores zero-weight points", () => {
    const points: DensityPoint[] = [
      { x: 50, y: 50, weight: 0 },
      { x: 80, y: 80, weight: 0 },
    ];
    const d = computeDensityGrid(points, {
      width: 100,
      height: 100,
      cell: 10,
      bandwidth: 20,
    });
    expect(d.max).toBe(0);
  });

  it("cutoff at 3σ skips far points (perf optimization, still monotonic)", () => {
    const close = computeDensityGrid([{ x: 50, y: 50, weight: 1 }], {
      width: 100,
      height: 100,
      cell: 10,
      bandwidth: 5,
      noiseFloor: 0,
    });
    expect(close.max).toBeGreaterThan(0);
    // Cells far from the only point (at corners) must be 0 under 3σ cutoff
    const corner = close.grid[0];
    expect(corner).toBe(0);
  });
});

describe("viridisColor", () => {
  it("returns the first stop at t=0", () => {
    expect(viridisColor(0)).toEqual({ r: 68, g: 1, b: 84 });
  });
  it("returns the last stop at t=1", () => {
    expect(viridisColor(1)).toEqual({ r: 253, g: 231, b: 36 });
  });
  it("interpolates between stops", () => {
    const mid = viridisColor(0.5);
    // Halfway through 8 stops sits between idx 3 and 4 (52→41, 94→120, 141→142)
    // Specifically at t=0.5, seg = 3.5 → idx=3, frac=0.5 → interpolation midpoint
    expect(mid.r).toBeGreaterThanOrEqual(41);
    expect(mid.r).toBeLessThanOrEqual(52);
    expect(mid.g).toBeGreaterThanOrEqual(94);
    expect(mid.g).toBeLessThanOrEqual(120);
  });
  it("clamps t outside [0, 1]", () => {
    expect(viridisColor(-1)).toEqual({ r: 68, g: 1, b: 84 });
    expect(viridisColor(2)).toEqual({ r: 253, g: 231, b: 36 });
  });
});
