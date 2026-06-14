import { useSigma } from "@react-sigma/core";
import type Graph from "graphology";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type CSSProperties } from "react";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import { SIGMA_HTML_CARD_HEIGHT, SIGMA_HTML_CARD_WIDTH } from "./canvasConstants";
import { countAnchorsByResolutionNotes } from "./issueVisuals";
import type { HighlightSets } from "./highlight";
import { LAYOUT_NODE_WIDTH, VIEWPORT_NODE_HEIGHT } from "./layout";
import { topLeftFromNodeGraphCenter } from "./nodeGraphGeometry";
import { selectSigmaHtmlCardNodes } from "./sigmaHtmlCardSelection";
import {
  ACTOR_LABEL_CN,
  NODE_KIND_LABEL_CN,
  actorVisualFor,
  nodeVisualFor,
  themeMutedFillFor,
} from "./visuals";

export interface SigmaHtmlNodeCardsLayerProps {
  seed: ReactFlowGraphSeed;
  graphSyncKey: number;
  /** When set, dimming follows Slice-I highlight sets (e.g. group membership). */
  highlightSets?: HighlightSets | null;
}

function topLeftForNode(
  nodeId: string,
  seedPos: { x: number; y: number },
  graph: Graph,
): { x: number; y: number } {
  if (graph.hasNode(nodeId)) {
    return topLeftFromNodeGraphCenter({
      x: graph.getNodeAttribute(nodeId, "x") as number,
      y: graph.getNodeAttribute(nodeId, "y") as number,
    });
  }
  return seedPos;
}

/**
 * Sigma HTML node cards: padding, icon, badges, and title share one `layoutScale`
 * derived from the projected card size so zoom keeps the same proportions as the design reference.
 */
export function SigmaHtmlNodeCardsLayer({
  seed,
  graphSyncKey,
  highlightSets = null,
}: SigmaHtmlNodeCardsLayerProps) {
  const sigma = useSigma();
  const store = usePolicyGraphStore();
  const [renderTick, setTick] = useState(0);
  const bump = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    const cam = sigma.getCamera();
    const onChange = () => bump();
    cam.on("updated", onChange);
    sigma.on("resize", onChange);
    sigma.on("afterRender", onChange);
    onChange();
    return () => {
      cam.off("updated", onChange);
      sigma.off("resize", onChange);
      sigma.off("afterRender", onChange);
    };
  }, [sigma, bump, seed, graphSyncKey]);

  const htmlCardNodes = useMemo(
    () => selectSigmaHtmlCardNodes(seed.mergedNodes, highlightSets),
    [seed.mergedNodes, highlightSets],
  );

  const boxes = useMemo(() => {
      const graph = sigma.getGraph();
      return htmlCardNodes.map((n) => {
        const rfTl = topLeftForNode(n.id, n.position, graph);
        const cx = rfTl.x + LAYOUT_NODE_WIDTH / 2;
        const cy = rfTl.y + VIEWPORT_NODE_HEIGHT / 2;
        const relationshipScale = n.data.relationshipScale ?? 1;
        const graphWidth = SIGMA_HTML_CARD_WIDTH * relationshipScale;
        const graphHeight = SIGMA_HTML_CARD_HEIGHT * relationshipScale;
        const dtl = { x: cx - graphWidth / 2, y: cy - graphHeight / 2 };
        const p0 = sigma.graphToViewport({ x: dtl.x, y: dtl.y });
        const p1 = sigma.graphToViewport({
          x: dtl.x + graphWidth,
          y: dtl.y + graphHeight,
        });
      const left = Math.min(p0.x, p1.x);
      const top = Math.min(p0.y, p1.y);
      const width = Math.max(Math.abs(p1.x - p0.x), 1);
      const height = Math.max(Math.abs(p1.y - p0.y), 1);
      /** Matches on-screen card box; no floor — typography/icons stay proportional when zooming. */
      const layoutScale = Math.min(width / SIGMA_HTML_CARD_WIDTH, height / SIGMA_HTML_CARD_HEIGHT);
      const displayScale = Math.min(Math.max(layoutScale, 0.04), 3.5);
      return { id: n.id, left, top, width, height, displayScale, data: n.data };
    });
  // graphSyncKey/renderTick/highlightSets intentionally trigger re-projection:
  // sigma graph coordinates are read imperatively from sigma.getGraph().
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sigma, htmlCardNodes, graphSyncKey, renderTick, highlightSets]);

  return (
    <div
      className="pointer-events-none absolute inset-0 z-[12] overflow-hidden"
      aria-hidden="true"
    >
      {boxes.map(({ id, left, top, width, height, displayScale, data }) => {
        const entity = data.entity;
        const nodeKind = entity.node_kind ?? "actor";
        const isActor = nodeKind === "actor";
        const secondaryActorTypes = entity.secondary_actor_types ?? [];
        const subEntityCount = data.visibleSubEntityCount ?? entity.sub_entity_ids?.length ?? 0;
        const childrenExpanded = Boolean(data.childrenExpanded);
        const isParentNode = subEntityCount > 0;
        const visual = nodeVisualFor(nodeKind, entity.actor_type);
        const Icon = visual.icon;
        const headerLabel = isActor
          ? (ACTOR_LABEL_CN[entity.actor_type] ?? entity.actor_type)
          : (NODE_KIND_LABEL_CN[nodeKind] ?? nodeKind);
        const dimmed = highlightSets
          ? highlightSets.nodes !== null && !highlightSets.nodes.has(id)
          : Boolean(data.isDimmed);
        const anchors = data.issueAnchors ?? [];
        const { withNotes, withoutNotes, total } = countAnchorsByResolutionNotes(anchors);
        const preferIssue = anchors.find((a) => a.hasResolutionNotes) ?? anchors[0];
        const openIssueId = preferIssue?.issueId;

        /** Design-token px → screen px; all elements share `displayScale` so ratios stay like the reference card. */
        const fs = (designPx: number) =>
          `${Math.round(Math.max(0.4, designPx * displayScale) * 10) / 10}px`;

        const padX = fs(12);
        const padY = fs(10);
        const iconBox = Math.round(Math.max(2, 22 * displayScale));
        const iconGlyph = Math.round(Math.max(2, 13 * displayScale));

        const titleStyle: CSSProperties = {
          fontSize: fs(15),
          lineHeight: 1.3,
          display: "-webkit-box",
          WebkitLineClamp: 2,
          WebkitBoxOrient: "vertical",
          overflow: "hidden",
          overflowWrap: "anywhere",
          wordBreak: "break-word",
          textAlign: "left",
        };

        return (
          <div
            key={id}
            data-testid={`sigma-policy-node-${id}`}
            data-parent-node={isParentNode ? "true" : "false"}
            className={[
              "pointer-events-none absolute flex flex-col overflow-hidden border bg-white text-left shadow-sm dark:bg-slate-900",
              data.isDraft
                ? "border-dashed border-violet-400/80 bg-violet-50/50 dark:bg-violet-950/20"
                : "border-slate-200 dark:border-slate-700",
              dimmed ? "opacity-30 saturate-50" : "",
            ].join(" ")}
            style={{
              left,
              top,
              width,
              height,
              borderRadius: fs(8),
              borderLeftColor: visual.color,
              borderLeftWidth: Math.max(1, Math.round(5 * displayScale)),
              backgroundColor:
                !data.isDraft && isParentNode ? themeMutedFillFor(visual.color) : undefined,
            }}
          >
            <div
              className="flex h-full min-h-0 flex-col"
              style={{ padding: `${padY} ${padX}` }}
            >
              <div className="flex shrink-0 items-start justify-between" style={{ gap: fs(8) }}>
                <div className="flex min-w-0 flex-1 items-center" style={{ gap: fs(8) }}>
                  <span
                    className="inline-flex shrink-0 items-center justify-center text-white"
                    style={{
                      borderRadius: fs(4),
                      backgroundColor: visual.color,
                      width: iconBox,
                      height: iconBox,
                      minWidth: iconBox,
                      minHeight: iconBox,
                    }}
                  >
                    <Icon
                      className="shrink-0 text-white"
                      aria-hidden
                      style={{ width: iconGlyph, height: iconGlyph }}
                    />
                  </span>
                  <span
                    className="truncate font-semibold text-white"
                    style={{
                      borderRadius: fs(4),
                      backgroundColor: visual.color,
                      fontSize: fs(12),
                      padding: `${fs(3)} ${fs(7)}`,
                      maxWidth: "78%",
                    }}
                  >
                    {headerLabel}
                  </span>
                </div>
                {total > 0 ? (
                  <button
                    type="button"
                    title={`共 ${total} 个问题：${withNotes} 条含解决思路备注，${withoutNotes} 条暂无备注`}
                    className="pointer-events-auto cursor-pointer shrink-0 border border-slate-200/95 bg-white/98 font-bold tabular-nums shadow-sm dark:border-slate-600 dark:bg-slate-900/98"
                    style={{
                      borderRadius: fs(6),
                      fontSize: fs(14),
                      lineHeight: 1.15,
                      padding: `${fs(4)} ${fs(8)}`,
                    }}
                    onClick={(e) => {
                      e.stopPropagation();
                      if (openIssueId) store.getState().setSelection({ type: "issue", id: openIssueId });
                    }}
                  >
                    <span className="text-sky-600 dark:text-sky-400">{withNotes}</span>
                    <span
                      className="font-semibold text-slate-400 dark:text-slate-500"
                      style={{ marginInline: fs(2) }}
                    >
                      /
                    </span>
                    <span className="text-red-600 dark:text-red-400">{withoutNotes}</span>
                    <span
                      className="font-semibold text-slate-400 dark:text-slate-500"
                      style={{ marginInline: fs(2) }}
                    >
                      /
                    </span>
                    <span className="font-semibold text-slate-600 dark:text-slate-300">{total}</span>
                  </button>
                ) : null}
              </div>

              <div className="flex min-h-0 flex-1 flex-col justify-center" style={{ marginTop: fs(6) }}>
                <div
                  className="font-semibold text-slate-800 dark:text-slate-100"
                  style={titleStyle}
                  title={entity.label}
                >
                  {entity.label}
                </div>
              </div>

              {subEntityCount > 0 || (isActor && secondaryActorTypes.length > 0) ? (
                <div
                  className="mt-auto flex min-w-0 shrink-0 flex-col"
                  style={{ gap: fs(5), paddingTop: fs(6) }}
                >
                  {subEntityCount > 0 ? (
                    <button
                      type="button"
                      aria-label={childrenExpanded ? "折叠子实体" : "展开子实体"}
                      aria-expanded={childrenExpanded}
                      title={
                        childrenExpanded
                          ? `折叠 ${subEntityCount} 个子实体（关系将回到父节点）`
                          : `展开 ${subEntityCount} 个子实体`
                      }
                      className="pointer-events-auto inline-flex w-fit cursor-pointer items-center border font-semibold text-slate-500 transition hover:border-slate-300 hover:bg-slate-50 hover:text-slate-800 dark:border-slate-700 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
                      style={{
                        borderRadius: fs(4),
                        fontSize: fs(10),
                        gap: fs(2),
                        padding: `${fs(2)} ${fs(5)}`,
                      }}
                      onClick={(e) => {
                        e.stopPropagation();
                        store.getState().toggleParentExpanded(entity.id);
                      }}
                    >
                      {childrenExpanded ? (
                        <ChevronDown
                          aria-hidden
                          className="shrink-0"
                          style={{ width: fs(11), height: fs(11) }}
                        />
                      ) : (
                        <ChevronRight
                          aria-hidden
                          className="shrink-0"
                          style={{ width: fs(11), height: fs(11) }}
                        />
                      )}
                      {subEntityCount} 子实体
                    </button>
                  ) : null}
                  {isActor && secondaryActorTypes.length > 0 ? (
                    <div className="flex min-w-0 flex-wrap" style={{ gap: fs(5) }}>
                      {secondaryActorTypes.map((t) => {
                        const v = actorVisualFor(t);
                        const lab = ACTOR_LABEL_CN[t] ?? t;
                        return (
                          <span
                            key={t}
                            title={`次要分类:${lab}`}
                            className="truncate border font-semibold"
                            style={{
                              borderRadius: fs(3),
                              borderColor: v.color,
                              color: v.color,
                              fontSize: fs(10),
                              padding: `${fs(2)} ${fs(5)}`,
                            }}
                          >
                            {lab}
                          </span>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}
