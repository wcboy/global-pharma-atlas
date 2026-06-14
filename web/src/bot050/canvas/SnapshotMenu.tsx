import { Camera, FileImage, FileJson, FileType, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { getCanvasEngine } from "./canvasEngine";
import {
  downloadSnapshotJson,
  downloadSnapshotPng,
  downloadSnapshotSvg,
  SnapshotCanvasNotFoundError,
} from "./snapshotExports";

interface MenuItemDef {
  format: "png" | "svg" | "json";
  label: string;
  hint: string;
  icon: LucideIcon;
}

const ITEMS: MenuItemDef[] = [
  { format: "png", label: "PNG", hint: "栅格图（含 SVG/HTML 叠加）", icon: FileImage },
  { format: "svg", label: "SVG", hint: "矢量图（论文 figure 推荐）", icon: FileType },
  { format: "json", label: "JSON", hint: "节点+关系+issues 序列化", icon: FileJson },
];

/**
 * "Export snapshot" dropdown for the canvas toolbar.
 * PNG / SVG capture the full sigma-policy-graph or policy-graph-canvas
 * container (WebGL + SVG overlay + HTML node cards) via html-to-image.
 * JSON dumps the store snapshot for the active scene.
 */
export function SnapshotMenu({ disabled }: { disabled: boolean }) {
  const store = usePolicyGraphStore();
  const activeSceneId = useStore(store, (s) => s.activeSceneId);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<MenuItemDef["format"] | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      const root = wrapperRef.current;
      if (!root) return;
      if (event.target instanceof Node && root.contains(event.target)) return;
      setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  async function run(format: MenuItemDef["format"]) {
    if (busy) return;
    const engine = getCanvasEngine();
    setBusy(format);
    setErrMsg(null);
    try {
      if (format === "json") {
        const s = store.getState();
        downloadSnapshotJson({
          engine,
          activeSceneId: s.activeSceneId,
          scenes: s.scenes,
          entities: s.entities,
          relations: s.relations,
          issues: s.issues,
          groups: s.groups,
        });
      } else if (format === "png") {
        await downloadSnapshotPng({ engine, activeSceneId });
      } else {
        await downloadSnapshotSvg({ engine, activeSceneId });
      }
      setOpen(false);
    } catch (err) {
      const message =
        err instanceof SnapshotCanvasNotFoundError
          ? "画布尚未挂载，无法导出图像。请先打开一个 scene。"
          : err instanceof Error
            ? err.message
            : "导出失败。";
      setErrMsg(message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        aria-label="Export snapshot"
        aria-haspopup="menu"
        aria-expanded={open}
        title="导出当前画布快照（PNG / SVG / JSON）"
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
        className={[
          "inline-flex h-9 w-9 items-center justify-center rounded-md transition disabled:cursor-not-allowed disabled:opacity-40",
          open
            ? "bg-sky-600 text-white hover:bg-sky-500"
            : "border border-black/10 text-slate-700 hover:bg-slate-100 dark:border-white/10 dark:text-slate-200 dark:hover:bg-slate-800",
        ].join(" ")}
      >
        <Camera className="h-4 w-4" aria-hidden />
      </button>
      {open ? (
        <div
          role="menu"
          aria-label="Snapshot formats"
          className="absolute left-full top-0 ml-2 flex w-44 flex-col gap-0.5 rounded-md border border-black/10 bg-white p-1 text-xs shadow-lg dark:border-white/10 dark:bg-slate-900"
        >
          {ITEMS.map((item) => {
            const Icon = item.icon;
            const isBusy = busy === item.format;
            return (
              <button
                key={item.format}
                type="button"
                role="menuitem"
                disabled={isBusy || busy !== null}
                onClick={() => {
                  void run(item.format);
                }}
                className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                <Icon className="h-3.5 w-3.5 flex-none" aria-hidden />
                <span className="flex-1">
                  <span className="block font-medium">{item.label}</span>
                  <span className="block text-[10px] opacity-70">{item.hint}</span>
                </span>
                {isBusy ? <span className="text-[10px] opacity-70">…</span> : null}
              </button>
            );
          })}
          {errMsg ? (
            <p
              role="alert"
              className="mt-1 rounded bg-red-50 px-2 py-1 text-[10px] text-red-700 dark:bg-red-500/10 dark:text-red-300"
            >
              {errMsg}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
