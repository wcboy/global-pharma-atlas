import { useSessionControl } from "../auth/sessionControl";
import { SceneList } from "../sidebar-left/SceneList";

export function LeftSidebar() {
  const { signOut } = useSessionControl();
  return (
    <aside
      aria-label="Left sidebar"
      className="bot050-left-sidebar relative z-10 flex h-full min-h-0 w-64 shrink-0 flex-col gap-4 overflow-y-auto border-r border-black/10 bg-zinc-50 p-4 dark:border-white/10 dark:bg-zinc-950"
    >
      <section>
        <h2 className="text-xs font-semibold uppercase opacity-60 mb-2">Scenes</h2>
        <SceneList />
      </section>
      <section>
        <h2 className="text-xs font-semibold uppercase opacity-60 mb-2">Actor catalog</h2>
        <p className="text-xs opacity-50">Global entities by actor_type — M8.</p>
      </section>
      <section>
        <h2 className="text-xs font-semibold uppercase opacity-60 mb-2">Documents</h2>
        <p className="text-xs opacity-50">Uploaded sources — M9.</p>
      </section>
      {signOut ? (
        <div className="mt-auto border-t border-black/10 pt-3 dark:border-white/10">
          <button
            type="button"
            className="w-full rounded-md border border-black/15 px-2 py-1.5 text-xs text-zinc-600 hover:bg-zinc-100 dark:border-white/15 dark:text-zinc-300 dark:hover:bg-zinc-900"
            onClick={signOut}
          >
            退出登录
          </button>
        </div>
      ) : null}
    </aside>
  );
}
