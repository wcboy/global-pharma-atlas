import { useState, type FormEvent, type KeyboardEvent } from "react";
import { Check, Pencil, Trash2, X } from "lucide-react";
import { useStore } from "zustand";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";

function formatCount(count: number, singular: string, plural: string) {
  return `${count} ${count === 1 ? singular : plural}`;
}

export function SceneList() {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const scenes = useStore(store, (state) => state.scenes);
  const activeSceneId = useStore(store, (state) => state.activeSceneId);
  const loadingSceneId = useStore(store, (state) => state.loadingSceneId);
  const [newSceneName, setNewSceneName] = useState("");
  const [renameDraft, setRenameDraft] = useState<{ id: string; name: string } | null>(null);

  async function commitRename() {
    if (!renameDraft) return;
    const trimmed = renameDraft.name.trim();
    if (!trimmed) {
      setRenameDraft(null);
      return;
    }
    try {
      await store.getState().renameScene(renameDraft.id, trimmed);
      setRenameDraft(null);
    } catch (err) {
      window.alert(`重命名失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  function handleRenameKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault();
      void commitRename();
    } else if (event.key === "Escape") {
      event.preventDefault();
      setRenameDraft(null);
    }
  }

  async function handleCreateScene(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = newSceneName.trim();
    if (!name) return;

    await store.getState().createSceneAndActivate({ name, description: "" });
    setNewSceneName("");
  }

  async function handleDeleteScene(sceneId: string, sceneName: string) {
    const ok = await requestDeleteConfirm({
      title: "确认删除场景？",
      body:
        `将删除场景「${sceneName}」。\n\n` +
        "该场景下的关系、分组、问题与解决方案，以及对话历史、附件、文档、抽取任务与场景规则都会被清除（实体保留为全局共享）。此操作不可在前端撤销。",
      confirmLabel: "仍要删除",
    });
    if (!ok) return;
    try {
      await store.getState().deleteScene(sceneId);
    } catch (err) {
      window.alert(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <form className="flex flex-col gap-2" onSubmit={handleCreateScene}>
        <label className="text-xs font-medium" htmlFor="bot050-new-scene-name">
          New scene name
        </label>
        <input
          id="bot050-new-scene-name"
          className="rounded-md border border-black/10 bg-white px-2 py-1 text-sm dark:border-white/10 dark:bg-black/20"
          value={newSceneName}
          onChange={(event) => setNewSceneName(event.target.value)}
        />
        <button
          type="submit"
          className="rounded-md bg-sky-600 px-3 py-1.5 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-40"
          disabled={newSceneName.trim().length === 0}
        >
          Create scene
        </button>
      </form>

      <div className="flex flex-col gap-2">
        {scenes.length === 0 ? <p className="text-xs opacity-50">No scenes yet.</p> : null}
        {scenes.map((scene) => {
          const isActive = scene.id === activeSceneId;
          const isRenaming = renameDraft?.id === scene.id;
          return (
            <div
              key={scene.id}
              className={[
                "group relative rounded-md border transition",
                isActive
                  ? "border-sky-500 bg-sky-50 dark:bg-sky-950/40"
                  : "border-black/10 hover:bg-black/5 dark:border-white/10 dark:hover:bg-white/10",
              ].join(" ")}
            >
              {isRenaming ? (
                <div className="flex items-center gap-1 px-2 py-2">
                  <input
                    autoFocus
                    aria-label={`重命名场景 ${scene.name}`}
                    className="flex-1 rounded border border-black/10 bg-white px-2 py-1 text-sm dark:border-white/10 dark:bg-black/30"
                    value={renameDraft!.name}
                    onChange={(e) =>
                      setRenameDraft({ id: scene.id, name: e.target.value })
                    }
                    onKeyDown={handleRenameKeyDown}
                  />
                  <button
                    type="button"
                    aria-label="保存重命名"
                    title="保存 (Enter)"
                    className="rounded p-1 text-emerald-600 hover:bg-emerald-50 dark:hover:bg-emerald-950/40"
                    onClick={() => void commitRename()}
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden />
                  </button>
                  <button
                    type="button"
                    aria-label="取消重命名"
                    title="取消 (Esc)"
                    className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                    onClick={() => setRenameDraft(null)}
                  >
                    <X className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </div>
              ) : (
                <>
                  <button
                    type="button"
                    aria-current={isActive ? "true" : undefined}
                    className="block w-full px-3 py-2 pr-16 text-left"
                    onClick={() => {
                      const st = store.getState();
                      if (st.loadingSceneId === scene.id) return;
                      if (
                        st.activeSceneId === scene.id &&
                        st.loadingSceneId === null &&
                        st.entities.size > 0
                      ) {
                        return;
                      }
                      void st.loadSceneGraph(scene.id);
                    }}
                  >
                    <span
                      className={[
                        "block text-sm font-medium",
                        isActive ? "text-sky-950 dark:text-sky-50" : "",
                      ].join(" ")}
                    >
                      {scene.name}
                    </span>
                    <span className="mt-1 block text-xs opacity-60">
                      {loadingSceneId === scene.id
                        ? "加载中…"
                        : `${formatCount(scene.entity_count, "entity", "entities")} / ${formatCount(scene.relation_count, "relation", "relations")}`}
                    </span>
                  </button>
                  <button
                    type="button"
                    aria-label={`重命名场景 ${scene.name}`}
                    title="重命名"
                    className="absolute right-7 top-1.5 rounded p-1 text-slate-400 opacity-0 transition hover:bg-sky-50 hover:text-sky-600 group-hover:opacity-100 focus-visible:opacity-100 dark:hover:bg-sky-950/50"
                    onClick={(event) => {
                      event.stopPropagation();
                      setRenameDraft({ id: scene.id, name: scene.name });
                    }}
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden />
                  </button>
                  <button
                    type="button"
                    aria-label={`删除场景 ${scene.name}`}
                    title="删除该场景（级联清除其下的关系/分组/问题）"
                    className="absolute right-1.5 top-1.5 rounded p-1 text-slate-400 opacity-0 transition hover:bg-red-50 hover:text-red-600 group-hover:opacity-100 focus-visible:opacity-100 dark:hover:bg-red-950/50"
                    onClick={(event) => {
                      event.stopPropagation();
                      void handleDeleteScene(scene.id, scene.name);
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden />
                  </button>
                </>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
