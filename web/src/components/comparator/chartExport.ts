import type { ComparatorState } from "@/lib/comparatorContextValue";

type Locale = "en" | "zh";

interface BuildTimelineExportOptionInput {
  baseOption: Record<string, unknown>;
  state: ComparatorState;
  locale: Locale;
  generatedAt?: Date;
}

const EXPORT_FONT = "Inter, Arial, Helvetica, sans-serif";

function pad(n: number): string {
  return n.toString().padStart(2, "0");
}

function timestamp(now: Date): string {
  return (
    `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}` +
    `_${pad(now.getHours())}${pad(now.getMinutes())}`
  );
}

function safeFilenameSegment(value: string | null | undefined, fallback: string): string {
  const cleaned = (value || fallback)
    .replace(/[^A-Za-z0-9_-]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 80);
  return cleaned || fallback;
}

export function describeFxModeForExport(
  fxMode: ComparatorState["fxMode"],
  targetCurrency: string,
  locale: Locale,
): string {
  if (fxMode === "historical") {
    return locale === "zh"
      ? `历史汇率：各月价格按观测期对应汇率折算为 ${targetCurrency}`
      : `Historical FX: each monthly observation converted to ${targetCurrency} using period-matched exchange rates`;
  }
  if (fxMode === "latest") {
    return locale === "zh"
      ? `最新汇率：各月价格统一按最新可用汇率折算为 ${targetCurrency}`
      : `Latest FX: each monthly observation converted to ${targetCurrency} using the latest available exchange rate`;
  }
  if (fxMode === "ppp") {
    return locale === "zh"
      ? `历史PPP调整：各国价格按国家-年份 PPP 因子调整为 ${targetCurrency === "INTL" ? "国际元" : targetCurrency}`
      : `Historical PPP adjustment: each country-year observation adjusted by PPP factors into ${targetCurrency === "INTL" ? "international dollars" : targetCurrency}`;
  }
  return locale === "zh"
    ? "原始本币：未进行汇率或 PPP 调整"
    : "Native currency: no FX or PPP adjustment applied";
}

export function buildCrossCountryTimelineFilename(
  state: ComparatorState,
  now: Date = new Date(),
): string {
  const drug = safeFilenameSegment(state.drugId, "selected_drug");
  const currency = safeFilenameSegment(state.targetCurrency, "native");
  return `D2_BOT003_cross_country_timeline_${drug}_${state.fxMode}_${currency}_${timestamp(now)}.png`;
}

function lineSeriesOnly(series: unknown): unknown[] {
  const source = Array.isArray(series) ? series : [];
  return source
    .filter((item) => {
      const name = typeof item === "object" && item !== null && "name" in item
        ? String((item as { name?: unknown }).name ?? "")
        : "";
      return !name.includes("IQR");
    })
    .map((item) => {
      if (typeof item !== "object" || item === null) return item;
      const seriesItem = item as Record<string, unknown>;
      const lineStyle =
        typeof seriesItem.lineStyle === "object" && seriesItem.lineStyle !== null
          ? seriesItem.lineStyle
          : {};
      return {
        ...seriesItem,
        animation: false,
        showSymbol: false,
        smooth: 0.2,
        lineStyle: { ...lineStyle, width: 3 },
        emphasis: undefined,
        blur: undefined,
      };
    });
}

export function buildCrossCountryTimelineExportOption({
  baseOption,
  state,
  locale,
  generatedAt = new Date(),
}: BuildTimelineExportOptionInput): Record<string, unknown> {
  const fxText = describeFxModeForExport(state.fxMode, state.targetCurrency, locale);
  const drugLabel = state.drugLabel || state.drugId || "Selected drug";
  const generated = generatedAt.toLocaleString(locale === "zh" ? "zh-CN" : "en-US", {
    hour12: false,
  });
  const priceKinds = state.priceKindFilters.length
    ? state.priceKindFilters.join(" / ")
    : locale === "zh"
      ? "全部价格类型"
      : "all price kinds";
  const xAxis = Array.isArray(baseOption.xAxis) ? baseOption.xAxis[0] : baseOption.xAxis;
  const yAxis = Array.isArray(baseOption.yAxis) ? baseOption.yAxis[0] : baseOption.yAxis;

  return {
    ...baseOption,
    backgroundColor: "#ffffff",
    animation: false,
    title: {
      text: "Cross-Country Price Timeline",
      subtext: `${drugLabel}\n${fxText}`,
      left: "center",
      top: 24,
      textStyle: {
        color: "#111827",
        fontFamily: EXPORT_FONT,
        fontSize: 26,
        fontWeight: 700,
      },
      subtextStyle: {
        color: "#475569",
        fontFamily: EXPORT_FONT,
        fontSize: 14,
        lineHeight: 22,
      },
      itemGap: 10,
    },
    legend: {
      ...(typeof baseOption.legend === "object" && baseOption.legend !== null
        ? baseOption.legend
        : {}),
      top: 116,
      left: "center",
      textStyle: { color: "#334155", fontFamily: EXPORT_FONT, fontSize: 13 },
      itemWidth: 18,
      itemHeight: 10,
    },
    grid: { top: 178, right: 80, bottom: 112, left: 110, containLabel: true },
    xAxis: {
      ...(typeof xAxis === "object" && xAxis !== null ? xAxis : {}),
      name: locale === "zh" ? "时间（月）" : "Time (month)",
      nameLocation: "middle",
      nameGap: 58,
      axisLabel: { color: "#475569", fontFamily: EXPORT_FONT, fontSize: 12 },
      nameTextStyle: { color: "#334155", fontFamily: EXPORT_FONT, fontSize: 13 },
      axisLine: { lineStyle: { color: "#94a3b8", width: 1.2 } },
      splitLine: { show: false },
    },
    yAxis: {
      ...(typeof yAxis === "object" && yAxis !== null ? yAxis : {}),
      nameTextStyle: { color: "#334155", fontFamily: EXPORT_FONT, fontSize: 13 },
      axisLabel: { color: "#475569", fontFamily: EXPORT_FONT, fontSize: 12 },
      axisLine: { show: true, lineStyle: { color: "#94a3b8", width: 1.2 } },
      splitLine: { lineStyle: { color: "#e2e8f0", type: "dashed" } },
    },
    tooltip: { show: false },
    series: lineSeriesOnly(baseOption.series),
    graphic: [
      {
        type: "text",
        right: 72,
        bottom: 38,
        silent: true,
        style: {
          text:
            `${locale === "zh" ? "折算口径" : "Conversion"}: ${fxText}\n` +
            `${locale === "zh" ? "价格类型" : "Price kind"}: ${priceKinds}\n` +
            `${locale === "zh" ? "生成时间" : "Generated"}: ${generated}`,
          fill: "#475569",
          font: `12px ${EXPORT_FONT}`,
          lineHeight: 18,
          align: "right",
        },
      },
    ],
  };
}

export function dataUrlToBlob(dataUrl: string): Blob {
  const [meta, body] = dataUrl.split(",");
  const mime = meta.match(/^data:([^;]+)/)?.[1] || "application/octet-stream";
  const binary = atob(body || "");
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mime });
}
