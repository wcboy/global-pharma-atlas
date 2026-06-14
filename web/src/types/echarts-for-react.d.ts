// Type declarations for echarts-for-react.
declare module 'echarts-for-react' {
  import { Component } from 'react';

  interface ReactEChartsProps {
    option: unknown;
    style?: React.CSSProperties;
    className?: string;
    theme?: string | object;
    notMerge?: boolean;
    lazyUpdate?: boolean;
    showLoading?: boolean;
    onChartReady?: (chart: unknown) => void;
    onEvents?: Record<string, unknown>;
    opts?: { renderer?: 'canvas' | 'svg'; width?: number; height?: number };
  }

  export default class ReactECharts extends Component<ReactEChartsProps> {}
}
