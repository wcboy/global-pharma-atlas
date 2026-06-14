import { lazy, Suspense, useState } from "react";
import { Flame, GitFork, Network } from "lucide-react";
import { useStore } from "zustand";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { getCanvasEngine, GroupMembershipDeck, PolicyGraphCanvas } from "../canvas";
import { IssueSolutionFlowView } from "../canvas/IssueSolutionFlowView";

const SigmaPolicyGraphView = lazy(() =>
  import("../canvas/SigmaPolicyGraphView").then((m) => ({ default: m.SigmaPolicyGraphView })),
);

type CanvasViewMode = "graph" | "issueFlow";

function ViewSwitcher({
  mode,
  onChange,
}: {
  mode: CanvasViewMode;
  onChange: (mode: CanvasViewMode) => void;
}) {
  const tabClass = (active: boolean) =>
    [
      "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] transition",
      active
        ? "bg-sky-600 text-white shadow-sm"
        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
    ].join(" ");
  return (
    <div
      role="tablist"
      aria-label="Canvas view"
      className="pointer-events-auto absolute left-1/2 top-3 z-40 flex -translate-x-1/2 items-center gap-1 rounded-md border border-black/10 bg-white/90 p-1 shadow-sm backdrop-blur dark:border-white/10 dark:bg-slate-950/90"
    >
      <button
        type="button"
        role="tab"
        aria-selected={mode === "graph"}
        title="主图谱视图（节点+关系）"
        onClick={() => onChange("graph")}
        className={tabClass(mode === "graph")}
      >
        <Network className="h-3.5 w-3.5" aria-hidden />
        <span>主图谱</span>
      </button>
      <button
        type="button"
        role="tab"
        aria-selected={mode === "issueFlow"}
        title="政策工具 → 问题 → 实体 → 解决思路 链路图"
        onClick={() => onChange("issueFlow")}
        className={tabClass(mode === "issueFlow")}
      >
        <GitFork className="h-3.5 w-3.5" aria-hidden />
        <span>问题链路</span>
      </button>
    </div>
  );
}

function DensityToggle({
  enabled,
  onToggle,
}: {
  enabled: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      aria-label="Toggle relation density heatmap"
      aria-pressed={enabled}
      title={enabled ? "关闭关系密度热力图" : "叠加关系密度热力图（按节点 degree 的高斯 KDE）"}
      onClick={onToggle}
      className={[
        "pointer-events-auto absolute right-3 top-3 z-40 inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] shadow-sm backdrop-blur transition",
        enabled
          ? "border-amber-500/60 bg-amber-500 text-white hover:bg-amber-400"
          : "border-black/10 bg-white/90 text-slate-700 hover:bg-slate-100 dark:border-white/10 dark:bg-slate-950/90 dark:text-slate-200 dark:hover:bg-slate-800",
      ].join(" ")}
    >
      <Flame className="h-3.5 w-3.5" aria-hidden />
      <span>{enabled ? "密度模式 · 开" : "密度模式"}</span>
    </button>
  );
}

export function Canvas() {
  const engine = getCanvasEngine();
  const store = usePolicyGraphStore();
  const relationLinkSourceEntityId = useStore(store, (s) => s.relationLinkSourceEntityId);
  const [viewMode, setViewMode] = useState<CanvasViewMode>("graph");
  const [densityEnabled, setDensityEnabled] = useState(false);
  const showDensityToggle = viewMode === "graph" && engine === "sigma";

  return (
    <section
      aria-label="Canvas"
      className="bot050-canvas relative z-0 isolate flex-1 min-w-0 overflow-hidden bg-black/5 dark:bg-white/5"
    >
      <ViewSwitcher mode={viewMode} onChange={setViewMode} />
      {showDensityToggle ? (
        <DensityToggle enabled={densityEnabled} onToggle={() => setDensityEnabled((v) => !v)} />
      ) : null}
      {relationLinkSourceEntityId && viewMode === "graph" ? (
        <div
          role="status"
          className="pointer-events-none absolute left-1/2 top-12 z-[60] -translate-x-1/2 rounded-md border border-sky-400/80 bg-sky-500/90 px-3 py-1 text-[11px] font-medium text-white shadow-md dark:bg-sky-600/90"
        >
          两步连线：点击目标实体完成 · Esc 或点空白取消
        </div>
      ) : null}
      {viewMode === "graph" ? (
        engine === "sigma" ? (
          <Suspense
            fallback={
              <div className="flex h-full w-full items-center justify-center text-xs opacity-60">
                Loading graph engine…
              </div>
            }
          >
            <SigmaPolicyGraphView densityEnabled={densityEnabled} />
          </Suspense>
        ) : (
          <PolicyGraphCanvas />
        )
      ) : (
        <IssueSolutionFlowView onClose={() => setViewMode("graph")} />
      )}
      <GroupMembershipDeck />
    </section>
  );
}
