import {
  Circle,
  Group as GroupIcon,
  Info,
  LayoutDashboard,
  Link2,
  Network,
  Plus,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { useStore } from "zustand";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { SnapshotMenu } from "./SnapshotMenu";

/**
 * Vertical floating toolbar pinned to the left edge of the canvas
 * (Slice H.4). Buttons are icon-only with a Chinese tooltip on
 * hover; aria-label keeps the original English name so accessibility
 * tools (and the existing test suite) still resolve them by role.
 *
 * Visual: rounded pill-stack, semi-transparent backdrop, blends with
 * the canvas. Stacks vertically so it doesn't compete with the
 * horizontal scene/scene-list controls along the top.
 */

interface IconButtonProps {
  label: string;
  tooltip: string;
  icon: LucideIcon;
  disabled?: boolean;
  variant?: "primary" | "neutral" | "danger";
  onClick: () => void;
}

function IconButton({
  label,
  tooltip,
  icon: Icon,
  disabled,
  variant = "neutral",
  onClick,
}: IconButtonProps) {
  const variantClass =
    variant === "primary"
      ? "bg-sky-600 text-white hover:bg-sky-500"
      : variant === "danger"
        ? "border border-red-300 text-red-700 hover:bg-red-50 dark:border-red-500/50 dark:text-red-300 dark:hover:bg-red-500/10"
        : "border border-black/10 text-slate-700 hover:bg-slate-100 dark:border-white/10 dark:text-slate-200 dark:hover:bg-slate-800";

  return (
    <button
      type="button"
      aria-label={label}
      title={tooltip}
      disabled={disabled}
      onClick={onClick}
      className={[
        "inline-flex h-9 w-9 items-center justify-center rounded-md transition disabled:cursor-not-allowed disabled:opacity-40",
        variantClass,
      ].join(" ")}
    >
      <Icon className="h-4 w-4" aria-hidden />
    </button>
  );
}

function Hint({
  tooltip,
  children,
}: {
  tooltip: string;
  children: ReactNode;
}) {
  return (
    <span
      className="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-400 dark:text-slate-500"
      title={tooltip}
    >
      {children}
    </span>
  );
}

export function CanvasToolbar() {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const activeSceneId = useStore(store, (state) => state.activeSceneId);
  const selection = useStore(store, (state) => state.selection);
  const selectedEntityIdsForGroup = useStore(
    store,
    (state) => state.selectedEntityIdsForGroup,
  );
  const relationLinkSourceEntityId = useStore(store, (state) => state.relationLinkSourceEntityId);
  const hasActiveScene = Boolean(activeSceneId);
  const hasSelection = Boolean(selection.type && selection.id);
  const canCreateGroup = Boolean(activeSceneId && selectedEntityIdsForGroup.size >= 2);
  const canStartRelationLink =
    Boolean(activeSceneId) && selection.type === "entity" && Boolean(selection.id);

  function autoLayoutCluster() {
    store.getState().requestRelayout("cluster");
  }

  function autoLayoutNetworkDensity() {
    store.getState().requestRelayout("network_density");
  }

  function autoLayoutCircle() {
    store.getState().requestRelayout("circle");
  }

  async function addEntity() {
    if (!hasActiveScene) return;
    await store.getState().createEntity({
      label: "New actor",
      node_kind: "actor",
      actor_type: "other",
      created_via: "manual",
    });
  }

  async function deleteSelected() {
    if (!selection.type || !selection.id) return;
    const id = selection.id;
    let ok = false;
    if (selection.type === "entity") {
      const label = store.getState().entities.get(id)?.label ?? id;
      ok = await requestDeleteConfirm({
        title: "确认删除节点？",
        body: `将删除「${label}」及其参与的所有关系（级联）。`,
      });
      if (ok) await store.getState().deleteEntity(id);
    } else if (selection.type === "relation") {
      const rel = store.getState().relations.get(id);
      ok = await requestDeleteConfirm({
        title: "确认删除关系？",
        body: rel ? `将删除「${rel.label}」。` : "将删除该关系。",
      });
      if (ok) await store.getState().deleteRelation(id);
    } else {
      const grp = store.getState().groups.get(id);
      ok = await requestDeleteConfirm({
        title: "确认删除分组？",
        body: grp ? `将删除归属「${grp.label}」。` : "将删除该分组。",
      });
      if (ok) await store.getState().deleteGroup(id);
    }
  }

  async function addGroup() {
    if (!activeSceneId || selectedEntityIdsForGroup.size < 2) return;
    await store.getState().createGroup({
      label: "New group",
      semantic_type: "process",
      scene_ids: [activeSceneId],
      member_node_ids: Array.from(selectedEntityIdsForGroup),
      created_via: "manual",
    });
    store.setState({ selectedEntityIdsForGroup: new Set() });
  }

  return (
    <div
      className="bot050-canvas-toolbar flex flex-col gap-1 rounded-xl border border-black/10 bg-white/85 p-1.5 shadow-md backdrop-blur dark:border-white/10 dark:bg-slate-950/85"
      role="toolbar"
      aria-label="Canvas toolbar"
    >
      <IconButton
        label="Add entity"
        tooltip="新增节点（默认 actor_type = other）"
        icon={Plus}
        variant="primary"
        disabled={!hasActiveScene}
        onClick={() => {
          void addEntity();
        }}
      />
      <IconButton
        label="Add group"
        tooltip="把选中的多个节点（≥2）框成一个归属"
        icon={GroupIcon}
        disabled={!canCreateGroup}
        onClick={() => {
          void addGroup();
        }}
      />
      <IconButton
        label={relationLinkSourceEntityId ? "Cancel relation link" : "Start relation link"}
        tooltip={
          relationLinkSourceEntityId
            ? "取消连线：退出「点选目标节点」模式"
            : "两步连线：先选中源实体，点此，再点画布上的目标实体（Sigma 无句柄时也可用；React Flow 下同样生效）"
        }
        icon={Link2}
        variant={relationLinkSourceEntityId ? "primary" : "neutral"}
        disabled={!hasActiveScene || (!relationLinkSourceEntityId && !canStartRelationLink)}
        onClick={() => {
          if (relationLinkSourceEntityId) {
            store.getState().clearRelationLinkSource();
          } else {
            store.getState().beginRelationLinkFromSelection();
          }
        }}
      />
      <IconButton
        label="Delete selected"
        tooltip="删除当前选中的节点 / 关系 / 归属"
        icon={Trash2}
        variant="danger"
        disabled={!hasSelection}
        onClick={() => {
          void deleteSelected();
        }}
      />
      <div className="my-0.5 border-t border-black/5 dark:border-white/5" aria-hidden />
      <IconButton
        label="Auto layout by type"
        tooltip="一键整理（类型）：按 actor_type 分列排布；展开父节点时父节点固定、子实体向下展开（清掉手动拖拽位置）"
        icon={LayoutDashboard}
        disabled={!hasActiveScene}
        onClick={autoLayoutCluster}
      />
      <IconButton
        label="Auto layout by network density"
        tooltip="一键整理（关系密度）：按关系力导向收敛并防重叠；展开/收起子实体后按当前可见关系重新重排（清掉原手动位置）"
        icon={Network}
        disabled={!hasActiveScene}
        onClick={autoLayoutNetworkDensity}
      />
      <IconButton
        label="Auto layout in circle"
        tooltip="一键整理（圆形）：全部可见节点沿圆周均匀排布，自动放大半径避免重叠；展开父节点后继续保持圆形布局"
        icon={Circle}
        disabled={!hasActiveScene}
        onClick={autoLayoutCircle}
      />
      <div className="my-0.5 border-t border-black/5 dark:border-white/5" aria-hidden />
      <SnapshotMenu disabled={!hasActiveScene} />
      <Hint tooltip="建关系：拖拽句柄连接两节点；或使用「连线」按钮两步点选（Sigma / 无句柄时）">
        <Info className="h-4 w-4" aria-hidden />
      </Hint>
    </div>
  );
}
