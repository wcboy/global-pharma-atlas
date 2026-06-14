"""SystemPromptBuilder — layered system prompt assembly for BOT100.

See BOT100_SYSTEM_PROMPT_PLAN.md (§2, §3) for the layered architecture.

Static layers (L0-L6) are loaded once at __init__ and cached as immutable
strings. Dynamic layers (L4_dynamic, L7, L8) are rebuilt per build() call
from a BuilderContext.

Missing identity files degrade to a `(file missing)` placeholder rather
than raising — the agent must still boot even with a partially broken
home directory.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .token_counter import _count_text  # internal but stable enough

VERSION = "1.0.0"


@dataclass(frozen=True)
class PromptLayer:
    """One assembled layer with its name, content, and token estimate."""

    name: str
    content: str
    token_estimate: int


@dataclass
class BuilderContext:
    """Per-call dynamic context for build().

    Attributes
    ----------
    max_turns : int
        Used by L4_dynamic turn-budget hint.
    conv_id : Optional[str]
        Surfaced in L8 runtime facts for traceability.
    slash_expert : Optional[str]
        Already-detected Expert route (e.g., "IEVBP"). Triggers L7.
    slash_pre_create : bool
        Whether the matched expert needs pre-create dialog.
    slash_stripped_text : Optional[str]
        User text with the /EXPERT_ID prefix removed.
    slash_description : str
        Expert description from intent_router.json.
    expert_route_source : str
        `slash` when explicitly invoked by /EXPERT_ID, `intent_router` when
        inferred from natural language.
    expert_route_confidence : Optional[float]
        IntentRouter confidence when available.
    expert_route_keywords : list[str]
        Matched keyword/pattern breadcrumbs for routing transparency.
    extra_user_system : str
        Appended verbatim after L8 (req.system in append mode).
    replace_with : Optional[str]
        Bypass the entire builder and return this string from build().
    """

    max_turns: int = 12
    conv_id: str | None = None
    slash_expert: str | None = None
    slash_pre_create: bool = False
    slash_stripped_text: str | None = None
    slash_description: str = ""
    expert_route_source: str = "slash"
    expert_route_confidence: float | None = None
    expert_route_keywords: list[str] = field(default_factory=list)
    extra_user_system: str = ""
    replace_with: str | None = None


# ── Identity file mapping ────────────────────────────────────────────────

_IDENTITY_FILES = {
    "claude_md": "CLAUDE.md",
    "identity": "IDENTITY.md",
    "soul": "SOUL.md",
    "user": "USER.md",
    "tools": "TOOLS.md",
    "memory_index": "memory/INDEX.md",
    "experts_index": ".agents/skills/prospec/experts/INDEX.md",
    "thesis_skills": ".agents/skills/prospec/THESIS_AGENT_SKILLS.md",
}

# Regex to lift the P0 block out of CLAUDE.md.
_P0_PATTERN = re.compile(
    r"##\s*P0[^\n]*\n(.*?)(?=\n---|\n##\s|\Z)",
    re.DOTALL,
)

# Regex to lift the ProSpec section out of CLAUDE.md.
_PROSPEC_PATTERN = re.compile(
    r"##\s*ProSpec[^\n]*\n(.*?)(?=\n---\n##\s|\n## (?!ProSpec))",
    re.DOTALL,
)


def _safe_read(path: Path) -> str | None:
    """Read file or return None if missing/unreadable."""
    try:
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _missing(layer_id: str, path: str) -> str:
    return f"[{layer_id}] (file missing: {path})"


# ── Builder ──────────────────────────────────────────────────────────────


class SystemPromptBuilder:
    """Assemble BOT100's system prompt from layered identity files.

    Thread safety
    -------------
    Static layers are computed once in __init__ and stored as immutable
    strings. build() reads them and computes the dynamic layers from the
    given BuilderContext. No shared mutable state.

    Disable switch
    --------------
    If the env var BOT100_DISABLE_PROMPT_BUILDER is truthy and the caller
    checks `is_disabled()` before invoking the builder, the chat_server
    can fall back to the legacy raw-string path.
    """

    VERSION = VERSION

    def __init__(
        self,
        bot100_home: Path,
        *,
        compact: bool = False,
        identity_overrides: dict[str, str] | None = None,
    ) -> None:
        self.bot100_home = Path(bot100_home)
        self.compact = compact
        self.identity_overrides = dict(identity_overrides or {})

        # Resolve identity file paths (overrides win).
        self._paths: dict[str, Path] = {}
        for key, default_rel in _IDENTITY_FILES.items():
            override = self.identity_overrides.get(key)
            if override is not None:
                self._paths[key] = Path(override)
            else:
                self._paths[key] = self.bot100_home / default_rel

        # Pre-compute static layers (cached).
        self._l0 = self._build_l0_identity()
        self._l1 = self._build_l1_runtime()
        self._l2 = self._build_l2_discipline()
        self._l3 = self._build_l3_user() if not compact else ""
        self._l4_static = self._build_l4_tools_static()
        self._l5 = self._build_l5_prospec() if not compact else ""
        self._l6 = self._build_l6_memory() if not compact else ""

    # ── Public API ──────────────────────────────────────────────────

    @staticmethod
    def is_disabled() -> bool:
        """True if the operator has set BOT100_DISABLE_PROMPT_BUILDER."""
        return os.environ.get("BOT100_DISABLE_PROMPT_BUILDER", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    def build(self, ctx: BuilderContext) -> str:
        """Assemble the final system prompt string.

        If ``ctx.replace_with`` is non-None, it short-circuits the builder
        and is returned verbatim — this lets callers bypass injection on a
        per-request basis (e.g., for benchmarking or replays).
        """
        if ctx.replace_with is not None:
            return ctx.replace_with
        return _join_layers(self.build_layered(ctx))

    def build_layered(self, ctx: BuilderContext) -> list[PromptLayer]:
        """Same as build(), but preserves layer structure for /preview."""
        layers: list[PromptLayer] = []

        def add(name: str, body: str) -> None:
            if not body:
                return
            wrapped = _wrap_layer(name, body)
            layers.append(
                PromptLayer(
                    name=name,
                    content=wrapped,
                    token_estimate=_count_text(wrapped),
                )
            )

        add("L0_identity", self._l0)
        add("L1_runtime", self._l1)
        add("L2_discipline", self._l2)
        add("L3_user", self._l3)
        add("L4_tools_static", self._l4_static)
        add("L5_prospec", self._l5)
        add("L6_memory", self._l6)
        add("L4_tools_dynamic", self._build_l4_tools_dynamic(ctx))
        add("L7_slash", self._build_l7_slash(ctx))
        add("L8_runtime_facts", self._build_l8_runtime_facts(ctx))

        if ctx.extra_user_system.strip():
            add("user_extra_system", ctx.extra_user_system.strip())

        return layers

    def total_token_estimate(self, ctx: BuilderContext) -> int:
        return sum(layer.token_estimate for layer in self.build_layered(ctx))

    # ── Static layers ───────────────────────────────────────────────

    def _build_l0_identity(self) -> str:
        """Identity anchor + P0 hard constraints. Cannot be overridden."""
        identity_text = _safe_read(self._paths["identity"])
        claude_text = _safe_read(self._paths["claude_md"])

        parts: list[str] = []

        if identity_text:
            # Take everything up to the first "## 启动协议" header (which is
            # ops detail, not identity).
            head = identity_text.split("## 启动协议", 1)[0].strip()
            parts.append(head)
        else:
            parts.append(_missing("L0_identity", str(self._paths["identity"])))

        if claude_text:
            match = _P0_PATTERN.search(claude_text)
            if match:
                p0_block = match.group(0).strip()
                parts.append(p0_block)
            else:
                parts.append("## P0 硬约束\n(P0 section not detected in CLAUDE.md)")
        else:
            parts.append(_missing("L0_identity:P0", str(self._paths["claude_md"])))

        return "\n\n".join(parts)

    def _build_l1_runtime(self) -> str:
        """Runtime contract — describes the harness BOT100 lives inside."""
        return (
            "你正在被 BOT100 chat_server (FastAPI + SSE) 包装运行。\n"
            "- 你的输出会以 SSE event 流式发送给前端，用户可以中途按 Stop 中断。\n"
            "- 工具调用的 result 会以 `{status, output, error, duration_ms}` 结构返回给你；"
            "`status` 为 `success` 才表示调用成功，否则需要切换策略而非重试同一调用。\n"
            "- 标记为 `permission='approve'` 的工具不能在聊天面板自动执行，会以 `skipped` 返回；"
            "需要这些工具时请明确告知用户去 operator UI 触发。\n"
            "- 你看到的工具列表由 `_RUNTIME.registry` 决定，不存在的工具不要凭空调用。\n"
            "- 上下文模型支持 1M token，预算充裕；但仍要避免无意义的工具重复调用。"
        )

    def _build_l2_discipline(self) -> str:
        """Research discipline from SOUL.md."""
        text = _safe_read(self._paths["soul"])
        if text is None:
            return _missing("L2_discipline", str(self._paths["soul"]))
        return text.strip()

    def _build_l3_user(self) -> str:
        """User profile from USER.md."""
        text = _safe_read(self._paths["user"])
        if text is None:
            return _missing("L3_user", str(self._paths["user"]))
        return text.strip()

    def _build_l4_tools_static(self) -> str:
        """Tool inventory description from TOOLS.md (static portion)."""
        text = _safe_read(self._paths["tools"])
        if text is None:
            return _missing("L4_tools_static", str(self._paths["tools"]))
        return text.strip()

    def _build_l5_prospec(self) -> str:
        """ProSpec protocol pointer + Expert table."""
        claude_text = _safe_read(self._paths["claude_md"])
        experts_text = _safe_read(self._paths["experts_index"])
        thesis_skills_text = _safe_read(self._paths["thesis_skills"])

        parts: list[str] = []

        if claude_text:
            match = _PROSPEC_PATTERN.search(claude_text)
            if match:
                parts.append(match.group(0).strip())
            else:
                parts.append("## ProSpec\n(ProSpec section not detected in CLAUDE.md)")
        else:
            parts.append(_missing("L5_prospec:CLAUDE", str(self._paths["claude_md"])))

        if experts_text:
            # Take just the "已注册 Experts" table — that's the part the model
            # needs at decision time. The rest is operator docs.
            head = experts_text.split("## Expert 目录结构规范", 1)[0].strip()
            parts.append(head)
        else:
            parts.append(_missing("L5_prospec:experts", str(self._paths["experts_index"])))

        if thesis_skills_text:
            parts.append(thesis_skills_text.strip())
        else:
            parts.append(_missing("L5_prospec:thesis_skills", str(self._paths["thesis_skills"])))

        return "\n\n".join(parts)

    def _build_l6_memory(self) -> str:
        """Memory protocol — when to read INDEX.md, when to write to which category."""
        text = _safe_read(self._paths["memory_index"])

        protocol = (
            "## 记忆访问协议\n"
            "- **何时读**: 用户问到历史决策、过去爬过的政策、之前的研究结论时，"
            "先读 `memory/INDEX.md` → 定位到对应子目录的 `INDEX.md` → 再读具体文件。\n"
            "- **何时写**: 仅在用户明确要求记住、或运行时遇到错误/积累经验时写。\n"
            "  - 错误 → `memory/learnings/ERRORS.md`\n"
            "  - 经验 → `memory/learnings/LEARNINGS.md`\n"
            "  - 高频偏好 → `memory/5_preferences/self_improving.md`\n"
            "- **不写**: 一次性任务的临时状态、可以从 git 历史推出的事实、当前对话中正在发生的事。"
        )

        if text is None:
            return protocol + "\n\n" + _missing("L6_memory:INDEX", str(self._paths["memory_index"]))

        # Take the Quick Stats + first 5 category overviews; skip operator-only sections.
        head = text.split("## 0 — Daily Logs", 1)[0].strip()
        return protocol + "\n\n" + head

    # ── Dynamic layers ──────────────────────────────────────────────

    def _build_l4_tools_dynamic(self, ctx: BuilderContext) -> str:
        """turn budget + web_search + baidu_search guidance.

        These three blocks were previously assembled by chat_server's
        _agentic_turn_budget_hint / _agentic_web_search_guidance /
        _agentic_baidu_search_hint. Strings preserved verbatim; only the
        outer `[Agentic Experts — ...]` headers are kept since the
        existing test fixtures rely on them.
        """
        parts: list[str] = []
        parts.append(_turn_budget_block(ctx.max_turns))
        parts.append(_web_search_block())
        parts.append(_baidu_search_block())
        return "\n\n".join(parts)

    def _build_l7_slash(self, ctx: BuilderContext) -> str:
        """Expert routing hint (slash command or natural-language match)."""
        if not ctx.slash_expert:
            return ""
        candidate = ctx.slash_expert
        rest = ctx.slash_stripped_text or ""
        evidence = ", ".join(ctx.expert_route_keywords[:8]) or "(none)"
        confidence = (
            f"{ctx.expert_route_confidence:.2f}"
            if ctx.expert_route_confidence is not None
            else "n/a"
        )
        return (
            "[PROSPEC EXPERT ROUTE ACTIVE]\n"
            f"Route source: {ctx.expert_route_source}; expert={candidate}; "
            f"confidence={confidence}; evidence={evidence}.\n"
            f"Per ProSpec protocol, route this request to the {candidate} research path. "
            f"Expert description: {ctx.slash_description}.\n"
            f"requires_pre_create={ctx.slash_pre_create}.\n"
            "If requires_pre_create=True, do not jump straight into project execution. "
            "First run the Expert's pre-create clarification/dialogue behavior and "
            "produce a clear readiness checkpoint before calling `prospec_create`. "
            "If a ProSpec project already exists, call `prospec_resume` before continuing.\n"
            f"User's current request (route prefix removed when present): {rest}"
        )

    def _build_l8_runtime_facts(self, ctx: BuilderContext) -> str:
        """Clock + conv facts (rebuilt every turn — tool follow-ups can span minutes)."""
        try:
            utc = datetime.now(UTC)
            local = datetime.now().astimezone()
        except Exception:  # noqa: BLE001
            return ""

        lines = [
            "[Agentic Experts — runtime clock]",
            "These timestamps come from the chat server. Use them whenever the user asks for "
            '"current time", "现在几点", "今天/本周", recency of news, or policy effective dates, '
            "unless they explicitly specify another timezone.",
            f"- UTC: {utc.strftime('%Y-%m-%d %H:%M:%S')} ({utc.isoformat(timespec='seconds')})",
            f"- Server local ({local.tzname()}): {local.strftime('%Y-%m-%d %H:%M:%S')} "
            f"({local.isoformat(timespec='seconds')})",
        ]
        if ctx.conv_id:
            lines.append(f"- Conversation: {ctx.conv_id}")
        return "\n".join(lines)


# ── Helpers ──────────────────────────────────────────────────────────────


def _wrap_layer(name: str, body: str) -> str:
    return f"[{name}]\n{body.rstrip()}"


def _join_layers(layers: list[PromptLayer]) -> str:
    return "\n\n".join(layer.content for layer in layers)


# ── Dynamic-layer block builders (re-exportable as thin wrappers) ────────


def _turn_budget_block(max_turns: int) -> str:
    return (
        "[Agentic Experts — turn budget]\n"
        f"This request is capped at {max_turns} agentic rounds (each round = one model "
        "completion plus any tool calls it requests in that step).\n"
        "Use `web_search` sparingly (typically 1–2 calls per user question). If a tool errors, "
        "rephrase the query, switch approach, or answer from context — do not loop the same "
        "failing call many times.\n"
        "中文版：有最大「模型+工具」轮次。web_search 不要无意义重复；失败后换策略或说明限制。"
    )


def _web_search_block() -> str:
    return (
        "[Agentic Experts — web_search / 事实检索]\n"
        "When you call `web_search` for **factual** or **current-events** questions (政策、"
        "价格、获批、指南、新闻时间线等), **rewrite the `query` argument** so it is not a "
        "single narrow keyword: add dimensions the user would care about (时间范围/地区/主体"
        "机构/同义词/英文检索词/official vs media), and split into complementary angles if one "
        "query cannot cover all.\n"
        "Goal: one search should gather enough web evidence to fully answer the user, reducing "
        "back-and-forth tool spam.\n"
        "中文版：事实类联网检索时，请在工具的 `query` 里主动扩展检索维度（时间、地域、机构、"
        "同义表述、双语关键词、权威来源），必要时用更宽的上位概念再收敛，避免只打一个过窄的词"
        "就结束。"
    )


def _baidu_search_block() -> str:
    return (
        "[Agentic Experts — Baidu_Search / 百度千帆]\n"
        "For **Chinese policy detail** (医保、NMPA、集采、省级医保局、卫健委、价格挂网、指南"
        "共识等), prefer the **`Baidu_Search`** tool (百度千帆) when it is available — mainland "
        "indexing and references are often stronger than generic `web_search` for these topics.\n"
        "Pick ``access_mode`` deliberately: `web_search` → raw references; `ai_search_generations` "
        "→ doc-style 智能搜索生成 path; `ai_search_chat` → search + model summary (supports "
        "``search_source``, ``resource_type_filter``, deep search via ``extra``); `web_summary` → "
        "high-throughput web digest; `knowledgebases_search` → RAG (requires ``knowledge_base_id``); "
        "`chat_completions` → plain ERNIE chat for post-processing.\n"
        "Requires ``QIANFAN_API_KEY`` on the server.\n"
        "中文版：中文政策与大陆监管落地信息优先走 `Baidu_Search`，按任务选对 `access_mode`；"
        "知识库检索务必带 `knowledge_base_id`（或 extra 同名字段）。"
    )
