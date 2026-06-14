import { describe, expect, it } from 'vitest';

import { buildAbsoluteTimelineSeries } from './absoluteTimelineSeries';
import type { TimelinePoint } from '@/lib/api';

describe('buildAbsoluteTimelineSeries', () => {
  it('keeps DDD-standardized prices split by comparable basis', () => {
    const points: TimelinePoint[] = [
      {
        Year: 2024,
        Month: 1,
        median_price: 8,
        series_key: '2.5|mg|TAB|Oral|LCU_PER_MG',
        series_label: '2.5 mg / TAB / Oral',
      },
      {
        Year: 2024,
        Month: 1,
        median_price: 240,
        series_key: '10|mg|INJ|Parenteral|LCU_PER_MG',
        series_label: '10 mg / INJ / Parenteral',
      },
      {
        Year: 2024,
        Month: 2,
        median_price: 9,
        series_key: '2.5|mg|TAB|Oral|LCU_PER_MG',
        series_label: '2.5 mg / TAB / Oral',
      },
    ];

    const result = buildAbsoluteTimelineSeries(points);

    expect(result.series).toEqual([
      {
        key: 'series_0',
        sourceKey: '2.5|mg|TAB|Oral|LCU_PER_MG',
        label: '2.5 mg / TAB / Oral',
      },
      {
        key: 'series_1',
        sourceKey: '10|mg|INJ|Parenteral|LCU_PER_MG',
        label: '10 mg / INJ / Parenteral',
      },
    ]);
    expect(result.chartData).toEqual([
      {
        dateStr: '2024-01',
        series_0: 8,
        series_1: 240,
      },
      {
        dateStr: '2024-02',
        series_0: 9,
      },
    ]);
  });
});
