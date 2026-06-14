/**
 * TokenRingChart — slim context-utilisation ring aligned with the chat
 * composer’s rounded corners (rounded-xl). No always-on numbers; hover
 * shows percentage (and native title lists token counts).
 */
import type { TokenEstimate } from "../types";

interface Props {
  estimate: TokenEstimate | null;
  /** Outer box size in px (square). Default matches composer chrome. */
  size?: number;
  /** Called when user clicks the ring (typically to suggest /compact). */
  onClick?: () => void;
}

function colorFor(percent: number): string {
  if (percent >= 95) return "#dc2626";
  if (percent >= 80) return "#ea580c";
  if (percent >= 60) return "#d97706";
  return "#16a34a";
}

export function TokenRingChart({ estimate, size = 32, onClick }: Props) {
  const used = estimate?.input_tokens ?? 0;
  const limit = estimate?.context_limit ?? 1_048_576;
  const pct = estimate ? Math.min(100, estimate.percent) : 0;
  const color = colorFor(pct);

  const stroke = Math.max(2, size * 0.075);
  const pad = stroke / 2 + 0.5;
  const r = size / 2 - pad;
  const c = size / 2;
  const circumference = 2 * Math.PI * r;
  const dashUsed = (pct / 100) * circumference;

  const title = estimate
    ? `${used.toLocaleString()} / ${limit.toLocaleString()} tokens`
    : "尚未计数 — 输入后开始估算";

  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-label={estimate ? `上下文约 ${pct.toFixed(0)}%` : "暂无 token 估算"}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pct)}
      className="group relative shrink-0 flex items-center justify-center rounded-xl border border-[#b1b3a9]/20 bg-white/60 hover:bg-white/90 hover:border-[#b1b3a9]/35 shadow-[inset_0_1px_0_rgba(255,255,255,0.85)] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#565e71]/25"
      style={{ width: size, height: size, minWidth: size, minHeight: size }}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="absolute inset-0 -rotate-90 text-[#e8e9e4]"
        aria-hidden
      >
        <circle
          cx={c}
          cy={c}
          r={r}
          fill="none"
          stroke="currentColor"
          strokeWidth={stroke}
        />
        <circle
          cx={c}
          cy={c}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${dashUsed} ${circumference}`}
        />
      </svg>
      <span className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity duration-150">
        <span className="text-[9px] font-mono font-medium tabular-nums px-1.5 py-0.5 rounded-md bg-[#31332c]/92 text-white shadow-sm">
          {pct.toFixed(0)}%
        </span>
      </span>
    </button>
  );
}
