import { describe, expect, it } from "vitest";
import type { Entity, Issue } from "../../store/types";
import type { components } from "../../types/api";
import {
  buildIssueSolutionFlowLayout,
  FLOW_COLUMN_X,
  FLOW_ROW_HEIGHT,
} from "../issueSolutionFlowLayout";

type SolutionRead = components["schemas"]["SolutionRead"];

function makeIssue(over: Partial<Issue> = {}): Issue {
  return {
    id: "i1",
    scene_id: "scene-A",
    label: "议价能力不对称",
    severity: "high",
    status: "open",
    anchored_entity_ids: [],
    anchored_relation_ids: [],
    source_doc_ids: [],
    source_refs: [],
    citations: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    solutions: [],
    ...over,
  } as Issue;
}

function makeEntity(over: Partial<Entity> = {}): Entity {
  return {
    id: "e1",
    label: "公立医院",
    node_kind: "actor",
    actor_type: "hospital",
    aliases: [],
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    ...over,
  } as Entity;
}

function makeSolution(over: Partial<SolutionRead> = {}): SolutionRead {
  return {
    id: "s1",
    issue_id: "i1",
    label: "联合议价",
    status: "proposed",
    source_doc_ids: [],
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    schema_version: 1,
    created_at: "2026-05-13T00:00:00Z",
    updated_at: "2026-05-13T00:00:00Z",
    ...over,
  } as SolutionRead;
}

describe("buildIssueSolutionFlowLayout", () => {
  it("emits empty graph for empty issues", () => {
    const result = buildIssueSolutionFlowLayout({
      issues: [],
      entities: new Map(),
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });
    expect(result.nodes).toEqual([]);
    expect(result.edges).toEqual([]);
  });

  it("uses policy tools as the first chain level before issues, entities, and solutions", () => {
    const tool = makeEntity({
      id: "tool_a",
      label: "集中带量采购",
      node_kind: "instrument",
      actor_type: "instrument",
    });
    const issue = makeIssue({
      id: "i_tool",
      label: "配送覆盖不足",
      anchored_entity_ids: ["e1"],
    });
    const result = buildIssueSolutionFlowLayout({
      policyToolSections: [
        {
          id: "tool_a",
          label: "集中带量采购",
          policyTool: tool,
          issues: [issue],
        },
      ],
      entities: new Map([["e1", makeEntity({ id: "e1", label: "配送企业" })]]),
      solutionsByIssue: new Map([["i_tool", [makeSolution({ id: "s1", issue_id: "i_tool" })]]]),
      draftSolutionIds: new Set(),
    });

    expect(result.nodes.map((n) => n.type)).toEqual([
      "policyToolFlow",
      "issueFlow",
      "entityFlow",
      "solutionFlow",
    ]);
    expect(result.nodes.find((n) => n.id === "policyTool:tool_a")?.position.x).toBe(
      FLOW_COLUMN_X.policyTool,
    );
    expect(result.nodes.find((n) => n.id === "issue:tool_a:i_tool")?.position.x).toBe(
      FLOW_COLUMN_X.issue,
    );
    expect(result.nodes.find((n) => n.id === "entity:tool_a:i_tool:e1")?.position.x).toBe(
      FLOW_COLUMN_X.entity,
    );
    expect(result.nodes.find((n) => n.id === "solution:tool_a:i_tool:s1")?.position.x).toBe(
      FLOW_COLUMN_X.solution,
    );
    expect(result.edges.map((e) => [e.source, e.target])).toEqual([
      ["policyTool:tool_a", "issue:tool_a:i_tool"],
      ["issue:tool_a:i_tool", "entity:tool_a:i_tool:e1"],
      ["issue:tool_a:i_tool", "solution:tool_a:i_tool:s1"],
    ]);
  });

  it("keeps virtual policy-tool labels distinct from unmatched policy tools", () => {
    const issue = makeIssue({
      id: "i_virtual",
      label: "基本医保边界不清",
    });
    const result = buildIssueSolutionFlowLayout({
      policyToolSections: [
        {
          id: "__policy_tool_label__:基本医疗保险",
          label: "基本医疗保险",
          policyTool: null,
          issues: [issue],
          isUnmatched: false,
        },
      ],
      entities: new Map(),
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });

    expect(result.nodes[0]).toMatchObject({
      id: "policyTool:__policy_tool_label__:基本医疗保险",
      type: "policyToolFlow",
      data: {
        kind: "policyTool",
        label: "基本医疗保险",
        refId: null,
        isUnmatched: false,
      },
    });
  });

  it("emits issue-only node when issue has no anchored entities or solutions", () => {
    const result = buildIssueSolutionFlowLayout({
      issues: [makeIssue()],
      entities: new Map(),
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });
    expect(result.nodes).toHaveLength(1);
    expect(result.nodes[0]).toMatchObject({
      id: "issue:i1",
      type: "issueFlow",
      position: { x: FLOW_COLUMN_X.issue, y: 0 },
      data: { kind: "issue", label: "议价能力不对称", severity: "high" },
    });
    expect(result.edges).toEqual([]);
  });

  it("connects issue → 2 entities + 3 solutions and places them in 3 columns", () => {
    const issue = makeIssue({
      id: "i1",
      anchored_entity_ids: ["e1", "e2"],
    });
    const entities = new Map<string, Entity>([
      ["e1", makeEntity({ id: "e1", label: "医院" })],
      ["e2", makeEntity({ id: "e2", label: "医保局" })],
    ]);
    const solutions: SolutionRead[] = [
      makeSolution({ id: "s1", label: "联合议价" }),
      makeSolution({ id: "s2", label: "目录调整" }),
      makeSolution({ id: "s3", label: "信息披露" }),
    ];
    const result = buildIssueSolutionFlowLayout({
      issues: [issue],
      entities,
      solutionsByIssue: new Map([["i1", solutions]]),
      draftSolutionIds: new Set(),
    });
    expect(result.nodes).toHaveLength(1 + 2 + 3);
    expect(result.edges).toHaveLength(2 + 3);

    const issueNode = result.nodes.find((n) => n.id === "issue:i1");
    expect(issueNode?.position.x).toBe(FLOW_COLUMN_X.issue);
    // 3 rows total, issue should sit at center of (3-1)*ROW/2 = ROW
    expect(issueNode?.position.y).toBe(FLOW_ROW_HEIGHT);

    expect(result.nodes.find((n) => n.id === "entity:i1:e1")?.position.x).toBe(FLOW_COLUMN_X.entity);
    expect(result.nodes.find((n) => n.id === "solution:s1")?.position.x).toBe(FLOW_COLUMN_X.solution);
    expect(result.edges.find((e) => e.target === "entity:i1:e1")?.source).toBe("issue:i1");
    expect(result.edges.find((e) => e.target === "solution:s2")?.source).toBe("issue:i1");
  });

  it("skips dangling anchored_entity_ids that are not in the entities map", () => {
    const issue = makeIssue({ anchored_entity_ids: ["e1", "missing"] });
    const result = buildIssueSolutionFlowLayout({
      issues: [issue],
      entities: new Map([["e1", makeEntity({ id: "e1" })]]),
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });
    const entityNodes = result.nodes.filter((n) => n.type === "entityFlow");
    expect(entityNodes.map((n) => n.id)).toEqual(["entity:i1:e1"]);
  });

  it("marks draft solutions and surfaces solution citations count", () => {
    const issue = makeIssue();
    const sol = makeSolution({
      id: "draft1",
      label: "草稿方案",
      citations: [{ doc_id: "doc-1" }, { doc_id: "doc-2" }] as never[],
    });
    const result = buildIssueSolutionFlowLayout({
      issues: [issue],
      entities: new Map(),
      solutionsByIssue: new Map([["i1", [sol]]]),
      draftSolutionIds: new Set(["draft1"]),
    });
    const solNode = result.nodes.find((n) => n.id === "solution:draft1");
    expect(solNode?.data).toMatchObject({
      kind: "solution",
      isDraft: true,
      citationsCount: 2,
      status: "proposed",
    });
    const solEdge = result.edges.find((e) => e.target === "solution:draft1");
    expect(solEdge?.data.citationsCount).toBe(2);
  });

  it("sorts issues by severity (critical first) then by label", () => {
    const issues: Issue[] = [
      makeIssue({ id: "i-low", severity: "low", label: "C" }),
      makeIssue({ id: "i-crit", severity: "critical", label: "B" }),
      makeIssue({ id: "i-high", severity: "high", label: "A" }),
    ];
    const result = buildIssueSolutionFlowLayout({
      issues,
      entities: new Map(),
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });
    const issueIds = result.nodes.filter((n) => n.type === "issueFlow").map((n) => n.id);
    expect(issueIds).toEqual(["issue:i-crit", "issue:i-high", "issue:i-low"]);
  });

  it("issue.citations count is carried on issue node + its outgoing entity edge", () => {
    const issue = makeIssue({
      anchored_entity_ids: ["e1"],
      citations: [{ doc_id: "d1" }, { doc_id: "d2" }, { doc_id: "d3" }] as never[],
    });
    const result = buildIssueSolutionFlowLayout({
      issues: [issue],
      entities: new Map([["e1", makeEntity({ id: "e1" })]]),
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });
    const issueNode = result.nodes.find((n) => n.type === "issueFlow");
    expect(issueNode?.data).toMatchObject({ kind: "issue", citationsCount: 3 });
    const entityEdge = result.edges.find((e) => e.target === "entity:i1:e1");
    expect(entityEdge?.data.citationsCount).toBe(3);
  });

  it("vertically stacks bands so a second issue does not overlap the first", () => {
    const issues: Issue[] = [
      makeIssue({ id: "i1", anchored_entity_ids: ["e1", "e2"] }),
      makeIssue({ id: "i2", label: "次要问题", severity: "low" }),
    ];
    const entities = new Map<string, Entity>([
      ["e1", makeEntity({ id: "e1" })],
      ["e2", makeEntity({ id: "e2" })],
    ]);
    const result = buildIssueSolutionFlowLayout({
      issues,
      entities,
      solutionsByIssue: new Map(),
      draftSolutionIds: new Set(),
    });
    const i1Node = result.nodes.find((n) => n.id === "issue:i1");
    const i2Node = result.nodes.find((n) => n.id === "issue:i2");
    expect(i2Node!.position.y).toBeGreaterThan(i1Node!.position.y + FLOW_ROW_HEIGHT);
  });
});
