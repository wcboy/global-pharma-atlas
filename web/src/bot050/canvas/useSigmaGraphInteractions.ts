import { useRegisterEvents, useSigma } from "@react-sigma/core";
import { useEffect, useRef } from "react";
import { requestDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { savePositions, type PositionMap } from "./layout";
import { topLeftFromNodeGraphCenter } from "./nodeGraphGeometry";
import { pointerIndicatesEntityGroupToggle } from "./pointerModifiers";

function isEditingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  return target.isContentEditable;
}

export interface UseSigmaGraphInteractionsOptions {
  /** Called when node graph coordinates change (drag); overlays re-read positions. */
  onGraphPositionsMutated?: () => void;
}

/**
 * Sigma-only: picking, node drag → {@link savePositions}, Delete/Backspace
 * (aligned with `PolicyGraphCanvas`). Must run under `SigmaContainer`.
 */
export function useSigmaGraphInteractions(
  activeSceneId: string | null,
  options: UseSigmaGraphInteractionsOptions = {},
) {
  const sigma = useSigma();
  const registerEvents = useRegisterEvents();
  const store = usePolicyGraphStore();
  const draggedRef = useRef<string | null>(null);
  const hoveredNodeRef = useRef<string | null>(null);
  const hoveredEdgeRef = useRef<string | null>(null);
  const rafScheduledRef = useRef(false);
  const onMutatedRef = useRef(options.onGraphPositionsMutated);

  useEffect(() => {
    onMutatedRef.current = options.onGraphPositionsMutated;
  }, [options.onGraphPositionsMutated]);

  useEffect(() => {
    if (!sigma) return;

    const scheduleOverlaySync = () => {
      if (!onMutatedRef.current || rafScheduledRef.current) return;
      rafScheduledRef.current = true;
      requestAnimationFrame(() => {
        rafScheduledRef.current = false;
        onMutatedRef.current?.();
      });
    };

    const applyStageCursor = () => {
      const el = sigma.getContainer();
      if (draggedRef.current) {
        el.style.cursor = "grabbing";
        return;
      }
      if (hoveredNodeRef.current) {
        el.style.cursor = "grab";
        return;
      }
      if (hoveredEdgeRef.current) {
        el.style.cursor = "pointer";
        return;
      }
      el.style.cursor = "";
    };

    const endDrag = () => {
      const hadDrag = draggedRef.current !== null;
      const dragged = draggedRef.current;
      const graph = sigma.getGraph();
      if (dragged && activeSceneId) {
        const positions: PositionMap = {};
        graph.forEachNode((nodeId, attrs) => {
          const tl = topLeftFromNodeGraphCenter({ x: attrs.x as number, y: attrs.y as number });
          positions[nodeId] = tl;
        });
        savePositions(activeSceneId, positions);
      }
      if (hadDrag) sigma.getCamera().enable();
      draggedRef.current = null;
      applyStageCursor();
      scheduleOverlaySync();
    };

    registerEvents({
      enterNode: ({ node }) => {
        hoveredNodeRef.current = node;
        applyStageCursor();
      },
      leaveNode: () => {
        hoveredNodeRef.current = null;
        applyStageCursor();
      },
      enterEdge: ({ edge }) => {
        if (edge.startsWith("contain__")) return;
        hoveredEdgeRef.current = edge;
        applyStageCursor();
      },
      leaveEdge: () => {
        hoveredEdgeRef.current = null;
        applyStageCursor();
      },
      clickNode: ({ node, event }) => {
        if (pointerIndicatesEntityGroupToggle(event.original)) {
          store.getState().toggleEntityForGroupSelection(node);
          return;
        }
        const pending = store.getState().relationLinkSourceEntityId;
        if (pending) {
          void store.getState().completeRelationLinkToEntity(node);
          return;
        }
        store.getState().setSelection({ type: "entity", id: node });
      },
      clickEdge: ({ edge }) => {
        if (edge.startsWith("contain__")) return;
        store.getState().setSelection({ type: "relation", id: edge });
      },
      clickStage: () => {
        store.getState().clearRelationLinkSource();
        store.getState().setSelection({ type: null, id: null });
      },
      downNode: ({ node }) => {
        draggedRef.current = node;
        sigma.getCamera().disable();
        applyStageCursor();
      },
      mousemovebody: (coords) => {
        const id = draggedRef.current;
        const graph = sigma.getGraph();
        if (!id || !graph.hasNode(id)) return;
        const pos = sigma.viewportToGraph(coords);
        graph.setNodeAttribute(id, "x", pos.x);
        graph.setNodeAttribute(id, "y", pos.y);
        scheduleOverlaySync();
      },
      mouseup: () => {
        endDrag();
      },
    });

    return () => {
      registerEvents({});
      hoveredNodeRef.current = null;
      hoveredEdgeRef.current = null;
      draggedRef.current = null;
      sigma.getContainer().style.cursor = "";
    };
  }, [sigma, registerEvents, store, activeSceneId]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        if (store.getState().relationLinkSourceEntityId) {
          event.preventDefault();
          store.getState().clearRelationLinkSource();
        }
        return;
      }
      if (event.key !== "Delete" && event.key !== "Backspace") return;
      if (isEditingTarget(event.target)) return;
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
}
