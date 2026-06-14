import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type EdgeTypes,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import { useMemo } from "react";
import { useStore } from "zustand";
import { X } from "lucide-react";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { mergeIssueSolutions } from "../sidebar-right/issueSolutions";
import { buildPolicyToolIssueSections } from "../sidebar-right/policyToolIssues";
import type { Severity } from "../store/types";
import type { components } from "../types/api";
import {
  buildIssueSolutionFlowLayout,
  type EntityFlowNodeData,
  type IssueFlowNodeData,
  type PolicyToolFlowNodeData,
  type SolutionFlowNodeData,
} from "./issueSolutionFlowLayout";

type SolutionRead = components["schemas"]["SolutionRead"];

const SEVERITY_BORDER: Record<Severity, string> = {
  critical: "border-red-500 ring-red-500/40",
  high: "border-orange-500 ring-orange-500/40",
  medium: "border-amber-500 ring-amber-500/40",
  low: "border-sky-500 ring-sky-500/40",
};

const SEVERITY_BG: Record<Severity, string> = {
  critical: "bg-red-50 dark:bg-red-950/40",
  high: "bg-orange-50 dark:bg-orange-950/40",
  medium: "bg-amber-50 dark:bg-amber-950/40",
  low: "bg-sky-50 dark:bg-sky-950/40",
};

const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "致命",
  high: "严重",
  medium: "一般",
  low: "轻微",
};

function PolicyToolFlowNodeView({ data }: NodeProps<Node<PolicyToolFlowNodeData>>) {
  const base = data.isUnmatched
    ? "border-slate-300 bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
    : "border-teal-400 bg-teal-50 dark:border-teal-700 dark:bg-teal-950/40";
  return (
    <div className={`min-w-[240px] max-w-[260px] rounded-md border-2 px-3 py-2 text-xs shadow-sm ${base}`}>
      <Handle type="source" position={Position.Right} className="!h-1 !w-1 !border-0 !bg-transparent" />
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-wide opacity-70">
          {data.isUnmatched ? "未匹配" : "政策工具"}
        </span>
        <span className="text-[10px] opacity-60">{data.issueCount} 问题</span>
      </div>
      <p className="mt-1 font-semibold leading-snug text-slate-900 dark:text-slate-100">{data.label}</p>
    </div>
  );
}

function IssueFlowNodeView({ data }: NodeProps<Node<IssueFlowNodeData>>) {
  return (
    <div
      className={[
        "min-w-[260px] max-w-[280px] rounded-md border-2 px-3 py-2 text-xs shadow-sm ring-1",
        SEVERITY_BORDER[data.severity],
        SEVERITY_BG[data.severity],
      ].join(" ")}
    >
      <Handle type="target" position={Position.Left} className="!h-1 !w-1 !border-0 !bg-transparent" />
      <Handle type="source" position={Position.Right} className="!h-1 !w-1 !border-0 !bg-transparent" />
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-wide opacity-70">{SEVERITY_LABEL[data.severity]}</span>
        <span className="text-[10px] opacity-50">{data.citationsCount} 锚</span>
      </div>
      <p className="mt-1 font-semibold leading-snug text-slate-900 dark:text-slate-100">{data.label}</p>
    </div>
  );
}

function EntityFlowNodeView({ data }: NodeProps<Node<EntityFlowNodeData>>) {
  return (
    <div className="min-w-[200px] max-w-[220px] rounded-md border border-slate-300 bg-white px-3 py-2 text-xs shadow-sm dark:border-slate-700 dark:bg-slate-900">
      <Handle type="target" position={Position.Left} className="!h-1 !w-1 !border-0 !bg-transparent" />
      <span className="text-[10px] uppercase tracking-wide opacity-60">实体</span>
      <p className="mt-1 leading-snug text-slate-800 dark:text-slate-200">{data.label}</p>
    </div>
  );
}

function SolutionFlowNodeView({ data }: NodeProps<Node<SolutionFlowNodeData>>) {
  const borderClass = data.isDraft
    ? "border-dashed border-slate-400 bg-slate-50 dark:border-slate-500 dark:bg-slate-800/60"
    : "border-emerald-400 bg-emerald-50 dark:border-emerald-600 dark:bg-emerald-950/40";
  return (
    <div className={`min-w-[220px] max-w-[240px] rounded-md border-2 px-3 py-2 text-xs shadow-sm ${borderClass}`}>
      <Handle type="target" position={Position.Left} className="!h-1 !w-1 !border-0 !bg-transparent" />
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-wide opacity-70">
          {data.isDraft ? "草稿" : "方案"}
        </span>
        {data.status ? (
          <span className="text-[10px] opacity-60">{data.status}</span>
        ) : null}
      </div>
      <p className="mt-1 font-medium leading-snug text-slate-900 dark:text-slate-100">{data.label}</p>
      {data.citationsCount > 0 ? (
        <p className="mt-0.5 text-[10px] opacity-60">{data.citationsCount} 锚</p>
      ) : null}
    </div>
  );
}

const NODE_TYPES: NodeTypes = {
  policyToolFlow: PolicyToolFlowNodeView as unknown as NodeTypes["default"],
  issueFlow: IssueFlowNodeView as unknown as NodeTypes["default"],
  entityFlow: EntityFlowNodeView as unknown as NodeTypes["default"],
  solutionFlow: SolutionFlowNodeView as unknown as NodeTypes["default"],
};

const EDGE_TYPES: EdgeTypes = {};

function severityStroke(s: Severity | undefined): string {
  switch (s) {
    case "critical":
      return "#dc2626";
    case "high":
      return "#ea580c";
    case "medium":
      return "#d97706";
    case "low":
    default:
      return "#0284c7";
  }
}

interface IssueSolutionFlowViewProps {
  onClose?: () => void;
}

/**
 * Policy tool -> issue -> anchored entity -> solution DAG for the active scene.
 * Layout positions are stable, nodes are non-draggable, and selection still
 * works so the user can click through an issue/entity/policy tool to inspect it.
 */
export function IssueSolutionFlowView({ onClose }: IssueSolutionFlowViewProps) {
  const store = usePolicyGraphStore();
  // Read Map / Set references straight from the store — these are stable
  // identities unless the store actually mutates them. Deriving an array
  // *inside* a zustand selector (e.g. Array.from) returns a fresh ref on
  // every snapshot and breaks useSyncExternalStore's cached-snapshot
  // contract, which manifests as React Flow's StoreUpdater hitting
  // "Maximum update depth exceeded".
  const issuesMap = useStore(store, (s) => s.issues);
  const entities = useStore(store, (s) => s.entities);
  const relations = useStore(store, (s) => s.relations);
  const draftSolutionById = useStore(store, (s) => s.draftSolutionById);
  const tombstoned = useStore(store, (s) => s.tombstonedSolutionIds);
  const replaced = useStore(store, (s) => s.replacedSolutionIds);
  const tombstonedIssues = useStore(store, (s) => s.tombstonedIssueIds);
  const replacedIssues = useStore(store, (s) => s.replacedIssueIds);
  const draftSolutionIds = useStore(store, (s) => s.draftSolutionIds);
  const issues = useMemo(
    () =>
      Array.from(issuesMap.values()).filter(
        (issue) => !tombstonedIssues.has(issue.id) && !replacedIssues.has(issue.id),
      ),
    [issuesMap, tombstonedIssues, replacedIssues],
  );

  const layout = useMemo(() => {
    const solutionsByIssue = new Map<string, SolutionRead[]>();
    for (const issue of issues) {
      solutionsByIssue.set(issue.id, mergeIssueSolutions(issue, draftSolutionById, tombstoned, replaced));
    }
    const policyToolSections = buildPolicyToolIssueSections({ entities, relations, issues });
    return buildIssueSolutionFlowLayout({
      policyToolSections,
      entities,
      solutionsByIssue,
      draftSolutionIds,
    });
  }, [issues, entities, relations, draftSolutionById, tombstoned, replaced, draftSolutionIds]);

  const rfNodes: Node[] = useMemo(
    () => layout.nodes.map((n) => ({ ...n, draggable: false })),
    [layout.nodes],
  );
  const rfEdges: Edge[] = useMemo(
    () =>
      layout.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        style: {
          stroke: severityStroke(e.data.severity),
          strokeWidth: Math.min(1 + e.data.citationsCount * 0.5, 4),
        },
        label: e.data.citationsCount > 0 ? `${e.data.citationsCount}` : undefined,
        labelStyle: { fontSize: 10, fill: "#475569" },
      })),
    [layout.edges],
  );

  if (issues.length === 0) {
    return (
      <div className="flex h-full w-full items-center justify-center text-xs opacity-60" data-testid="issue-solution-flow-empty">
        当前 scene 暂无问题节点。请先在右侧问题面板新增 issue，或选择一个 scene。
      </div>
    );
  }

  return (
    <ReactFlowProvider>
      <div className="relative h-full w-full" data-testid="issue-solution-flow">
        <ReactFlow
          nodes={rfNodes}
          edges={rfEdges}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          fitView
          fitViewOptions={{ padding: 0.15 }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable
          onNodeClick={(_, node) => {
            const data = node.data as { kind?: "policyTool" | "issue" | "entity" | "solution"; refId?: string | null };
            if (!data.kind || !data.refId) return;
            if (data.kind === "issue") {
              store.getState().setSelection({ type: "issue", id: data.refId });
            } else if (data.kind === "entity" || data.kind === "policyTool") {
              store.getState().setSelection({ type: "entity", id: data.refId });
            }
          }}
          proOptions={{ hideAttribution: false }}
        >
          <Background />
          <Controls showInteractive={false} />
          <MiniMap pannable zoomable />
        </ReactFlow>
        <header className="pointer-events-none absolute left-3 top-3 z-10 flex items-center gap-2 rounded-md border border-black/10 bg-white/90 px-2.5 py-1.5 text-[11px] shadow-sm dark:border-white/10 dark:bg-slate-950/90">
          <span className="font-semibold">政策工具 → 问题 → 实体 → 解决思路 链路图</span>
          <span className="opacity-60">
            {layout.nodes.filter((n) => n.type === "policyToolFlow").length} 工具 · {issues.length} 问题 · {layout.nodes.filter((n) => n.type === "solutionFlow").length} 方案
          </span>
          {onClose ? (
            <button
              type="button"
              aria-label="Close issue-solution flow view"
              title="返回主图谱视图"
              onClick={onClose}
              className="pointer-events-auto inline-flex h-6 w-6 items-center justify-center rounded text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            >
              <X className="h-3.5 w-3.5" aria-hidden />
            </button>
          ) : null}
        </header>
      </div>
    </ReactFlowProvider>
  );
}
