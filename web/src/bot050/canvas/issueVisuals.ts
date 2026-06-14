import type { Issue, IssueStatus, Severity } from "../store";

export interface IssueAnchor {
  issueId: string;
  severity: Severity;
  status: IssueStatus;
  label: string;
  /** Non-empty `resolution_notes` on the issue — “有解决思路/备注”. */
  hasResolutionNotes?: boolean;
}

export interface SeverityVisual {
  color: string;
  bg: string;
  ring: string;
  label: string;
}

export const SEVERITY_VISUAL: Record<Severity, SeverityVisual> = {
  critical: {
    color: "#dc2626",
    bg: "#fee2e2",
    ring: "ring-red-400",
    label: "致命",
  },
  high: {
    color: "#ea580c",
    bg: "#ffedd5",
    ring: "ring-orange-400",
    label: "严重",
  },
  medium: {
    color: "#ca8a04",
    bg: "#fef3c7",
    ring: "ring-yellow-400",
    label: "一般",
  },
  low: {
    color: "#0284c7",
    bg: "#dbeafe",
    ring: "ring-sky-400",
    label: "轻微",
  },
};

export const STATUS_LABEL: Record<IssueStatus, string> = {
  open: "未解决",
  in_progress: "推进中",
  resolved: "已落地",
};

export function severityVisualFor(severity: Severity): SeverityVisual {
  return SEVERITY_VISUAL[severity] ?? SEVERITY_VISUAL.medium;
}

/**
 * Pick the highest-severity color among a node's anchors. critical > high
 * > medium > low. Used to draw the warning ring on a node/edge.
 */
const SEVERITY_RANK: Record<Severity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

export function countAnchorsByResolutionNotes(anchors: readonly IssueAnchor[]): {
  withNotes: number;
  withoutNotes: number;
  total: number;
} {
  const withNotes = anchors.filter((a) => a.hasResolutionNotes).length;
  return { withNotes, withoutNotes: anchors.length - withNotes, total: anchors.length };
}

export function highestSeverity(anchors: readonly IssueAnchor[]): Severity | null {
  if (anchors.length === 0) return null;
  let best = anchors[0].severity;
  for (const a of anchors.slice(1)) {
    if (SEVERITY_RANK[a.severity] < SEVERITY_RANK[best]) best = a.severity;
  }
  return best;
}

/**
 * Bucket every issue's entity/relation anchors into reverse maps so the
 * canvas can decorate nodes/edges in O(1) per lookup.
 */
export function buildIssueAnchorMaps(issues: Issue[]): {
  byEntity: Map<string, IssueAnchor[]>;
  byRelation: Map<string, IssueAnchor[]>;
} {
  const byEntity = new Map<string, IssueAnchor[]>();
  const byRelation = new Map<string, IssueAnchor[]>();
  for (const issue of issues) {
    const a: IssueAnchor = {
      issueId: issue.id,
      severity: issue.severity,
      status: issue.status,
      label: issue.label,
      hasResolutionNotes: Boolean(issue.resolution_notes?.trim() || (issue.solutions ?? []).length > 0),
    };
    for (const eid of issue.anchored_entity_ids) {
      if (!byEntity.has(eid)) byEntity.set(eid, []);
      byEntity.get(eid)!.push(a);
    }
    for (const rid of issue.anchored_relation_ids) {
      if (!byRelation.has(rid)) byRelation.set(rid, []);
      byRelation.get(rid)!.push(a);
    }
  }
  return { byEntity, byRelation };
}
