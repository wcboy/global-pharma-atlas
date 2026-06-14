import { describe, expect, it } from "vitest";
import type { EvidenceFactRead } from "../../api";
import type { Issue } from "../../store";
import {
  buildSolutionLabelMap,
  factMatchesSelection,
  filterEvidenceFacts,
  needsMetricNormalization,
  summarizeEvidenceFacts,
  topEntries,
} from "../evidenceFactsModel";

function fact(overrides: Partial<EvidenceFactRead> = {}): EvidenceFactRead {
  return {
    id: "fact_1",
    scene_id: "sc_1",
    fact_type: "metric_observation",
    subject_label: "惠民保",
    predicate: "赔付率",
    object_text: "某地惠民保赔付率约为80%。",
    metric_key: "claim_ratio",
    value: 80,
    value_text: "80%",
    unit: "%",
    time_period: "2024年",
    geography: "某地",
    material_type: "interview",
    confidence: "direct",
    description: null,
    source_doc_ids: ["att_1"],
    source_refs: ["访谈A.txt"],
    linked_entity_ids: ["ent_1"],
    linked_relation_ids: [],
    linked_issue_ids: ["issue_1"],
    linked_solution_ids: ["sol_1"],
    created_via: "llm_agent",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    schema_version: 1,
    created_at: "2026-05-20T00:00:00Z",
    updated_at: "2026-05-20T00:00:00Z",
    ...overrides,
  };
}

describe("evidenceFactsModel", () => {
  it("summarizes facts by type, material, confidence, citations, and review tags", () => {
    const summary = summarizeEvidenceFacts([
      fact({ citations: [{ doc_id: "att_1", snippet: "A" }] }),
      fact({
        id: "fact_2",
        fact_type: "mechanism_evidence",
        material_type: "policy",
        confidence: "inferred",
        tags: ["needs_metric_normalization"],
      }),
    ]);

    expect(summary.total).toBe(2);
    expect(summary.byType.get("metric_observation")).toBe(1);
    expect(summary.byType.get("mechanism_evidence")).toBe(1);
    expect(summary.byMaterial.get("interview")).toBe(1);
    expect(summary.byMaterial.get("policy")).toBe(1);
    expect(summary.byConfidence.get("direct")).toBe(1);
    expect(summary.metricReviewCount).toBe(1);
    expect(summary.citationCount).toBe(1);
  });

  it("filters by query, type, material, review state, and current selection", () => {
    const rows = [
      fact({ id: "fact_1", object_text: "赔付率约为80%。", linked_entity_ids: ["ent_1"] }),
      fact({
        id: "fact_2",
        fact_type: "mechanism_evidence",
        material_type: "policy",
        object_text: "专班机制推进目录落地。",
        linked_entity_ids: ["ent_2"],
        tags: ["needs_metric_normalization"],
      }),
    ];

    const filtered = filterEvidenceFacts(rows, {
      query: "专班",
      factType: "mechanism_evidence",
      materialType: "policy",
      reviewOnly: true,
      selectedOnly: true,
      selection: { type: "entity", id: "ent_2" },
    });

    expect(filtered.map((row) => row.id)).toEqual(["fact_2"]);
  });

  it("matches selection only for supported linked ids", () => {
    const row = fact({ linked_relation_ids: ["rel_1"], linked_issue_ids: ["issue_1"] });

    expect(factMatchesSelection(row, { type: "entity", id: "ent_1" })).toBe(true);
    expect(factMatchesSelection(row, { type: "relation", id: "rel_1" })).toBe(true);
    expect(factMatchesSelection(row, { type: "issue", id: "issue_1" })).toBe(true);
    expect(factMatchesSelection(row, { type: "group", id: "group_1" })).toBe(false);
    expect(factMatchesSelection(row, { type: null, id: null })).toBe(false);
  });

  it("builds solution labels from issue payloads", () => {
    const issue = {
      id: "issue_1",
      solutions: [{ id: "sol_1", label: "建立专班" }],
    } as Issue;

    expect(buildSolutionLabelMap([issue]).get("sol_1")).toBe("建立专班");
  });

  it("sorts top entries by count then label", () => {
    expect(
      topEntries(
        new Map([
          ["b", 2],
          ["a", 2],
          ["c", 1],
        ]),
      ),
    ).toEqual([
      ["a", 2],
      ["b", 2],
      ["c", 1],
    ]);
  });

  it("recognizes metric normalization review tags", () => {
    expect(needsMetricNormalization(fact({ tags: ["needs_metric_normalization"] }))).toBe(true);
    expect(needsMetricNormalization(fact({ tags: ["other"] }))).toBe(false);
  });
});
