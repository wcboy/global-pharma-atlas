/**
 * SessionSidebar — left rail showing conversation history with search,
 * new/delete/rename controls. Each row is a clickable conversation; the
 * active row is highlighted.
 *
 * Drives multi-session isolation: clicking a row only flips
 * `activeConvId` in the store — it does NOT abort other in-flight
 * streams. A small ⏳ badge indicates a session that's still streaming
 * even though it isn't currently visible.
 */
import { useMemo, useState } from "react";
import { Loader2, Pencil, Plus, Search, Trash2 } from "lucide-react";

import { useConversationStore } from "../store";
import type { ConversationMeta } from "../types";

interface Props {
  onNew: () => Promise<void> | void;
  onPick: (convId: string) => Promise<void> | void;
  onRename: (convId: string, title: string) => Promise<void> | void;
  onDelete: (convId: string) => Promise<void> | void;
}

function relativeTime(iso: string): string {
  if (!iso) return "";
  try {
    const d = new Date(iso).getTime();
    const diff = Date.now() - d;
    const s = Math.floor(diff / 1000);
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h}h`;
    const dd = Math.floor(h / 24);
    if (dd < 30) return `${dd}d`;
    return new Date(iso).toLocaleDateString();
  } catch {
    return "";
  }
}

export function SessionSidebar({ onNew, onPick, onRename, onDelete }: Props) {
  const list = useConversationStore((s) => s.list);
  const activeConvId = useConversationStore((s) => s.activeConvId);
  const conversations = useConversationStore((s) => s.conversations);
  const [search, setSearch] = useState("");
  const [renamingState, setRenamingState] = useState<{ convId: string; activeConvId: string | null } | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const renaming =
    renamingState?.activeConvId === activeConvId ? renamingState.convId : null;

  const filtered = useMemo(() => {
    if (!search.trim()) return list;
    const needle = search.toLowerCase();
    return list.filter((m) => (m.title || "").toLowerCase().includes(needle));
  }, [list, search]);

  return (
    <aside className="hidden md:flex flex-col w-64 shrink-0 border-r border-[#b1b3a9]/15 bg-white/30 backdrop-blur-md">
      <header className="px-4 pt-5 pb-3 border-b border-[#b1b3a9]/15">
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-headline text-sm italic font-medium text-[#31332c]">
            会话
          </h2>
          <button
            type="button"
            onClick={() => void onNew()}
            className="px-2.5 py-1 rounded-lg bg-[#565e71] hover:bg-[#31332c] text-white text-[11px] flex items-center gap-1"
            aria-label="新建对话"
          >
            <Plus className="w-3 h-3" aria-hidden />
            新建
          </button>
        </div>
        <div className="relative">
          <Search
            className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[#8c8f85]"
            aria-hidden
          />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索标题或内容…"
            className="w-full pl-8 pr-2 py-1.5 rounded-lg bg-white/60 border border-[#b1b3a9]/20 text-[12px] focus:outline-none focus:ring-2 focus:ring-[#565e71]/30"
          />
        </div>
      </header>

      <ul className="flex-1 overflow-y-auto custom-scrollbar px-2 py-2 space-y-1">
        {filtered.length === 0 && (
          <li className="text-center text-[11px] text-[#8c8f85] py-8">
            {search ? "没有匹配会话" : "尚无对话 · 点击新建开始"}
          </li>
        )}
        {filtered.map((m) => (
          <Row
            key={m.conv_id}
            meta={m}
            active={m.conv_id === activeConvId}
            streaming={Boolean(conversations[m.conv_id]?.streaming)}
            renaming={renaming === m.conv_id}
            renameDraft={renameDraft}
            onPick={() => void onPick(m.conv_id)}
            onStartRename={() => {
              setRenamingState({ convId: m.conv_id, activeConvId });
              setRenameDraft(m.title);
            }}
            onCommitRename={() => {
              const next = renameDraft.trim();
              setRenamingState(null);
              if (next && next !== m.title) {
                void onRename(m.conv_id, next);
              }
            }}
            onCancelRename={() => setRenamingState(null)}
            onChangeRename={setRenameDraft}
            onDelete={() => {
              if (confirm(`删除会话 "${m.title}"？此操作不可撤销。`)) {
                void onDelete(m.conv_id);
              }
            }}
          />
        ))}
      </ul>
    </aside>
  );
}

interface RowProps {
  meta: ConversationMeta;
  active: boolean;
  streaming: boolean;
  renaming: boolean;
  renameDraft: string;
  onPick: () => void;
  onStartRename: () => void;
  onCommitRename: () => void;
  onCancelRename: () => void;
  onChangeRename: (next: string) => void;
  onDelete: () => void;
}

function Row({
  meta,
  active,
  streaming,
  renaming,
  renameDraft,
  onPick,
  onStartRename,
  onCommitRename,
  onCancelRename,
  onChangeRename,
  onDelete,
}: RowProps) {
  return (
    <li
      className={`group rounded-lg cursor-pointer transition-colors ${
        active
          ? "bg-[#dbe2f9]/70 border border-[#565e71]/30"
          : "hover:bg-white/60 border border-transparent"
      }`}
      onClick={renaming ? undefined : onPick}
    >
      <div className="px-3 py-2 flex items-start gap-2">
        <div className="flex-1 min-w-0">
          {renaming ? (
            <input
              autoFocus
              value={renameDraft}
              onChange={(e) => onChangeRename(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  onCommitRename();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  onCancelRename();
                }
              }}
              onBlur={onCommitRename}
              onClick={(e) => e.stopPropagation()}
              className="w-full px-1 py-0.5 text-[12px] font-medium text-[#31332c] bg-white border border-[#565e71]/30 rounded focus:outline-none"
            />
          ) : (
            <p className="text-[12px] font-medium text-[#31332c] truncate" title={meta.title}>
              {meta.title || "未命名"}
            </p>
          )}
          <div className="flex items-center gap-2 text-[10px] text-[#8c8f85] mt-0.5">
            <span>{meta.message_count} 条</span>
            <span>·</span>
            <span>{relativeTime(meta.updated_at)}</span>
            {meta.provider && (
              <>
                <span>·</span>
                <code className="font-mono text-[9px]">{meta.provider}</code>
              </>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
          {streaming && (
            <Loader2
              className="w-3 h-3 text-[#565e71] animate-spin"
              aria-label="streaming"
            />
          )}
          {!renaming && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onStartRename();
              }}
              className="p-1 rounded hover:bg-white/80 text-[#8c8f85] hover:text-[#565e71]"
              aria-label="重命名"
            >
              <Pencil className="w-3 h-3" aria-hidden />
            </button>
          )}
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onDelete();
            }}
            className="p-1 rounded hover:bg-red-100 text-[#8c8f85] hover:text-red-600"
            aria-label="删除"
          >
            <Trash2 className="w-3 h-3" aria-hidden />
          </button>
        </div>
        {streaming && (
          <Loader2
            className="w-3 h-3 text-[#565e71] animate-spin opacity-100 group-hover:hidden"
            aria-label="streaming"
          />
        )}
      </div>
    </li>
  );
}
