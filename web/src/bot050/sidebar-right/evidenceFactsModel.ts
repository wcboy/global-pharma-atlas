import type { EvidenceFactRead } from "../api";
import type { Issue, Selection } from "../store";

export const FACT_TYPE_LABELS: Record<string, string> = {
  mechanism_evidence: "机制证据",
  metric_observation: "指标事实",
  case_example: "案例",
  source_note: "来源笔记",
};

export const MATERIAL_TYPE_LABELS: Record<string, string> = {
  policy: "政策",
  interview: "访谈",
  meeting: "会议",
  literature: "文献",
  other: "其他",
};

export const CONFIDENCE_LABELS: Record<string, string> = {
  direct: "直接证据",
  inferred: "推断",
  conflicting: "冲突",
};

export interface EvidenceFactFilters {
  query: string;
  factType: string;
  materialType: string;
  reviewOnly: boolean;
  selectedOnly: boolean;
  selection: Selection;
}

export interface EvidenceFactSummary {
  total: number;
  byType: Map<string, number>;
  byMaterial: Map<string, number>;
  byConfidence: Map<string, number>;
  metricReviewCount: number;
  citationCount: number;
}

export function factTypeLabel(type: string | null | undefined): string {
  if (!type) return "未分类";
  return FACT_TYPE_LABELS[type] ?? type;
}

export function materialTypeLabel(type: string | null | undefined): string {
  if (!type) return "未标注";
  return MATERIAL_TYPE_LABELS[type] ?? type;
}

export function confidenceLabel(confidence: string | null | undefined): string {
  if (!confidence) return "未标注";
  return CONFIDENCE_LABELS[confidence] ?? confidence;
}

export function needsMetricNormalization(fact: EvidenceFactRead): boolean {
  return fact.tags.includes("needs_metric_normalization");
}

export function summarizeEvidenceFacts(facts: readonly EvidenceFactRead[]): EvidenceFactSummary {
  const byType = new Map<string, number>();
  const byMaterial = new Map<string, number>();
  const byConfidence = new Map<string, number>();
  let metricReviewCount = 0;
  let citationCount = 0;

  for (const fact of facts) {
    increment(byType, fact.fact_type || "unknown");
    increment(byMaterial, fact.material_type || "unknown");
    increment(byConfidence, fact.confidence || "unknown");
    if (needsMetricNormalization(fact)) metricReviewCount += 1;
    citationCount += fact.citations.length;
  }

  return {
    total: facts.length,
    byType,
    byMaterial,
    byConfidence,
    metricReviewCount,
    citationCount,
  };
}

export function filterEvidenceFacts(
  facts: readonly EvidenceFactRead[],
  filters: EvidenceFactFilters,
): EvidenceFactRead[] {
  const query = filters.query.trim().toLocaleLowerCase();
  return facts.filter((fact) => {
    if (filters.factType !== "all" && fact.fact_type !== filters.factType) return false;
    if (filters.materialType !== "all" && (fact.material_type || "unknown") !== filters.materialType) {
      return false;
    }
    if (filters.reviewOnly && !needsMetricNormalization(fact)) return false;
    if (filters.selectedOnly && !factMatchesSelection(fact, filters.selection)) return false;
    if (!query) return true;
    return factSearchText(fact).toLocaleLowerCase().includes(query);
  });
}

export function factMatchesSelection(fact: EvidenceFactRead, selection: Selection): boolean {
  if (!selection.type || !selection.id) return false;
  if (selection.type === "entity") return fact.linked_entity_ids.includes(selection.id);
  if (selection.type === "relation") return fact.linked_relation_ids.includes(selection.id);
  if (selection.type === "issue") return fact.linked_issue_ids.includes(selection.id);
  return false;
}

export function buildSolutionLabelMap(issues: Iterable<Issue>): Map<string, string> {
  const map = new Map<string, string>();
  for (const issue of issues) {
    for (const solution of issue.solutions ?? []) {
      map.set(solution.id, solution.label);
    }
  }
  return map;
}

export function topEntries(map: ReadonlyMap<string, number>, limit = 6): [string, number][] {
  return [...map.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, limit);
}

function factSearchText(fact: EvidenceFactRead): string {
  return [
    fact.subject_label,
    fact.predicate,
    fact.object_text,
    fact.description,
    fact.metric_key,
    fact.value_text,
    fact.unit,
    fact.time_period,
    fact.geography,
    fact.material_type,
    fact.source_refs.join(" "),
    fact.tags.join(" "),
  ]
    .filter(Boolean)
    .join(" ");
}

function increment(map: Map<string, number>, key: string): void {
  map.set(key, (map.get(key) ?? 0) + 1);
}
