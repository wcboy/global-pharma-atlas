import { describe, expect, test } from 'vitest';

import { buildSmoothPriceCurveCoords } from './smoothPriceCurve';

describe('buildSmoothPriceCurveCoords', () => {
  test('interpolates between yearly observations without staircase duplicate years', () => {
    const coords = buildSmoothPriceCurveCoords(
      [
        { year: 2020, price: 100, record_count: 1 },
        { year: 2021, price: 80, record_count: 1 },
        { year: 2022, price: 120, record_count: 1 },
      ],
      2,
      [2020, 2022],
    );

    expect(coords[0]).toEqual([2020, 2, 100]);
    expect(coords.at(-1)).toEqual([2022, 2, 120]);
    expect(coords.some(([year]) => year > 2020 && year < 2021)).toBe(true);
    expect(coords.filter(([year]) => year === 2021)).toHaveLength(1);
    expect(coords).not.toContainEqual([2021, 2, 100]);
  });
});
