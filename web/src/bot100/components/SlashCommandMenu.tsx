/**
 * SlashCommandMenu — autocomplete popover that appears when the input
 * starts with "/". Lists ProSpec experts (server-driven via fetchExperts)
 * plus a small set of UI-only commands (/clear, /help).
 *
 * Selecting an expert prefills the textarea with `/EXPERT_ID ` so the
 * user can append their actual question. Selecting a UI command runs
 * the corresponding client-side action immediately.
 *
 * Keyboard contract (handled by parent AgentsPanel via onKeyDown):
 *   ArrowUp/ArrowDown — move highlight
 *   Enter / Tab        — pick highlighted entry
 *   Escape             — dismiss menu (parent clears slashOpen)
 */
import { ChevronRight, Sparkles, Trash2, Zap } from "lucide-react";
import type { SlashEntry } from "./slashEntries";

interface Props {
  entries: SlashEntry[];
  highlightIndex: number;
  onPick: (entry: SlashEntry) => void;
  onHover: (index: number) => void;
}

export function SlashCommandMenu({
  entries,
  highlightIndex,
  onPick,
  onHover,
}: Props) {
  if (entries.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label="Slash command suggestions"
      className="absolute left-0 right-0 bottom-full mb-2 max-h-72 overflow-y-auto custom-scrollbar rounded-2xl bg-white/95 backdrop-blur-md border border-[#b1b3a9]/30 shadow-lg z-30"
    >
      <div className="px-4 pt-3 pb-2 border-b border-[#b1b3a9]/15">
        <div className="flex items-center gap-2">
          <Sparkles className="w-3.5 h-3.5 text-[#565e71]" aria-hidden />
          <span className="font-label tracking-wider uppercase text-[10px] text-[#8c8f85]">
            Slash command · {entries.length} match
            {entries.length === 1 ? "" : "es"}
          </span>
        </div>
        <p className="text-[10px] text-[#8c8f85] mt-0.5">
          ↑↓ 选择 · Enter / Tab 确认 · Esc 取消
        </p>
      </div>
      <ul className="py-1">
        {entries.map((entry, i) => {
          const active = i === highlightIndex;
          const Icon = entry.kind === "ui" ? UIIcon(entry.command) : Zap;
          return (
            <li key={entry.command}>
              <button
                type="button"
                role="option"
                aria-selected={active}
                onMouseEnter={() => onHover(i)}
                onClick={() => onPick(entry)}
                className={`w-full px-4 py-2 text-left flex items-start gap-3 transition-colors ${
                  active
                    ? "bg-[#dbe2f9]/60"
                    : "hover:bg-white/80"
                }`}
              >
                <Icon
                  className={`w-3.5 h-3.5 mt-1 shrink-0 ${
                    entry.kind === "ui" ? "text-amber-600" : "text-[#565e71]"
                  }`}
                  aria-hidden
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <code className="font-mono text-[12.5px] text-[#31332c]">
                      {entry.command}
                    </code>
                    <span className="text-[11px] text-[#565e71]">{entry.label}</span>
                    {entry.badge && (
                      <span className="text-[9px] uppercase tracking-wider font-label px-1.5 py-0.5 rounded bg-amber-100 text-amber-700">
                        {entry.badge}
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-[#8c8f85] line-clamp-2 mt-0.5 leading-snug">
                    {entry.description}
                  </p>
                </div>
                <ChevronRight
                  className={`w-3.5 h-3.5 mt-1 shrink-0 transition-opacity ${
                    active ? "opacity-100 text-[#565e71]" : "opacity-30"
                  }`}
                  aria-hidden
                />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function UIIcon(command: string) {
  if (command === "/clear") return Trash2;
  return Sparkles;
}
