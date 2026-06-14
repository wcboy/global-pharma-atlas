import type { TimelinePoint } from '@/lib/api';

export interface AbsoluteTimelineSeriesInfo {
  key: string;
  sourceKey: string;
  label: string;
}

export type AbsoluteTimelineChartRow = {
  dateStr: string;
  [seriesKey: string]: number | string;
};

export interface AbsoluteTimelineSeriesResult {
  chartData: AbsoluteTimelineChartRow[];
  series: AbsoluteTimelineSeriesInfo[];
}

function dateLabel(point: TimelinePoint): string {
  return point.Month
    ? `${point.Year}-${String(point.Month).padStart(2, '0')}`
    : `${point.Year}`;
}

export function buildAbsoluteTimelineSeries(points: TimelinePoint[]): AbsoluteTimelineSeriesResult {
  const seriesBySourceKey = new Map<string, AbsoluteTimelineSeriesInfo>();
  const rowsByDate = new Map<string, AbsoluteTimelineChartRow>();

  const sortedPoints = [...points]
    .filter((point) => point.median_price != null && Number.isFinite(point.median_price))
    .sort((a, b) => {
      if (a.Year !== b.Year) return a.Year - b.Year;
      return (a.Month || 0) - (b.Month || 0);
    });

  for (const point of sortedPoints) {
    const sourceKey = point.series_key || 'default';
    let series = seriesBySourceKey.get(sourceKey);
    if (!series) {
      series = {
        key: `series_${seriesBySourceKey.size}`,
        sourceKey,
        label: point.series_label || 'Median Price',
      };
      seriesBySourceKey.set(sourceKey, series);
    }

    const pointDate = dateLabel(point);
    const row = rowsByDate.get(pointDate) || { dateStr: pointDate };
    row[series.key] = point.median_price;
    rowsByDate.set(pointDate, row);
  }

  return {
    chartData: Array.from(rowsByDate.values()),
    series: Array.from(seriesBySourceKey.values()),
  };
}
