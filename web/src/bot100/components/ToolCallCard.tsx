/**
 * ToolCallCard — collapsible card that renders one tool_use → tool_result
 * pair. Closed by default; opens on click to reveal arguments + output.
 *
 * Status palette:
 *   running  — pulsing ring while we wait for tool_execution_end
 *   success  — green tick
 *   failed   — red triangle + error message
 *   skipped  — amber lock (e.g. permission == "approve")
 */
import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  Loader2,
  Lock,
  Wrench,
} from "lucide-react";
import type { ToolExecutionResult } from "../types";

interface Props {
  name: string;
  input: Record<string, unknown>;
  result?: ToolExecutionResult;
  durationMs?: number;
}

export function ToolCallCard({ name, input, result, durationMs }: Props) {
  const [open, setOpen] = useState(false);

  const status = result?.status ?? "running";
  const Icon =
    status === "running" ? Loader2 :
    status === "success" ? Check :
    status === "skipped" ? Lock :
    AlertTriangle;
  const tone =
    status === "running" ? "text-[#565e71]" :
    status === "success" ? "text-emerald-600" :
    status === "skipped" ? "text-amber-600" :
    "text-red-600";
  const ringTone =
    status === "running" ? "animate-spin" :
    "";

  return (
    <div className="my-2 rounded-xl border border-[#b1b3a9]/25 bg-white/60 backdrop-blur-sm overflow-hidden">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full px-3 py-2 flex items-center gap-2 hover:bg-white/80 transition-colors text-left"
      >
        {open ? (
          <ChevronDown className="w-3.5 h-3.5 text-[#8c8f85]" aria-hidden />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-[#8c8f85]" aria-hidden />
        )}
        <Wrench className="w-3.5 h-3.5 text-[#565e71]" aria-hidden />
        <span className="font-mono text-[12px] text-[#31332c] truncate flex-1">{name}</span>
        <Icon className={`w-3.5 h-3.5 ${tone} ${ringTone}`} aria-hidden />
        {durationMs != null && (
          <span className="text-[10px] font-mono text-[#8c8f85] tracking-wider">
            {durationMs}ms
          </span>
        )}
      </button>
      {open && (
        <div className="px-3 pb-3 pt-1 space-y-2 text-[11px] font-mono">
          <section>
            <div className="text-[10px] uppercase tracking-wider text-[#8c8f85] mb-1">
              Input
            </div>
            <pre className="bg-[#FDFCF7]/80 rounded-md p-2 overflow-x-auto whitespace-pre-wrap break-words text-[#31332c]">
              {JSON.stringify(input, null, 2)}
            </pre>
          </section>
          {result && (
            <section>
              <div className="text-[10px] uppercase tracking-wider text-[#8c8f85] mb-1">
                {status === "success" ? "Output" : status === "failed" ? "Error" : "Note"}
              </div>
              <pre className="bg-[#FDFCF7]/80 rounded-md p-2 overflow-x-auto whitespace-pre-wrap break-words text-[#31332c]">
                {status === "success"
                  ? JSON.stringify(result.output, null, 2)
                  : (result.error ?? "(no detail)")}
              </pre>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
