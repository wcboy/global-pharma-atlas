import {
  Box,
  Briefcase,
  Building2,
  Factory,
  FileText,
  Heart,
  Hospital,
  Network,
  Newspaper,
  Server,
  User,
  Wallet,
  type LucideIcon,
} from "lucide-react";

export interface ActorVisual {
  color: string;
  icon: LucideIcon;
}

export interface EdgeVisual {
  color: string;
  strokeDasharray: string;
}

export interface GroupVisual {
  strokeDasharray: string;
}

export const ACTOR_VISUAL: Record<string, ActorVisual> = {
  government: { color: "#9333ea", icon: Building2 },
  payer: { color: "#ea580c", icon: Wallet },
  provider: { color: "#059669", icon: Hospital },
  supplier: { color: "#ca8a04", icon: Factory },
  patient: { color: "#2563eb", icon: User },
  intermediary: { color: "#64748b", icon: Network },
  // Slice J additions (2026-04-28). Colors must stay in sync with the
  // DB seed in migration 0022_seed_more_actor_types.sql.
  platform: { color: "#06b6d4", icon: Server },
  association: { color: "#b45309", icon: Briefcase },
  charity: { color: "#ec4899", icon: Heart },
  instrument: { color: "#0d9488", icon: FileText },
  // Slice O addition (2026-04-28). Synced with migration
  // 0027_seed_media_actor_type.sql.
  media: { color: "#dc2626", icon: Newspaper },
  other: { color: "#475569", icon: Box },
};

export const ACTOR_LABEL_CN: Record<string, string> = {
  government: "政府/监管",
  payer: "支付方",
  provider: "服务提供方",
  supplier: "供应方",
  patient: "患者/用户",
  intermediary: "中介/TPA",
  platform: "数字平台",
  association: "行业协会",
  charity: "慈善公益",
  instrument: "政策工具",
  media: "新闻媒体",
  other: "其他",
};

export const EDGE_LABEL_CN: Record<string, string> = {
  money_flow: "资金流",
  information_flow: "信息流",
  service_flow: "服务流",
  policy_flow: "政策流",
  contractual: "契约",
  other: "其他",
};

export const EDGE_VISUAL: Record<string, EdgeVisual> = {
  money_flow: { color: "#fac858", strokeDasharray: "0" },
  information_flow: { color: "#5470c6", strokeDasharray: "0" },
  service_flow: { color: "#91cc75", strokeDasharray: "0" },
  policy_flow: { color: "#a83b9a", strokeDasharray: "0" },
  contractual: { color: "#888888", strokeDasharray: "5,3" },
  other: { color: "#666666", strokeDasharray: "3,3" },
};

export const GROUP_VISUAL: Record<string, GroupVisual> = {
  process: { strokeDasharray: "5,3" },
  institutional: { strokeDasharray: "10,5" },
  geographic: { strokeDasharray: "2,2" },
  informal: { strokeDasharray: "1,4" },
};

export function actorVisualFor(actorType: string): ActorVisual {
  return ACTOR_VISUAL[actorType] ?? ACTOR_VISUAL.other;
}

// NodeKind refactor — non-actor nodes carry actor_type='other' on the
// wire. Look up by node_kind first so instrument/platform keep their
// dedicated icon and color, otherwise fall back to actor_type.
export function nodeVisualFor(
  nodeKind: string | null | undefined,
  actorType: string,
): ActorVisual {
  if (nodeKind === "instrument" || nodeKind === "platform") {
    return ACTOR_VISUAL[nodeKind];
  }
  return actorVisualFor(actorType);
}

export function themeTintFor(hexColor: string, alpha = 0.1): string {
  const rgb = parseHexRgb(hexColor);
  if (!rgb) return hexColor;
  const { r, g, b } = rgb;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function parseHexRgb(hexColor: string): { r: number; g: number; b: number } | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hexColor.trim());
  if (!m) return null;
  const raw = m[1];
  return {
    r: Number.parseInt(raw.slice(0, 2), 16),
    g: Number.parseInt(raw.slice(2, 4), 16),
    b: Number.parseInt(raw.slice(4, 6), 16),
  };
}

function rgbToHsl({ r, g, b }: { r: number; g: number; b: number }): {
  h: number;
  s: number;
  l: number;
} {
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const l = (max + min) / 2;
  if (max === min) return { h: 0, s: 0, l };

  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  let h = 0;
  if (max === rn) {
    h = (gn - bn) / d + (gn < bn ? 6 : 0);
  } else if (max === gn) {
    h = (bn - rn) / d + 2;
  } else {
    h = (rn - gn) / d + 4;
  }
  return { h: h / 6, s, l };
}

function hueToRgb(p: number, q: number, t0: number): number {
  let t = t0;
  if (t < 0) t += 1;
  if (t > 1) t -= 1;
  if (t < 1 / 6) return p + (q - p) * 6 * t;
  if (t < 1 / 2) return q;
  if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
  return p;
}

function hslToRgb(h: number, s: number, l: number): { r: number; g: number; b: number } {
  if (s === 0) {
    const gray = Math.round(l * 255);
    return { r: gray, g: gray, b: gray };
  }
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  return {
    r: Math.round(hueToRgb(p, q, h + 1 / 3) * 255),
    g: Math.round(hueToRgb(p, q, h) * 255),
    b: Math.round(hueToRgb(p, q, h - 1 / 3) * 255),
  };
}

export function themeMutedFillFor(
  hexColor: string,
  saturation = 0.32,
  lightness = 0.9,
): string {
  const rgb = parseHexRgb(hexColor);
  if (!rgb) return hexColor;
  const { h } = rgbToHsl(rgb);
  const muted = hslToRgb(h, saturation, lightness);
  return `rgb(${muted.r}, ${muted.g}, ${muted.b})`;
}

// Display label for the node-kind chip (used by non-actor nodes).
export const NODE_KIND_LABEL_CN: Record<string, string> = {
  actor: "主体",
  instrument: "政策工具",
  platform: "数字平台",
};

export function edgeVisualFor(interactionType: string): EdgeVisual {
  return EDGE_VISUAL[interactionType] ?? EDGE_VISUAL.other;
}

export function groupVisualFor(semanticType: string): GroupVisual {
  return GROUP_VISUAL[semanticType] ?? GROUP_VISUAL.informal;
}
