import { useState, useEffect, useMemo } from 'react';
import { Loader2, TrendingUp, AlertCircle } from 'lucide-react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend
} from 'recharts';
import { useDrug } from '@/lib/drugContextValue';
import { fetchAbsoluteTimeline, type TimelinePoint } from '@/lib/api';
import { useLocale } from '@/lib/localeContext';
import { buildAbsoluteTimelineSeries, type AbsoluteTimelineChartRow } from './absoluteTimelineSeries';

const COUNTRY_CURRENCY: Record<string, string> = {
  AU: 'AUD', CA_BC: 'CAD', CN: 'CNY', DE: 'EUR', FR: 'EUR', IT: 'EUR',
  JP: 'JPY', KR: 'KRW', TW: 'TWD', UK: 'GBP', US: 'USD',
};

const SERIES_COLORS = [
  '#2563eb', '#dc2626', '#16a34a', '#9333ea', '#ea580c',
  '#0891b2', '#4f46e5', '#be123c', '#0f766e', '#a16207',
];

function firstNumericValue(data: AbsoluteTimelineChartRow[], key?: string): number | undefined {
  if (!key) return undefined;
  for (const row of data) {
    const value = row[key];
    if (typeof value === 'number') return value;
  }
  return undefined;
}

function latestNumericValue(data: AbsoluteTimelineChartRow[], key?: string): number | undefined {
  if (!key) return undefined;
  for (let i = data.length - 1; i >= 0; i -= 1) {
    const value = data[i][key];
    if (typeof value === 'number') return value;
  }
  return undefined;
}

export function AbsoluteTimelineWidget({ country }: { country: string }) {
  const currency = COUNTRY_CURRENCY[country] || '';
  const { drugId } = useDrug();
  const { t } = useLocale();
  const [data, setData] = useState<TimelinePoint[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!drugId || !country) return;

    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) {
        setLoading(true);
        setError(null);
      }
    });

    fetchAbsoluteTimeline(drugId, country)
      .then(res => {
        if (!cancelled) {
          setData(res.data);
        }
      })
      .catch(err => {
        if (!cancelled) {
          setError(err.message);
          setData([]);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => { cancelled = true; };
  }, [drugId, country]);

  const visibleData = useMemo(() => (drugId && country ? data : []), [drugId, country, data]);
  const isLoading = Boolean(drugId && country) && loading;

  const { chartData, series } = useMemo(
    () => buildAbsoluteTimelineSeries(visibleData),
    [visibleData]
  );

  if (isLoading) {
    return (
      <div className="rounded-2xl bg-white/50 border border-slate-200/50 p-6 flex flex-col min-h-[300px] justify-center text-center">
        <Loader2 className="animate-spin text-slate-300 mx-auto" size={24} />
      </div>
    );
  }

  if (error || visibleData.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-200 bg-white/30 p-6 flex flex-col min-h-[300px] justify-center items-center text-center text-slate-400 gap-2">
        <AlertCircle size={24} className="text-slate-300" />
        <p className="text-sm">{t('timeline.noData')} {country}.</p>
      </div>
    );
  }

  const primarySeries = series[0];
  const currentPrice = latestNumericValue(chartData, primarySeries?.key);
  const startPrice = firstNumericValue(chartData, primarySeries?.key);
  const totalChange = startPrice && currentPrice
    ? ((currentPrice - startPrice) / startPrice) * 100
    : 0;

  return (
    <div className="rounded-2xl bg-white/50 border border-slate-200/50 p-6 flex flex-col h-[350px] hover-lift">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h4 className="font-semibold text-slate-800 flex items-center gap-2">
            <TrendingUp size={16} className="text-indigo-500" />
            {t('timeline.title')}
          </h4>
          <p className="text-xs text-slate-400 mt-1">
            {t('timeline.subtitle')} ({country}){currency && <span className="ml-1 font-mono text-slate-500">· {currency}</span>}
          </p>
        </div>
        <div className="text-right">
          <div className="text-2xl font-mono text-slate-800">
            {currentPrice?.toFixed(2)}{currency && <span className="text-sm text-slate-400 ml-1">{currency}</span>}
          </div>
          {totalChange !== 0 && (
            <div className={`text-xs font-mono ${totalChange > 0 ? 'text-rose-500' : 'text-emerald-600'}`}>
              {totalChange > 0 ? '+' : ''}{totalChange.toFixed(1)}% {t('timeline.allTime')}
            </div>
          )}
        </div>
      </div>

      <div className="flex-1 min-h-0 w-full relative">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="hsl(220, 15%, 92%)" vertical={false} />
            <XAxis
              dataKey="dateStr"
              stroke="hsl(220, 10%, 70%)"
              fontSize={10}
              tickMargin={10}
              minTickGap={30}
            />
            <YAxis
              stroke="hsl(220, 10%, 70%)"
              fontSize={10}
              domain={['auto', 'auto']}
              tickFormatter={(v: number) => v.toFixed(2)}
            />
            {series.length > 1 && (
              <Legend
                verticalAlign="top"
                height={28}
                wrapperStyle={{ fontSize: '10px', overflow: 'hidden' }}
              />
            )}
            <Tooltip
              contentStyle={{
                backgroundColor: 'rgba(255, 255, 255, 0.92)',
                backdropFilter: 'blur(16px)',
                WebkitBackdropFilter: 'blur(16px)',
                border: '0.5px solid rgba(0, 0, 0, 0.08)',
                borderRadius: '12px',
                fontSize: '12px',
                boxShadow: '0 4px 16px rgba(0, 0, 0, 0.08)',
              }}
              itemStyle={{ color: '#6366f1', fontWeight: 600, fontFamily: 'monospace' }}
              labelStyle={{ color: '#64748b', marginBottom: '4px' }}
              formatter={(value, name) => {
                const numericValue = typeof value === 'number' ? value : Number(value);
                const matchedSeries = series.find(item => item.key === name);
                const displayValue = Number.isFinite(numericValue)
                  ? numericValue.toFixed(4)
                  : String(value);
                return [
                  displayValue + (currency ? ` ${currency}` : ''),
                  matchedSeries?.label || t('timeline.medianPrice'),
                ];
              }}
            />
            {series.map((item, index) => {
              const stroke = SERIES_COLORS[index % SERIES_COLORS.length];
              return (
                <Line
                  key={item.key}
                  type="monotone"
                  dataKey={item.key}
                  name={item.label}
                  stroke={stroke}
                  strokeWidth={2}
                  dot={false}
                  connectNulls
                  activeDot={{ r: 4, fill: stroke, stroke, strokeWidth: 2 }}
                  animationDuration={500}
                />
              );
            })}
          </LineChart>
        </ResponsiveContainer>

        {/* Phase 4 Policy Anchors Placeholder (Overlay) */}
        <div className="absolute inset-x-0 bottom-0 top-0 flex items-center justify-center pointer-events-none opacity-0 hover:opacity-100 transition-opacity bg-white/60 backdrop-blur-sm z-10">
          <div className="bg-white/80 text-slate-500 text-xs px-3 py-1.5 rounded-full border border-slate-200/50 pointer-events-auto shadow-lg">
             Phase 4: Policy Anchors Overlay (Pending)
          </div>
        </div>
      </div>
    </div>
  );
}
