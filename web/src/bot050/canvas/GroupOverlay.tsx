import { useEffect, useMemo, useRef } from "react";
import type { GroupOverlayBounds } from "./types";
import { groupVisualFor } from "./visuals";

// Slice M.2 — match the canvas's GROUP_HOVER_DWELL_MS.
const HOVER_DWELL_MS = 3000;

function svgDashArray(cssDash: string): string {
  return cssDash.replace(/,/g, " ").trim() || "8 5";
}

function dashOffsetForGroup(id: string, memberCount: number): number {
  let h = 0;
  for (let i = 0; i < id.length; i++) {
    h = (Math.imul(31, h) + id.charCodeAt(i)) | 0;
  }
  return (Math.abs(h) % 26) + memberCount * 9;
}

export interface GroupOverlayProps {
  overlay: GroupOverlayBounds;
  isHovered?: boolean;
  onHoverChange?: (hovered: boolean) => void;
  onClick?: () => void;
}

export function GroupOverlay({
  overlay,
  isHovered = false,
  onHoverChange,
  onClick,
}: GroupOverlayProps) {
  const visual = groupVisualFor(overlay.group.semantic_type);
  const isDraft = overlay.isDraft ?? false;
  const memberCount = overlay.memberCount ?? 0;
  const dwellTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(
    () => () => {
      if (dwellTimer.current) clearTimeout(dwellTimer.current);
    },
    [],
  );

  const { stroke, dashArray, dashOffset } = useMemo(() => {
    const strokeColor = isHovered
      ? "#0ea5e9"
      : isDraft
        ? "#a78bfa"
        : "#64748b";
    return {
      stroke: strokeColor,
      dashArray: svgDashArray(visual.strokeDasharray),
      dashOffset: dashOffsetForGroup(overlay.group.id, memberCount),
    };
  }, [isHovered, isDraft, visual.strokeDasharray, overlay.group.id, memberCount]);

  const w = overlay.width;
  const h = overlay.height;
  const inset = 1.5;
  const innerW = Math.max(0, w - 2 * inset);
  const innerH = Math.max(0, h - 2 * inset);
  const rx = Math.min(16, innerW / 4, innerH / 4);

  function handleEnter() {
    if (!onHoverChange) return;
    if (dwellTimer.current) clearTimeout(dwellTimer.current);
    dwellTimer.current = setTimeout(() => {
      onHoverChange(true);
      dwellTimer.current = null;
    }, HOVER_DWELL_MS);
  }

  function handleLeave() {
    if (dwellTimer.current) {
      clearTimeout(dwellTimer.current);
      dwellTimer.current = null;
    }
    if (onHoverChange) onHoverChange(false);
  }

  return (
    <div
      aria-label={`Group: ${overlay.group.label}`}
      className={[
        "absolute rounded-2xl transition-colors",
        isHovered ? "bg-sky-500/10" : isDraft ? "bg-violet-500/10 opacity-80" : "bg-slate-500/5",
      ].join(" ")}
      data-stroke-dasharray={visual.strokeDasharray}
      data-draft={isDraft ? "true" : "false"}
      data-hovered={isHovered ? "true" : "false"}
      style={{
        left: `${overlay.x}px`,
        top: `${overlay.y}px`,
        width: `${overlay.width}px`,
        height: `${overlay.height}px`,
      }}
      title={isDraft ? "草稿（来自图谱助手）— 等待用户提交" : undefined}
    >
      <svg
        className="pointer-events-none absolute inset-0 block"
        width={w}
        height={h}
        aria-hidden
      >
        <rect
          x={inset}
          y={inset}
          width={innerW}
          height={innerH}
          rx={rx}
          ry={rx}
          fill="none"
          stroke={stroke}
          strokeWidth={2}
          strokeDasharray={dashArray}
          strokeDashoffset={dashOffset}
          strokeLinejoin="round"
        />
      </svg>
      <button
        type="button"
        onMouseEnter={handleEnter}
        onMouseLeave={handleLeave}
        onClick={(event) => {
          event.stopPropagation();
          if (dwellTimer.current) clearTimeout(dwellTimer.current);
          if (onClick) onClick();
        }}
        title={
          isDraft
            ? "草稿组(来自图谱助手) — 点击选中,悬停 3 秒高亮成员"
            : "点击选中此分组 · 悬停 3 秒高亮所有成员"
        }
        className={[
          "pointer-events-auto absolute left-1/2 top-0 z-[1] -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-medium shadow-sm transition-colors",
          isHovered
            ? "border-sky-500 bg-sky-500 text-white"
            : isDraft
              ? "border-violet-400 bg-violet-500 text-white"
              : "border-slate-300 bg-white text-slate-700 hover:border-sky-400 hover:bg-sky-50 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-sky-500 dark:hover:bg-sky-950/40",
        ].join(" ")}
      >
        {isDraft ? "✨ " : ""}
        {overlay.group.label}
      </button>
    </div>
  );
}
