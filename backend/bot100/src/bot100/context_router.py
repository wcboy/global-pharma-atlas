import json
import logging
import os
from typing import Any

logger = logging.getLogger("BOT100_ContextRouter")


def _estimate_tokens(text: str) -> int:
    """
    Estimate token count with CJK awareness.
    ASCII/Latin chars ≈ 0.25 tokens/char, CJK chars ≈ 1.5 tokens/char.
    """
    cjk = 0
    ascii_count = 0
    for ch in text:
        cp = ord(ch)
        if (0x4E00 <= cp <= 0x9FFF      # CJK Unified Ideographs
            or 0x3400 <= cp <= 0x4DBF    # CJK Extension A
            or 0xF900 <= cp <= 0xFAFF    # CJK Compatibility Ideographs
            or 0x3000 <= cp <= 0x303F    # CJK Symbols
            or 0xFF00 <= cp <= 0xFFEF):  # Fullwidth Forms
            cjk += 1
        else:
            ascii_count += 1
    return int(cjk * 1.5 + ascii_count * 0.25)

class ContextRouter:
    """
    Dynamically loads context for BOT100 based on incoming action intents.
    Implements a 3-layer architecture (Core, Domain, Memory) with token budgeting.
    """

    def __init__(self, bot_root: str):
        self.bot_root = bot_root
        self.manifest_path: str = ""
        self.manifest = self._load_manifest()

    @staticmethod
    def prospec_projects_search_roots(bot_root: str) -> list[str]:
        """Canonical ProSpec project directories (repo `projects/` + skill bundle)."""
        roots = [
            os.path.join(bot_root, "projects"),
            os.path.join(bot_root, ".agents", "skills", "prospec", "projects"),
        ]
        return [r for r in roots if os.path.isdir(r)]

    def _load_manifest(self) -> dict[str, Any]:
        candidates = [
            os.path.join(self.bot_root, "context_manifest.json"),
            os.path.join(self.bot_root, "config", "context_manifest.json"),
        ]
        for path in candidates:
            if os.path.exists(path):
                self.manifest_path = path
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        self.manifest_path = candidates[0]
        logger.warning(
            "Manifest not found at %s or %s — routing disabled.",
            candidates[0],
            candidates[1],
        )
        return {}

    def _read_file_safe(self, rel_path: str, strategy: str = "full", max_lines: int = None) -> str:
        """Reads a file with fallback and strategies (full, tail)."""
        abs_path = os.path.join(self.bot_root, rel_path)
        if not os.path.exists(abs_path):
            return f"\n--- {rel_path} (File not found or empty) ---\n"

        try:
            with open(abs_path, encoding="utf-8") as f:
                lines = f.readlines()

            if strategy == "tail":
                # Only read the last X lines
                if max_lines:
                    lines = lines[-max_lines:]
            else:
                if max_lines:
                    lines = lines[:max_lines]

            content = "".join(lines).strip()
            if not content:
                return f"\n--- {rel_path} (Empty) ---\n"
            return f"\n--- {rel_path} ---\n{content}\n"
        except Exception as e:
            logger.error(f"Failed to load context {rel_path}: {e}")
            return f"\n--- {rel_path} (Load Error: {e}) ---\n"

    def _resolve_dynamic_harness(self) -> str:
        """Load most recently touched ProSpec harness from `projects/` or skill `projects/`."""
        candidates: list[tuple[float, str, str]] = []
        for base in self.prospec_projects_search_roots(self.bot_root):
            try:
                for name in os.listdir(base):
                    proj_dir = os.path.join(base, name)
                    if not os.path.isdir(proj_dir):
                        continue
                    harness_path = os.path.join(proj_dir, "harness.json")
                    if os.path.exists(harness_path):
                        candidates.append(
                            (os.path.getmtime(harness_path), proj_dir, name)
                        )
            except OSError:
                continue
        if not candidates:
            return ""

        candidates.sort(key=lambda x: x[0], reverse=True)
        _, proj_dir, active_proj = candidates[0]

        ctx = f"\n--- Active ProSpec Project: {active_proj} ---\n"
        harness_path = os.path.join(proj_dir, "harness.json")
        handoff_path = os.path.join(proj_dir, "handoff.md")

        if os.path.exists(harness_path):
            with open(harness_path, encoding="utf-8") as f:
                h = json.load(f)
                ctx += f"Expert: {h.get('expert')}\n"
                stages = [f"Stage {s['id']} [{s['status']}]: {s['name']}" for s in h.get('stages', [])]
                ctx += "Stages:\n" + "\n".join(stages) + "\n"

        if os.path.exists(handoff_path):
            with open(handoff_path, encoding="utf-8") as f:
                ctx += "\n--- Last Handoff Notes ---\n"
                ctx += "".join(f.readlines()[:20])

        return ctx

    def resolve(self, action: str, params: dict[str, Any] = None) -> dict[str, Any]:
        """
        Translates an action into required context sections based on manifest.
        Returns the resolved text payload and trace metadata.
        """
        if not self.manifest:
            return {"payload": "", "trace": ["Manifest missing"]}

        payload_parts = []
        trace_log = []

        # 1. CORE LAYER (Always)
        trace_log.append("Layer: Core [Added]")
        core_layer = self.manifest.get("layers", {}).get("core", {}).get("components", [])
        for comp in core_layer:
            content = self._read_file_safe(comp["path"], max_lines=comp.get("max_lines"))
            payload_parts.append(content)

        # 2. DOMAIN LAYER (By Trigger Action)
        domain_layer = self.manifest.get("layers", {}).get("domain", {}).get("components", [])
        domain_loaded = False
        for comp in domain_layer:
            triggers = comp.get("triggers", [])
            # Partial substring or exact match routing
            if any(action == t or action.startswith(t) for t in triggers):
                trace_log.append(f"Layer: Domain [{comp.get('id')}] triggered by '{action}'")

                # Check for dynamic loader
                dynamic = comp.get("dynamic_loader")
                if dynamic == "load_active_harness":
                    payload_parts.append(self._resolve_dynamic_harness())

                # Load specified paths
                for path in comp.get("paths", []):
                    # Simplistic handling: if path ends with '/', we could list dir, but for now we handle exact files.
                    if not path.endswith("/"):
                        payload_parts.append(self._read_file_safe(path))

                domain_loaded = True
                break # Limit to first matching domain context

        if not domain_loaded:
            trace_log.append(f"Layer: Domain [None matched for action '{action}']")

        # 3. MEMORY LAYER (Recency)
        trace_log.append("Layer: Memory [Added]")
        memory_layer = self.manifest.get("layers", {}).get("memory", {}).get("components", [])
        for comp in memory_layer:
            cond = comp.get("condition", "always")
            if cond == "always" or (cond == "on_retry_or_failure" and params and params.get("is_retry")):
                content = self._read_file_safe(
                    comp["path"],
                    strategy=comp.get("strategy", "tail"),
                    max_lines=comp.get("max_lines", 20)
                )
                payload_parts.append(content)

        # 4. Truncate / Assembly
        # Token estimation: ASCII ≈ 0.25 tok/char, CJK ≈ 1.5 tok/char on average.
        # Use a weighted estimate based on actual content mix.
        final_payload = "".join(payload_parts)
        max_budget_tokens = 4000
        estimated_tokens = _estimate_tokens(final_payload)

        if estimated_tokens > max_budget_tokens:
            # Binary-search for the right truncation point
            lo, hi = 0, len(final_payload)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if _estimate_tokens(final_payload[:mid]) <= max_budget_tokens:
                    lo = mid
                else:
                    hi = mid - 1
            final_payload = final_payload[:lo] + "\n...[CONTEXT TRUNCATED]...\n"
            trace_log.append(f"Budget Cut: ~{estimated_tokens} tokens > {max_budget_tokens}. Truncated to ~{lo} chars.")

        return {
            "payload": final_payload,
            "trace": trace_log,
            "loaded_chars": len(final_payload)
        }

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="BOT100 Context Router CLI")
    parser.add_argument("action", help="The action/intent to resolve (e.g., prospec_resume, scrape_policy)")
    parser.add_argument("--json", action="store_true", help="Output raw JSON with trace")
    args = parser.parse_args()

    bot_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    router = ContextRouter(bot_root)
    result = router.resolve(args.action)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("\n".join([f"🛠️ [TRACE] {t}" for t in result["trace"]]))
        print("\n" + "="*50 + "\n")
        print(result["payload"])
        print("\n" + "="*50 + "\n")
