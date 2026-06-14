import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { AlertTriangle, ChevronDown, ChevronRight, Sparkles, X } from "lucide-react";
import { memo } from "react";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { highestSeverity, severityVisualFor } from "./issueVisuals";
import type { PolicyNodeData } from "./types";
import {
  ACTOR_LABEL_CN,
  NODE_KIND_LABEL_CN,
  actorVisualFor,
  nodeVisualFor,
  themeMutedFillFor,
} from "./visuals";

type PolicyFlowNode = Node<PolicyNodeData, "policy">;

// Slice L.3 — encode subEntityCount as a 4-step thickness on the
// collapsed parent card. Bucketed (not linear) because the user reads
// magnitude, not exact count, off the stack; the bottom-right badge
// carries the precise number when needed.
function stackLayersForCount(count: number): number {
  if (count <= 0) return 0;
  if (count === 1) return 1;
  if (count <= 3) return 2;
  if (count <= 7) return 3;
  return 4;
}

function PolicyNodeInner({ data, selected, isConnectable }: NodeProps<PolicyFlowNode>) {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const {
    entity,
    narrativeCount,
    issueAnchors = [],
    isDraft = false,
    isDimmed = false,
    recentlyExpanded = false,
    childrenExpanded = false,
    relationshipScale = 1,
    relationshipSizeTier = 1,
    relationshipDegree = 0,
    visibleSubEntityCount,
  } = data;
  const nodeKind = entity.node_kind ?? "actor";
  const isActor = nodeKind === "actor";
  const visual = nodeVisualFor(nodeKind, entity.actor_type);
  const Icon = visual.icon;
  const aliasCount = entity.aliases?.length ?? 0;
  const subEntityCount = visibleSubEntityCount ?? entity.sub_entity_ids?.length ?? 0;
  const isExpanded = childrenExpanded;
  // Header chip — for actors show the actor_type label; for non-actor
  // nodes (instrument / platform) show the node_kind label so the
  // category is legible without staring at the icon.
  const headerLabel = isActor
    ? (ACTOR_LABEL_CN[entity.actor_type] ?? entity.actor_type)
    : (NODE_KIND_LABEL_CN[nodeKind] ?? nodeKind);
  const topSeverity = highestSeverity(issueAnchors);
  const severityVisual = topSeverity ? severityVisualFor(topSeverity) : null;
  const stackLayers = isExpanded ? 0 : stackLayersForCount(subEntityCount);
  const isParentNode = subEntityCount > 0;
  const parentTint = isParentNode ? themeMutedFillFor(visual.color) : undefined;
  const parentStackTint = isParentNode ? themeMutedFillFor(visual.color, 0.22, 0.94) : undefined;

  return (
    <div
      className="relative w-52"
      data-relationship-tier={relationshipSizeTier}
      data-relationship-degree={relationshipDegree}
      style={{
        transform: `scale(${relationshipScale})`,
        transformOrigin: "center",
      }}
    >
    {stackLayers > 0
      ? Array.from({ length: stackLayers }, (_, i) => {
          // Layers further from the front sit deeper down/right and a
          // bit dimmer. i=0 is closest to front (subtle), i=stackLayers-1
          // is the back-most.
          const offset = (i + 1) * 3;
          const opacity = 1 - (i + 1) * 0.12;
          return (
            <div
              key={`shadow-${i}`}
              data-testid="stack-shadow"
              aria-hidden
              className="pointer-events-none absolute inset-0 rounded-lg border border-slate-200 bg-white shadow-sm dark:border-slate-700 dark:bg-slate-900"
              style={{
                transform: `translate(${offset}px, ${offset}px)`,
                zIndex: -1 - i,
                opacity,
                backgroundColor: parentStackTint,
                borderLeftColor: visual.color,
                borderLeftWidth: 4,
              }}
            />
          );
        })
      : null}
    <div
      data-testid={`policy-node-${entity.id}`}
      data-selected={selected ? "true" : "false"}
      data-draft={isDraft ? "true" : "false"}
      data-dimmed={isDimmed ? "true" : "false"}
      data-parent-node={isParentNode ? "true" : "false"}
      data-recently-expanded={recentlyExpanded ? "true" : "false"}
      title={isDraft ? "草稿（来自图谱助手）— 等待用户提交" : undefined}
      className={[
        "group relative w-52 overflow-visible rounded-lg border bg-white shadow-sm transition dark:bg-slate-900",
        selected ? "ring-2 ring-offset-1 ring-sky-400" : "border-slate-200 dark:border-slate-700",
        severityVisual && !selected ? `ring-2 ${severityVisual.ring}` : "",
        isDraft ? "border-dashed border-violet-400 bg-violet-50/40 opacity-90 dark:bg-violet-950/20" : "",
        isDimmed && !selected ? "opacity-30 saturate-50" : "",
        // Slice M.4 — pulse-ring for ~1.2s after a parent expands so
        // the eye lands on freshly-revealed children. Lives alongside
        // the selection ring without conflict (different color).
        recentlyExpanded && !selected
          ? "ring-2 ring-offset-1 ring-violet-400 animate-pulse"
          : "",
      ].join(" ")}
      style={{
        borderLeftColor: visual.color,
        borderLeftWidth: 4,
        backgroundColor: !isDraft ? parentTint : undefined,
      }}
    >
      <button
        type="button"
        aria-label={`删除节点 ${entity.label}`}
        title="删除该节点（级联清除该节点参与的所有关系）"
        className="nodrag pointer-events-auto absolute -right-2 -top-2 z-10 hidden h-5 w-5 items-center justify-center rounded-full border border-red-500 bg-white text-red-600 shadow-sm transition hover:bg-red-500 hover:text-white group-hover:flex"
        onClick={(event) => {
          event.stopPropagation();
          void (async () => {
            const ok = await requestDeleteConfirm({
              title: "确认删除节点？",
              body: `将删除「${entity.label}」及其参与的所有关系（级联）。`,
            });
            if (ok) void store.getState().deleteEntity(entity.id);
          })();
        }}
      >
        <X className="h-3 w-3" aria-hidden />
      </button>
      {stackLayers > 0 ? (
        <span
          data-testid="sub-entity-count-badge"
          aria-label={`${subEntityCount} 个子实体`}
          title={`${subEntityCount} 个子实体(折叠)`}
          className="pointer-events-none absolute -right-2 -bottom-2 z-10 flex h-5 min-w-5 items-center justify-center gap-0.5 rounded-full bg-slate-700 px-1 text-[10px] font-semibold text-white shadow-sm dark:bg-slate-600"
        >
          {isDraft ? <Sparkles className="h-2.5 w-2.5" aria-hidden /> : null}
          {subEntityCount}
        </span>
      ) : isDraft ? (
        <span
          aria-hidden
          className="pointer-events-none absolute -right-2 -bottom-2 z-10 flex h-5 w-5 items-center justify-center rounded-full bg-violet-500 text-white shadow-sm"
          title="草稿中"
        >
          <Sparkles className="h-3 w-3" aria-hidden />
        </span>
      ) : null}
      {severityVisual ? (
        <button
          type="button"
          aria-label={`查看锚定到 ${entity.label} 的问题（${issueAnchors.length} 条）`}
          title={issueAnchors.map((a) => `[${severityVisualFor(a.severity).label}] ${a.label}`).join("\n")}
          className="nodrag pointer-events-auto absolute -left-2 -top-2 z-10 flex h-5 min-w-5 items-center justify-center gap-0.5 rounded-full px-1 text-[10px] font-bold text-white shadow-sm"
          style={{ backgroundColor: severityVisual.color }}
          onClick={(event) => {
            event.stopPropagation();
            store
              .getState()
              .setSelection({ type: "issue", id: issueAnchors[0].issueId });
          }}
        >
          <AlertTriangle className="h-2.5 w-2.5" aria-hidden />
          {issueAnchors.length > 1 ? issueAnchors.length : null}
        </button>
      ) : null}
      <Handle
        type="target"
        position={Position.Left}
        isConnectable={isConnectable}
        className="!h-2.5 !w-2.5 !border-2 !border-white !bg-slate-400"
      />
      <div className="px-3 py-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-white"
            style={{ backgroundColor: visual.color }}
          >
            <Icon aria-hidden className="h-3 w-3" />
          </span>
          <span
            className="rounded px-1.5 py-0.5 text-[10px] font-medium text-white"
            style={{ backgroundColor: visual.color }}
          >
            {headerLabel}
          </span>
          {isActor && (entity.secondary_actor_types ?? []).map((t) => {
            const v = actorVisualFor(t);
            const label = ACTOR_LABEL_CN[t] ?? t;
            return (
              <span
                key={t}
                title={`次要分类:${label}`}
                className="rounded border px-1 py-0.5 text-[9px] font-medium"
                style={{ borderColor: v.color, color: v.color }}
              >
                +{label}
              </span>
            );
          })}
        </div>
        <div className="mt-1.5 truncate text-sm font-semibold text-slate-900 dark:text-slate-100">
          {entity.label}
        </div>
        {entity.description_short ? (
          <p className="mt-1 line-clamp-2 text-xs leading-snug text-slate-500 dark:text-slate-400">
            {entity.description_short}
          </p>
        ) : null}
        {(aliasCount > 0 ||
          subEntityCount > 0 ||
          (typeof narrativeCount === "number" && narrativeCount > 0)) && (
          <div className="mt-1.5 flex items-center gap-2 text-[10px] text-slate-400">
            {aliasCount > 0 ? <span>{aliasCount} 别名</span> : null}
            {subEntityCount > 0 ? (
              <button
                type="button"
                aria-label={isExpanded ? "折叠子实体" : "展开子实体"}
                aria-expanded={isExpanded}
                title={
                  isExpanded
                    ? `折叠 ${subEntityCount} 个子实体（关系将回到父节点）`
                    : `展开 ${subEntityCount} 个子实体`
                }
                className="nodrag inline-flex items-center gap-0.5 rounded px-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                onClick={(event) => {
                  event.stopPropagation();
                  store.getState().toggleParentExpanded(entity.id);
                }}
              >
                {isExpanded ? (
                  <ChevronDown className="h-3 w-3" aria-hidden />
                ) : (
                  <ChevronRight className="h-3 w-3" aria-hidden />
                )}
                {subEntityCount} 子实体
              </button>
            ) : null}
            {typeof narrativeCount === "number" && narrativeCount > 0 ? (
              <span>{narrativeCount} 笔记</span>
            ) : null}
          </div>
        )}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        isConnectable={isConnectable}
        className="!h-2.5 !w-2.5 !border-2 !border-white !bg-slate-400"
      />
    </div>
    </div>
  );
}

function policyNodePropsEqual(
  prev: NodeProps<PolicyFlowNode>,
  next: NodeProps<PolicyFlowNode>,
): boolean {
  if (prev.id !== next.id || prev.selected !== next.selected || prev.isConnectable !== next.isConnectable) {
    return false;
  }
  const a = prev.data;
  const b = next.data;
  if (a.entity !== b.entity) return false;
  if (a.narrativeCount !== b.narrativeCount) return false;
  if (a.isDraft !== b.isDraft) return false;
  if (a.isDimmed !== b.isDimmed) return false;
  if (a.recentlyExpanded !== b.recentlyExpanded) return false;
  if (a.childrenExpanded !== b.childrenExpanded) return false;
  const aa = a.issueAnchors ?? [];
  const ba = b.issueAnchors ?? [];
  if (aa.length !== ba.length) return false;
  for (let i = 0; i < aa.length; i += 1) {
    if (aa[i] !== ba[i]) return false;
  }
  return true;
}

export const PolicyNode = memo(PolicyNodeInner, policyNodePropsEqual);
