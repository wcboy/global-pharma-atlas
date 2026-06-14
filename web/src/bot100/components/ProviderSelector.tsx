/**
 * ProviderSelector — dropdown for picking the active LLM provider.
 *
 * Sources its options from GET /api/bot100/providers. Disables entries
 * that have no API key configured (so the user can't pick a dead
 * provider). The currently-selected option is the controlled value.
 */
import { useMemo } from "react";
import { ChevronDown, Cpu } from "lucide-react";
import type { ProviderInfo } from "../types";

interface Props {
  providers: ProviderInfo[];
  value: string | null;
  onChange: (tag: string) => void;
  disabled?: boolean;
}

export function ProviderSelector({ providers, value, onChange, disabled }: Props) {
  // Highlight order: MIMO > GLM (svips.org GLM-5.1) > GLM family (MODELARTS,
  // ZHIPU, SILICONFLOW) > everything else. Mirrors llm_config.json priority.
  const sorted = useMemo(() => {
    const order = (p: ProviderInfo): number => {
      const t = p.tag.toUpperCase();
      if (t === "MIMO") return 0;
      if (t === "GLM") return 1;
      if (["MODELARTS", "ZHIPU", "SILICONFLOW"].includes(t)) return 2;
      return 3;
    };
    return [...providers].sort((a, b) => {
      const oa = order(a), ob = order(b);
      if (oa !== ob) return oa - ob;
      return a.tag.localeCompare(b.tag);
    });
  }, [providers]);

  return (
    <label className="inline-flex items-center gap-2 text-xs">
      <Cpu className="w-3.5 h-3.5 text-[#565e71]" aria-hidden />
      <span className="font-label tracking-wider uppercase text-[10px] text-[#8c8f85]">
        Model
      </span>
      <span className="relative inline-block">
        <select
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          className="appearance-none pl-3 pr-7 py-1.5 rounded-full bg-white/70 hover:bg-white/90 border border-[#b1b3a9]/30 text-[12px] font-mono text-[#31332c] focus:outline-none focus:ring-2 focus:ring-[#565e71]/30 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {sorted.map((p) => {
            const label =
              `${p.tag} · ${p.model}` +
              (p.is_default ? " (default)" : "") +
              (!p.has_key ? " — no key" : "");
            return (
              <option key={p.tag} value={p.tag} disabled={!p.has_key}>
                {label}
              </option>
            );
          })}
        </select>
        <ChevronDown
          className="w-3.5 h-3.5 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none text-[#565e71]"
          aria-hidden
        />
      </span>
    </label>
  );
}
