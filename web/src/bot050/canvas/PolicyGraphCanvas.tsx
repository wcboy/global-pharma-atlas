import { useCallback, useEffect, useRef, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  applyNodeChanges,
  type Connection,
  type Edge,
  type EdgeTypes,
  type Node,
  type NodeChange,
  type NodeTypes,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import { requestDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { buildReactFlowSeedFromRenderModel } from "./buildReactFlowSeedFromRenderModel";
import { ContainmentEdge } from "./ContainmentEdge";
import { computeHighlightSets } from "./highlight";
import { MINIMAP_MAX_GRAPH_ELEMENTS } from "./canvasConstants";
import type { IssueAnchor } from "./issueVisuals";
import { savePositions, type PositionMap } from "./layout";
import { ReactFlowParentSectorLayer } from "./ParentSectorLayer";
import { parentSectorCenterFromNodes } from "./parentSectorGeometry";
import { PolicyEdge, PolicyEdgeLite } from "./PolicyEdge";
import { PolicyNode } from "./PolicyNode";
import type { PolicyNodeData } from "./types";
import { pointerIndicatesEntityGroupToggle } from "./pointerModifiers";
import { usePolicyGraphRenderModel } from "./usePolicyGraphRenderModel";

const nodeTypes: NodeTypes = { policy: PolicyNode };
const edgeTypes: EdgeTypes = {
  policy: PolicyEdge,
  policyLite: PolicyEdgeLite,
  containment: ContainmentEdge,
};

function issueAnchorsShallowEqual(a: readonly IssueAnchor[], b: readonly IssueAnchor[]): boolean {
  if (a === b) return true;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

export function PolicyGraphCanvas() {
  const store = usePolicyGraphStore();
  const model = usePolicyGraphRenderModel();
  const {
    activeSceneId,
    displayGraph,
    groups,
    selection,
    layoutNonce,
    anchorMaps,
    issueSelectionAnchorIds,
  } = model;
  const { entities, relations, containmentEdges: containmentPairs } = displayGraph;

  const [nodes, setNodes] = useNodesState<Node<PolicyNodeData>>([]);
  const [edges, setEdges] = useEdgesState<Edge>([]);
  const [sectorCenter, setSectorCenter] = useState<{ x: number; y: number } | null>(null);

  const positionsRef = useRef<PositionMap>({});
  // Slice M.4 — remember the last containment-pair set so subsequent
  // re-layouts can tell EXPAND (children added) from COLLAPSE (children
  // removed) from "unrelated edit" (no membership change). Drives the
  // spawn-from-parent animation + the brief highlight.
  const prevContainmentPairsRef = useRef<typeof containmentPairs>([]);

  // Re-derive layout ONLY when the underlying graph data or scene
  // changes. Selection clicks and issue mutations are handled by the
  // narrower effects below — they patch fields in place rather than
  // re-running dagre, so the user's manual drag positions survive
  // every other state mutation.
  useEffect(() => {
    const seed = buildReactFlowSeedFromRenderModel(model);
    if (!seed) {
      setNodes([]);
      setEdges([]);
      setSectorCenter(null);
      positionsRef.current = {};
      prevContainmentPairsRef.current = [];
      return;
    }

    const { mergedNodes: merged, baseEdges, positions } = seed;
    positionsRef.current = positions;
    setSectorCenter(
      model.layoutStrategy === "circle" ? parentSectorCenterFromNodes(merged) : null,
    );

    // Slice M.4 — diff containment pairs to classify the layout shift
    const prevPairs = prevContainmentPairsRef.current;
    const prevChildIds = new Set(prevPairs.map((p) => p.child));
    const newChildIds = new Set(containmentPairs.map((p) => p.child));
    const addedChildren = new Set(
      [...newChildIds].filter((id) => !prevChildIds.has(id)),
    );
    const isExpansion = addedChildren.size > 0;
    const isCollapse = newChildIds.size < prevChildIds.size;

    let cleanupTimer: ReturnType<typeof setTimeout> | null = null;

    if (isExpansion) {
      // Children spawn at their parent's final position so the
      // subsequent move-to-target reads as "fly out from parent".
      const childToParent = new Map(
        containmentPairs.map((p) => [p.child, p.parent]),
      );
      const targetPositions = new Map(merged.map((n) => [n.id, n.position]));
      const TRANSITION = "transform 320ms cubic-bezier(.2,.8,.2,1)";

      const initialNodes = merged.map((n) => {
        const transitioned: Node<PolicyNodeData> = {
          ...n,
          style: { ...(n.style ?? {}), transition: TRANSITION },
        };
        if (addedChildren.has(n.id)) {
          const parentId = childToParent.get(n.id);
          const parentPos = parentId ? targetPositions.get(parentId) : undefined;
          if (parentPos) {
            return {
              ...transitioned,
              position: parentPos,
              data: { ...n.data, recentlyExpanded: true },
            };
          }
        }
        return transitioned;
      });
      setNodes(initialNodes);
      setEdges(baseEdges);

      // Two rAFs so the browser commits the spawn position before we
      // patch in the target — without this the transition skips because
      // the from/to are reconciled into a single layout pass.
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          setNodes((curr) =>
            curr.map((n) => {
              if (!addedChildren.has(n.id)) return n;
              const target = targetPositions.get(n.id);
              return target ? { ...n, position: target } : n;
            }),
          );
        });
      });

      // After the animation window: drop the inline transition (so a
      // user drag stays snappy) and clear the highlight ring.
      cleanupTimer = setTimeout(() => {
        setNodes((curr) =>
          curr.map((n) => ({
            ...n,
            style: n.style
              ? { ...n.style, transition: undefined }
              : n.style,
            data: n.data?.recentlyExpanded
              ? { ...n.data, recentlyExpanded: false }
              : n.data,
          })),
        );
      }, 1200);
    } else if (isCollapse) {
      // Children themselves just unmount; nodes that were below them
      // (now occupying lower y values) glide up via the same transition.
      const TRANSITION = "transform 320ms cubic-bezier(.2,.8,.2,1)";
      setNodes(
        merged.map((n) => ({
          ...n,
          style: { ...(n.style ?? {}), transition: TRANSITION },
        })),
      );
      setEdges(baseEdges);
      cleanupTimer = setTimeout(() => {
        setNodes((curr) =>
          curr.map((n) => ({
            ...n,
            style: n.style
              ? { ...n.style, transition: undefined }
              : n.style,
          })),
        );
      }, 380);
    } else {
      setNodes(merged);
      setEdges(baseEdges);
    }

    prevContainmentPairsRef.current = containmentPairs;
    return () => {
      if (cleanupTimer) clearTimeout(cleanupTimer);
    };
    // anchorMaps is intentionally OMITTED — the seed pulls in the
    // current value once, then the dedicated anchor-refresh effect
    // patches it on subsequent mutations without re-running dagre.
    // layoutNonce is included so the auto-layout button forces a fresh
    // selected auto-layout pass after the store action wipes saved positions.
    // containmentPairs lets expand/collapse trigger the active layout strategy.
    // Intentionally omit `model`, `anchorMaps`, and draft sets: same contract
    // as the pre-refactor effect — topology keys drive dagre; anchors patch later.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    activeSceneId,
    entities,
    relations,
    containmentPairs,
    layoutNonce,
    model.layoutStrategy,
    setNodes,
    setEdges,
  ]);

  // Live-refresh issueAnchors with short-circuit. We MUST avoid
  // returning a fresh nodes array unless something actually changed —
  // a new ref triggers React Flow to reconcile and can interrupt an
  // in-progress drag, producing the "drag stops randomly" symptom.
  useEffect(() => {
    setNodes((current) => {
      let mutated = false;
      const next = current.map((n) => {
        const newAnchors = [...(anchorMaps.byEntity.get(n.id) ?? [])];
        const oldAnchors = n.data.issueAnchors ?? [];
        if (issueAnchorsShallowEqual(newAnchors, oldAnchors)) return n;
        mutated = true;
        return { ...n, data: { ...n.data, issueAnchors: newAnchors } };
      });
      return mutated ? next : current;
    });
    setEdges((current) => {
      let mutated = false;
      const next = current.map((e) => {
        const data = e.data as
          | ({ issueAnchors?: IssueAnchor[] } & Record<string, unknown>)
          | undefined;
        if (!data) return e;
        const newAnchors = [...(anchorMaps.byRelation.get(e.id) ?? [])];
        const oldAnchors = data.issueAnchors ?? [];
        if (issueAnchorsShallowEqual(newAnchors, oldAnchors)) return e;
        mutated = true;
        return { ...e, data: { ...data, issueAnchors: newAnchors } };
      });
      return mutated ? next : current;
    });
  }, [anchorMaps, setNodes, setEdges]);

  // Selection ring + Slice-I dimming, sharing one effect with the same
  // short-circuit. Without it, every pane click rebuilds the nodes
  // array and races React Flow's drag.
  useEffect(() => {
    const highlight = computeHighlightSets(selection, relations, groups, model.issues);
    setNodes((current) => {
      let mutated = false;
      const next = current.map((n) => {
        const shouldSelect =
          (selection.type === "entity" && selection.id === n.id) ||
          issueSelectionAnchorIds.entities.has(n.id);
        const shouldDim =
          highlight.nodes !== null && !highlight.nodes.has(n.id);
        const wasSelected = n.selected ?? false;
        const wasDimmed = n.data.isDimmed ?? false;
        if (wasSelected === shouldSelect && wasDimmed === shouldDim) return n;
        mutated = true;
        return {
          ...n,
          selected: shouldSelect,
          data: { ...n.data, isDimmed: shouldDim },
        };
      });
      return mutated ? next : current;
    });
    setEdges((current) => {
      let mutated = false;
      const next = current.map((e) => {
        // Containment edges (parent→child nesting links) are decorative;
        // never selected, never dimmed by the selection ring.
        if (e.type === "containment") return e;
        const shouldSelect =
          (selection.type === "relation" && selection.id === e.id) ||
          issueSelectionAnchorIds.relations.has(e.id);
        const shouldDim =
          highlight.edges !== null && !highlight.edges.has(e.id);
        const wasSelected = e.selected ?? false;
        const wasDimmed = e.data?.isDimmed ?? false;
        if (wasSelected === shouldSelect && wasDimmed === shouldDim) return e;
        mutated = true;
        return {
          ...e,
          selected: shouldSelect,
          data: e.data ? { ...e.data, isDimmed: shouldDim } : e.data,
        };
      });
      return mutated ? next : current;
    });
  }, [selection, issueSelectionAnchorIds, relations, groups, model.issues, setNodes, setEdges]);

  const handleNodesChange = useCallback(
    (changes: NodeChange<Node<PolicyNodeData>>[]) => {
      setNodes((current) => {
        const next = applyNodeChanges(changes, current);
        const positions: PositionMap = {};
        next.forEach((n) => {
          positions[n.id] = n.position;
        });
        positionsRef.current = positions;
        const draggedFinished = changes.some(
          (c) => c.type === "position" && c.dragging === false,
        );
        if (draggedFinished && activeSceneId) {
          savePositions(activeSceneId, positions);
        }
        return next;
      });
    },
    [setNodes, activeSceneId],
  );

  // Delete / Backspace deletes the current selection. Skipped while
  // focus is in an editable field so right-sidebar edits don't nuke
  // the selected entity mid-text.
  useEffect(() => {
    function isEditing(target: EventTarget | null): boolean {
      if (!(target instanceof HTMLElement)) return false;
      const tag = target.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
      return target.isContentEditable;
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        if (store.getState().relationLinkSourceEntityId) {
          event.preventDefault();
          store.getState().clearRelationLinkSource();
        }
        return;
      }
      if (event.key !== "Delete" && event.key !== "Backspace") return;
      if (isEditing(event.target)) return;
      const { selection: sel } = store.getState();
      if (!sel.type || !sel.id) return;
      event.preventDefault();
      const id = sel.id;
      void (async () => {
        const st = store.getState();
        if (sel.type === "entity") {
          const label = st.entities.get(id)?.label ?? id;
          const ok = await requestDeleteConfirm({
            title: "确认删除节点？",
            body: `将删除「${label}」及其参与的所有关系（级联）。`,
          });
          if (ok) void st.deleteEntity(id);
        } else if (sel.type === "relation") {
          const rel = st.relations.get(id);
          const ok = await requestDeleteConfirm({
            title: "确认删除关系？",
            body: rel ? `将删除「${rel.label}」。` : "将删除该关系。",
          });
          if (ok) void st.deleteRelation(id);
        } else {
          const grp = st.groups.get(id);
          const ok = await requestDeleteConfirm({
            title: "确认删除分组？",
            body: grp ? `将删除归属「${grp.label}」。` : "将删除该分组。",
          });
          if (ok) void st.deleteGroup(id);
        }
      })();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [store]);

  const handleConnect = useCallback(
    async (connection: Connection) => {
      if (!connection.source || !connection.target || !activeSceneId) return;
      try {
        const real = await store.getState().createRelation({
          src_id: connection.source,
          dst_id: connection.target,
          label: "新关系",
          interaction_type: "other",
          direction: "directed",
          scene_ids: [activeSceneId],
          created_via: "manual",
        });
        store.getState().setSelection({ type: "relation", id: real.id });
      } catch (err) {
        console.error("create relation failed", err);
      }
    },
    [store, activeSceneId],
  );

  if (nodes.length === 0) {
    return (
      <div className="flex h-full w-full items-center justify-center text-xs opacity-60">
        Select or create a scene with relations to render the policy graph.
      </div>
    );
  }

  return (
    <ReactFlowProvider>
      <div className="relative h-full w-full" data-testid="policy-graph-canvas">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes as unknown as EdgeTypes}
          onNodesChange={handleNodesChange}
          onConnect={handleConnect}
          fitView
          onlyRenderVisibleElements
          elevateNodesOnSelect={false}
          nodesDraggable
          nodesConnectable
          elementsSelectable
          onNodeClick={(event, node) => {
            if (pointerIndicatesEntityGroupToggle(event.nativeEvent)) {
              store.getState().toggleEntityForGroupSelection(node.id);
              return;
            }
            if (store.getState().relationLinkSourceEntityId) {
              void store.getState().completeRelationLinkToEntity(node.id);
              return;
            }
            store.getState().setSelection({ type: "entity", id: node.id });
          }}
          onEdgeClick={(_, edge) => {
            store.getState().setSelection({ type: "relation", id: edge.id });
          }}
          onPaneClick={() => {
            store.getState().clearRelationLinkSource();
            store.getState().setSelection({ type: null, id: null });
          }}
          proOptions={{ hideAttribution: false }}
        >
          <Background />
          <ReactFlowParentSectorLayer
            enabled={model.layoutStrategy === "circle"}
            nodes={nodes}
            containmentPairs={containmentPairs}
            center={sectorCenter}
          />
          <Controls showInteractive={false} />
          {nodes.length + edges.length <= MINIMAP_MAX_GRAPH_ELEMENTS ? (
            <MiniMap pannable zoomable />
          ) : null}
        </ReactFlow>
      </div>
    </ReactFlowProvider>
  );
}
