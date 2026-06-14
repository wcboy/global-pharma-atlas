import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  type Edge,
  type EdgeProps,
} from "@xyflow/react";
import { memo } from "react";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { highestSeverity, severityVisualFor } from "./issueVisuals";
import { edgeStyleFor } from "./policyEdgeStyle";
import type { PolicyEdgeData } from "./types";

type PolicyFlowEdge = Edge<PolicyEdgeData, "policy">;

/**
 * Dense graphs: same stroke/marker as {@link PolicyEdge} but no
 * EdgeLabelRenderer — hundreds of portal-hosted labels tank FPS.
 */
function PolicyEdgeLiteInner(props: EdgeProps<PolicyFlowEdge>) {
  const relation = props.data?.relation;
  const isDraft = props.data?.isDraft ?? false;
  const isDimmed = props.data?.isDimmed ?? false;
  const [edgePath] = getBezierPath(props);
  if (!relation) {
    return <BaseEdge path={edgePath} markerEnd={props.markerEnd} />;
  }
  return (
    <g>
      <title>{relation.label}</title>
      <BaseEdge path={edgePath} markerEnd={props.markerEnd} style={edgeStyleFor(relation, isDraft, isDimmed)} />
    </g>
  );
}

function PolicyEdgeInner(props: EdgeProps<PolicyFlowEdge>) {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const relation = props.data?.relation;
  const issueAnchors = props.data?.issueAnchors ?? [];
  const isDraft = props.data?.isDraft ?? false;
  const isDimmed = props.data?.isDimmed ?? false;
  const [edgePath, labelX, labelY] = getBezierPath(props);

  if (!relation) {
    return <BaseEdge path={edgePath} markerEnd={props.markerEnd} />;
  }
  const selectedRelation = relation;
  const topSeverity = highestSeverity(issueAnchors);
  const severityVisual = topSeverity ? severityVisualFor(topSeverity) : null;

  function selectRelation() {
    store.getState().setSelection({ type: "relation", id: selectedRelation.id });
  }

  return (
    <>
      <g
        data-testid={`policy-edge-${selectedRelation.id}`}
        onClick={(event) => {
          event.stopPropagation();
          selectRelation();
        }}
      >
        <BaseEdge path={edgePath} markerEnd={props.markerEnd} style={edgeStyleFor(relation, isDraft, isDimmed)} />
      </g>
      <EdgeLabelRenderer>
        <div
          className={[
            "nodrag nopan group pointer-events-auto absolute flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] shadow-sm",
            isDraft
              ? "border border-dashed border-violet-400 bg-violet-50/95 text-violet-800 dark:bg-violet-950/40 dark:text-violet-200"
              : "bg-white/95 text-slate-700 dark:bg-slate-900/95 dark:text-slate-200",
          ].join(" ")}
          style={{
            transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            opacity: isDimmed ? 0.25 : 1,
          }}
          title={isDraft ? "草稿（来自图谱助手）— 等待用户提交" : undefined}
        >
          {isDraft ? <span aria-hidden>✨</span> : null}
          {severityVisual ? (
            <span
              aria-hidden
              title={issueAnchors
                .map((a) => `[${severityVisualFor(a.severity).label}] ${a.label}`)
                .join("\n")}
              className="inline-block h-2 w-2 shrink-0 rounded-full"
              style={{ backgroundColor: severityVisual.color }}
            />
          ) : null}
          <span
            className="cursor-pointer"
            onClick={(event) => {
              event.stopPropagation();
              selectRelation();
            }}
          >
            {relation.label}
          </span>
          <button
            type="button"
            aria-label={`删除关系 ${relation.label}`}
            title="删除这条关系"
            className="ml-0.5 hidden h-3.5 w-3.5 items-center justify-center rounded-full text-red-500 transition hover:bg-red-500 hover:text-white group-hover:flex"
            onClick={(event) => {
              event.stopPropagation();
              void (async () => {
                const ok = await requestDeleteConfirm({
                  title: "确认删除关系？",
                  body: `将删除「${selectedRelation.label}」。`,
                });
                if (ok) void store.getState().deleteRelation(selectedRelation.id);
              })();
            }}
          >
            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" aria-hidden>
              <path
                d="M3 3 L9 9 M9 3 L3 9"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
          </button>
        </div>
      </EdgeLabelRenderer>
    </>
  );
}

function policyEdgePropsEqual(a: EdgeProps<PolicyFlowEdge>, b: EdgeProps<PolicyFlowEdge>): boolean {
  if (a.id !== b.id || a.selected !== b.selected) return false;
  if (
    a.sourceX !== b.sourceX ||
    a.sourceY !== b.sourceY ||
    a.targetX !== b.targetX ||
    a.targetY !== b.targetY ||
    a.sourcePosition !== b.sourcePosition ||
    a.targetPosition !== b.targetPosition
  ) {
    return false;
  }
  if (a.markerEnd !== b.markerEnd) return false;
  return a.data === b.data;
}

export const PolicyEdge = memo(PolicyEdgeInner, policyEdgePropsEqual);
export const PolicyEdgeLite = memo(PolicyEdgeLiteInner, policyEdgePropsEqual);
