interface PriceCurvePoint {
  year: number;
  price: number;
  record_count?: number;
}

type PriceCurveCoord = [number, number, number];

const SAMPLES_PER_YEAR = 4;

export function buildSmoothPriceCurveCoords(
  points: PriceCurvePoint[],
  rankIdx: number,
  yearRange: [number, number],
): PriceCurveCoord[] {
  const [yrLo, yrHi] = yearRange;
  const sorted = points
    .filter(p => p.year >= yrLo && p.year <= yrHi)
    .sort((a, b) => a.year - b.year);

  if (sorted.length === 0) return [];

  const unique = sorted.reduce<PriceCurvePoint[]>((acc, point) => {
    const previous = acc.at(-1);
    if (previous && previous.year === point.year) {
      previous.price = point.price;
    } else {
      acc.push({ year: point.year, price: point.price });
    }
    return acc;
  }, []);

  if (unique.length < 2) {
    return unique.map(p => [p.year, rankIdx, p.price]);
  }

  const years = unique.map(p => p.year);
  const prices = unique.map(p => p.price);
  const tangents = computeMonotoneTangents(years, prices);
  const coords: PriceCurveCoord[] = [];

  for (let i = 0; i < unique.length - 1; i++) {
    const x0 = years[i];
    const x1 = years[i + 1];
    const h = x1 - x0;
    if (h <= 0) continue;

    const steps = Math.max(2, Math.ceil(h * SAMPLES_PER_YEAR));
    for (let step = 0; step <= steps; step++) {
      if (coords.length > 0 && step === 0) continue;
      const t = step / steps;
      const year = x0 + h * t;
      const price = interpolateHermite(prices[i], prices[i + 1], tangents[i], tangents[i + 1], h, t);
      coords.push([year, rankIdx, price]);
    }
  }

  return coords;
}

function computeMonotoneTangents(xs: number[], ys: number[]): number[] {
  const n = xs.length;
  const slopes = new Array<number>(n - 1);
  for (let i = 0; i < n - 1; i++) {
    slopes[i] = (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]);
  }

  const tangents = new Array<number>(n);
  tangents[0] = slopes[0];
  tangents[n - 1] = slopes[n - 2];
  for (let i = 1; i < n - 1; i++) {
    tangents[i] = slopes[i - 1] * slopes[i] <= 0 ? 0 : (slopes[i - 1] + slopes[i]) / 2;
  }

  for (let i = 0; i < n - 1; i++) {
    if (slopes[i] === 0) {
      tangents[i] = 0;
      tangents[i + 1] = 0;
      continue;
    }

    const a = tangents[i] / slopes[i];
    const b = tangents[i + 1] / slopes[i];
    const norm = Math.hypot(a, b);
    if (norm > 3) {
      const scale = 3 / norm;
      tangents[i] = scale * a * slopes[i];
      tangents[i + 1] = scale * b * slopes[i];
    }
  }

  return tangents;
}

function interpolateHermite(y0: number, y1: number, m0: number, m1: number, h: number, t: number): number {
  const t2 = t * t;
  const t3 = t2 * t;
  const h00 = 2 * t3 - 3 * t2 + 1;
  const h10 = t3 - 2 * t2 + t;
  const h01 = -2 * t3 + 3 * t2;
  const h11 = t3 - t2;

  return h00 * y0 + h10 * h * m0 + h01 * y1 + h11 * h * m1;
}
