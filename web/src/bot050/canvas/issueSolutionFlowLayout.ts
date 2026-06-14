import type { Entity, Issue, Severity } from "../store/types";
import type { components } from "../types/api";

type SolutionRead = components["schemas"]["SolutionRead"];

export type FlowNodeKind = "policyToolFlow" | "issueFlow" | "entityFlow" | "solutionFlow";

export interface PolicyToolFlowNodeData extends Record<string, unknown> {
  kind: "policyTool";
  label: string;
  issueCount: number;
  refId: string | null;
  isUnmatched: boolean;
}

export interface IssueFlowNodeData extends Record<string, unknown> {
  kind: "issue";
  label: string;
  severity: Severity;
  citationsCount: number;
  refId: string;
}

export interface EntityFlowNodeData extends Record<string, unknown> {
  kind: "entity";
  label: string;
  refId: string;
}

export interface SolutionFlowNodeData extends Record<string, unknown> {
  kind: "solution";
  label: string;
  status: string | null;
  isDraft: boolean;
  citationsCount: number;
  refId: string;
}

export type IssueSolutionFlowNode = {
  id: string;
  type: FlowNodeKind;
  position: { x: number; y: number };
  data: PolicyToolFlowNodeData | IssueFlowNodeData | EntityFlowNodeData | SolutionFlowNodeData;
};

export interface IssueSolutionFlowEdge {
  id: string;
  source: string;
  target: string;
  data: { citationsCount: number; severity?: Severity };
}

export interface IssueSolutionFlowLayoutResult {
  nodes: IssueSolutionFlowNode[];
  edges: IssueSolutionFlowEdge[];
}

export interface IssueSolutionFlowLayoutInput {
  issues?: readonly Issue[];
  policyToolSections?: readonly IssueSolutionPolicyToolSection[];
  entities: ReadonlyMap<string, Entity>;
  solutionsByIssue: ReadonlyMap<string, readonly SolutionRead[]>;
  draftSolutionIds: ReadonlySet<string>;
}

export interface IssueSolutionPolicyToolSection {
  id: string;
  label: string;
  policyTool: Entity | null;
  issues: readonly Issue[];
  isUnmatched?: boolean;
}

export const FLOW_COLUMN_X = { policyTool: 0, issue: 380, entity: 780, solution: 1180 } as const;
export const FLOW_ROW_HEIGHT = 96;
export const FLOW_GROUP_GAP = 56;

const SEVERITY_ORDER: Record<Severity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

function severityRank(s: Severity | null | undefined): number {
  if (!s) return SEVERITY_ORDER.low + 1;
  return SEVERITY_ORDER[s] ?? SEVERITY_ORDER.low + 1;
}

function citationCount(value: unknown): number {
  return Array.isArray(value) ? value.length : 0;
}

/**
 * Build the issue chain DAG. With policy-tool sections, the public view is:
 * policy tool -> issue -> anchored entity -> solution. Entities and solutions
 * are scoped per (policy tool, issue) band so multi-tool issues can appear
 * under each relevant tool without node-id collisions.
 *
 * The legacy issue -> entity -> solution branch is kept for older unit callers;
 * the app view passes policy-tool sections.
 */
export function buildIssueSolutionFlowLayout(
  input: IssueSolutionFlowLayoutInput,
): IssueSolutionFlowLayoutResult {
  if (!input.policyToolSections) {
    return buildLegacyIssueSolutionFlowLayout(input);
  }

  const nodes: IssueSolutionFlowNode[] = [];
  const edges: IssueSolutionFlowEdge[] = [];
  let y = 0;

  for (const section of input.policyToolSections) {
    const sortedIssues = sortIssues(section.issues);
    if (sortedIssues.length === 0) continue;

    const toolNode: IssueSolutionFlowNode = {
      id: `policyTool:${section.id}`,
      type: "policyToolFlow",
      position: { x: FLOW_COLUMN_X.policyTool, y },
      data: {
        kind: "policyTool",
        label: section.label,
        issueCount: sortedIssues.length,
        refId: section.policyTool?.id ?? null,
        isUnmatched: section.isUnmatched === true,
      },
    };
    nodes.push(toolNode);

    const issueYs: number[] = [];
    for (const issue of sortedIssues) {
      const issueNodeId = `issue:${section.id}:${issue.id}`;
      const anchored = (issue.anchored_entity_ids ?? [])
        .map((id) => input.entities.get(id))
        .filter((e): e is Entity => Boolean(e));
      const sols = (input.solutionsByIssue.get(issue.id) ?? []) as readonly SolutionRead[];
      const rows = Math.max(anchored.length, sols.length, 1);
      const bandHeight = (rows - 1) * FLOW_ROW_HEIGHT;
      const issueY = y + bandHeight / 2;
      const issueCites = citationCount(issue.citations);
      issueYs.push(issueY);

      nodes.push({
        id: issueNodeId,
        type: "issueFlow",
        position: { x: FLOW_COLUMN_X.issue, y: issueY },
        data: {
          kind: "issue",
          label: issue.label,
          severity: issue.severity,
          citationsCount: issueCites,
          refId: issue.id,
        },
      });
      edges.push({
        id: `t:${section.id}->${issue.id}`,
        source: toolNode.id,
        target: issueNodeId,
        data: { citationsCount: issueCites, severity: issue.severity },
      });

      anchored.forEach((ent, idx) => {
        const nid = `entity:${section.id}:${issue.id}:${ent.id}`;
        nodes.push({
          id: nid,
          type: "entityFlow",
          position: { x: FLOW_COLUMN_X.entity, y: y + idx * FLOW_ROW_HEIGHT },
          data: { kind: "entity", label: ent.label, refId: ent.id },
        });
        edges.push({
          id: `e:${section.id}:${issue.id}->${ent.id}`,
          source: issueNodeId,
          target: nid,
          data: { citationsCount: issueCites, severity: issue.severity },
        });
      });

      sols.forEach((sol, idx) => {
        const nid = `solution:${section.id}:${issue.id}:${sol.id}`;
        const solCites = citationCount(sol.citations);
        nodes.push({
          id: nid,
          type: "solutionFlow",
          position: { x: FLOW_COLUMN_X.solution, y: y + idx * FLOW_ROW_HEIGHT },
          data: {
            kind: "solution",
            label: sol.label,
            status: sol.status ?? null,
            isDraft: input.draftSolutionIds.has(sol.id),
            citationsCount: solCites,
            refId: sol.id,
          },
        });
        edges.push({
          id: `s:${section.id}:${issue.id}->${sol.id}`,
          source: issueNodeId,
          target: nid,
          data: { citationsCount: solCites, severity: issue.severity },
        });
      });

      y += bandHeight + FLOW_ROW_HEIGHT + FLOW_GROUP_GAP;
    }

    const firstIssueY = issueYs[0] ?? y;
    const lastIssueY = issueYs[issueYs.length - 1] ?? firstIssueY;
    toolNode.position.y = (firstIssueY + lastIssueY) / 2;
    y += FLOW_GROUP_GAP;
  }

  return { nodes, edges };
}

function sortIssues(issues: readonly Issue[]): Issue[] {
  return [...issues].sort((a, b) => {
    const sr = severityRank(a.severity) - severityRank(b.severity);
    if (sr !== 0) return sr;
    return a.label.localeCompare(b.label, "zh-Hans-CN");
  });
}

function buildLegacyIssueSolutionFlowLayout(
  input: IssueSolutionFlowLayoutInput,
): IssueSolutionFlowLayoutResult {
  const sorted = sortIssues(input.issues ?? []);
  const nodes: IssueSolutionFlowNode[] = [];
  const edges: IssueSolutionFlowEdge[] = [];
  let y = 0;

  for (const issue of sorted) {
    const anchored = (issue.anchored_entity_ids ?? [])
      .map((id) => input.entities.get(id))
      .filter((e): e is Entity => Boolean(e));
    const sols = (input.solutionsByIssue.get(issue.id) ?? []) as readonly SolutionRead[];
    const rows = Math.max(anchored.length, sols.length, 1);
    const bandHeight = (rows - 1) * FLOW_ROW_HEIGHT;
    const issueY = y + bandHeight / 2;
    const issueCites = citationCount(issue.citations);

    nodes.push({
      id: `issue:${issue.id}`,
      type: "issueFlow",
      position: { x: FLOW_COLUMN_X.issue, y: issueY },
      data: {
        kind: "issue",
        label: issue.label,
        severity: issue.severity,
        citationsCount: issueCites,
        refId: issue.id,
      },
    });

    anchored.forEach((ent, idx) => {
      const nid = `entity:${issue.id}:${ent.id}`;
      nodes.push({
        id: nid,
        type: "entityFlow",
        position: { x: FLOW_COLUMN_X.entity, y: y + idx * FLOW_ROW_HEIGHT },
        data: { kind: "entity", label: ent.label, refId: ent.id },
      });
      edges.push({
        id: `e:${issue.id}->${ent.id}`,
        source: `issue:${issue.id}`,
        target: nid,
        data: { citationsCount: issueCites, severity: issue.severity },
      });
    });

    sols.forEach((sol, idx) => {
      const nid = `solution:${sol.id}`;
      const solCites = citationCount(sol.citations);
      nodes.push({
        id: nid,
        type: "solutionFlow",
        position: { x: FLOW_COLUMN_X.solution, y: y + idx * FLOW_ROW_HEIGHT },
        data: {
          kind: "solution",
          label: sol.label,
          status: sol.status ?? null,
          isDraft: input.draftSolutionIds.has(sol.id),
          citationsCount: solCites,
          refId: sol.id,
        },
      });
      edges.push({
        id: `s:${issue.id}->${sol.id}`,
        source: `issue:${issue.id}`,
        target: nid,
        data: { citationsCount: solCites, severity: issue.severity },
      });
    });

    y += bandHeight + FLOW_ROW_HEIGHT + FLOW_GROUP_GAP;
  }

  return { nodes, edges };
}
