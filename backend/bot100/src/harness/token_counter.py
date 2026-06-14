"""TokenCounter — context-window estimator with provider-side calibration.

Why this exists
---------------
The frontend ring-chart needs a stable, per-conversation estimate of how
much of the model's context window is used. Three constraints make this
non-trivial:

1. **No native tokenizer** for MIMO/GLM/MiniMax. They expose Anthropic-
   style usage frames in streaming responses, but no standalone counting
   endpoint. We can't ask "how many tokens are these messages?" without
   sending them.
2. **cl100k_base drifts** — OpenAI's BPE tokenizer is closest to a
   universal yardstick we have, but for CJK-heavy content it under-
   counts and for JSON tool calls it under-counts framing.
3. **Each conversation has its own usage history.** When the provider
   emits ``usage.input_tokens`` after a turn, we treat that as ground
   truth and compute ``calibration_ratio = actual / local_estimate``.
   The next turn's estimate gets multiplied by that ratio. After 2-3
   turns the ratio converges and the UI tracks within ~3-5% of reality.

Approach
--------
- Per-block accounting: each Anthropic content block (text, thinking,
  tool_use, tool_result) is counted with appropriate framing overhead.
- Local baseline: tiktoken cl100k_base if available, else CJK-aware
  character heuristic (~0.6 token/char for CJK + ~0.25/char for ASCII).
- Calibration: caller passes ``calibration_ratio`` (default 1.0) to apply
  on top of the local estimate. The chat_server is responsible for
  storing/updating this ratio in ConversationStore from ``usage`` events.

Public surface
--------------
- ``TokenCounter`` — singleton-style counter
- ``count(messages, provider=None, system="", calibration_ratio=1.0)``
  → ``{input_tokens, context_limit, percent, calibration_ratio, source}``
- ``CONTEXT_LIMITS`` — static map of provider tag → context window size
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from threading import Lock
from typing import Any

logger = logging.getLogger(__name__)

# ── Context window limits, by provider tag ────────────────────────────
# Values in tokens. Sourced from each provider's docs / model card.
# When llm_config.json declares an explicit ``context_limit`` field for
# a provider, that value wins (TokenCounter merges at construction time).
CONTEXT_LIMITS: dict[str, int] = {
    "MIMO": 1_048_576,        # MiMo v2.5 Pro, 1M context
    "GLM": 1_048_576,         # GLM-5.1 via api.svips.org, 1M context
    "ANTHROPIC": 200_000,     # Claude Sonnet 4
    "MINIMAX": 200_000,       # MiniMax-M2.7
    "GEMINI": 1_048_576,      # Gemini 2.5 Flash
    "OPENAI": 128_000,        # gpt-4o family
    "DEEPSEEK": 128_000,      # deepseek-chat
    "SILICONFLOW": 128_000,   # Pro/zai-org/GLM-5
    "OPENROUTER": 128_000,    # qwen/qwen3.6-plus:free
    "MODELARTS": 128_000,     # glm-5
    "ZHIPU": 128_000,         # glm-4-plus
}
DEFAULT_CONTEXT_LIMIT = 128_000

# Per-block framing overhead (tokens). Empirically tuned against
# Anthropic's count_tokens endpoint for short-to-medium messages.
_FRAME_PER_MESSAGE = 4         # role tag + boundary tokens
_FRAME_PER_TEXT_BLOCK = 1      # negligible
_FRAME_PER_THINKING_BLOCK = 6  # <thinking> markers in some providers
_FRAME_PER_TOOL_USE = 12       # JSON envelope + id + name keys
_FRAME_PER_TOOL_RESULT = 8     # JSON envelope + tool_use_id key
_FRAME_PER_SYSTEM = 3


# ── Local tokenizer (lazy-loaded) ──────────────────────────────────────
_TIKTOKEN_LOCK = Lock()
_TIKTOKEN_ENCODER: Any = None
_TIKTOKEN_LOADED = False


def _get_encoder() -> Any:
    """Lazily load tiktoken cl100k_base. Returns ``None`` if unavailable."""
    global _TIKTOKEN_ENCODER, _TIKTOKEN_LOADED
    if _TIKTOKEN_LOADED:
        return _TIKTOKEN_ENCODER
    with _TIKTOKEN_LOCK:
        if _TIKTOKEN_LOADED:
            return _TIKTOKEN_ENCODER
        try:
            import tiktoken  # type: ignore
            _TIKTOKEN_ENCODER = tiktoken.get_encoding("cl100k_base")
        except Exception as exc:  # noqa: BLE001
            logger.warning("tiktoken unavailable, falling back to char heuristic: %s", exc)
            _TIKTOKEN_ENCODER = None
        _TIKTOKEN_LOADED = True
        return _TIKTOKEN_ENCODER


def _is_cjk(ch: str) -> bool:
    cp = ord(ch)
    # CJK Unified Ideographs + extensions, Hiragana, Katakana, Hangul
    return (
        0x3040 <= cp <= 0x30FF
        or 0x3400 <= cp <= 0x4DBF
        or 0x4E00 <= cp <= 0x9FFF
        or 0xAC00 <= cp <= 0xD7AF
        or 0xF900 <= cp <= 0xFAFF
        or 0x20000 <= cp <= 0x2FFFF
    )


def _heuristic_count(text: str) -> int:
    """Char-based fallback: ~0.6 tok/CJK char + ~0.25 tok/ASCII char."""
    if not text:
        return 0
    cjk = 0
    other = 0
    for ch in text:
        if _is_cjk(ch):
            cjk += 1
        else:
            other += 1
    # Round up — under-counting is worse than over-counting for context guards
    return int(cjk * 0.6 + other * 0.25 + 0.999)


def _count_text(text: str) -> int:
    if not text:
        return 0
    enc = _get_encoder()
    if enc is None:
        return _heuristic_count(text)
    try:
        return len(enc.encode(text, disallowed_special=()))
    except Exception:  # noqa: BLE001
        return _heuristic_count(text)


# ── Block-level counting ──────────────────────────────────────────────


def _count_block(block: Any) -> int:
    """Count one Anthropic-style content block (or fall through for str)."""
    if isinstance(block, str):
        return _count_text(block) + _FRAME_PER_TEXT_BLOCK
    if not isinstance(block, dict):
        return 0
    btype = block.get("type", "")
    if btype == "text":
        return _count_text(str(block.get("text", ""))) + _FRAME_PER_TEXT_BLOCK
    if btype == "thinking":
        # Some providers strip thinking from history; still account for what's
        # there in case it's preserved (e.g., MIMO inline mode).
        return _count_text(str(block.get("thinking") or block.get("text", ""))) + _FRAME_PER_THINKING_BLOCK
    if btype == "tool_use":
        # Cost = name + serialised input + envelope
        name_cost = _count_text(str(block.get("name", "")))
        try:
            input_serial = json.dumps(block.get("input", {}), ensure_ascii=False)
        except (TypeError, ValueError):
            input_serial = str(block.get("input", ""))
        return name_cost + _count_text(input_serial) + _FRAME_PER_TOOL_USE
    if btype == "tool_result":
        content = block.get("content", "")
        if isinstance(content, list):
            inner = sum(_count_block(b) for b in content)
        else:
            inner = _count_text(str(content))
        return inner + _FRAME_PER_TOOL_RESULT
    if btype == "image":
        # Anthropic charges ~1.6 tokens / image tile; we don't have dimensions
        # at count time, so rough estimate.
        return 1500
    # Unknown block type — count whatever string fields it has
    parts = [str(v) for v in block.values() if isinstance(v, str)]
    return _count_text(" ".join(parts))


def _count_message(message: dict[str, Any]) -> int:
    """Count a single role-bearing message dict."""
    content = message.get("content", "")
    if isinstance(content, str):
        body = _count_text(content) + _FRAME_PER_TEXT_BLOCK
    elif isinstance(content, list):
        body = sum(_count_block(b) for b in content)
    else:
        body = 0
    return body + _FRAME_PER_MESSAGE


# ── Public API ────────────────────────────────────────────────────────


@dataclass
class TokenEstimate:
    input_tokens: int
    context_limit: int
    percent: float
    calibration_ratio: float
    source: str  # "tiktoken" | "heuristic"

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "context_limit": self.context_limit,
            "percent": round(self.percent, 2),
            "calibration_ratio": round(self.calibration_ratio, 4),
            "source": self.source,
        }


class TokenCounter:
    """Stateless counter; calibration_ratio passed by caller."""

    def __init__(self, context_overrides: dict[str, int] | None = None) -> None:
        self._limits: dict[str, int] = dict(CONTEXT_LIMITS)
        if context_overrides:
            for k, v in context_overrides.items():
                if isinstance(k, str) and isinstance(v, int) and v > 0:
                    self._limits[k.upper()] = v

    def context_limit(self, provider: str | None) -> int:
        if provider:
            return self._limits.get(provider.upper(), DEFAULT_CONTEXT_LIMIT)
        return DEFAULT_CONTEXT_LIMIT

    def count(
        self,
        messages: list[dict[str, Any]],
        *,
        provider: str | None = None,
        system: str = "",
        calibration_ratio: float = 1.0,
    ) -> TokenEstimate:
        """Estimate token usage for a list of Anthropic-style messages.

        Parameters
        ----------
        messages : list of {role, content}
            ``content`` may be a string or a list of content blocks.
        provider : str | None
            Provider tag; selects context_limit. None → DEFAULT_CONTEXT_LIMIT.
        system : str
            System prompt text. Counted with light framing overhead.
        calibration_ratio : float
            Multiplier applied to the local estimate. Caller (chat_server)
            updates this from observed ``usage.input_tokens`` events.
            Defaults to 1.0 for fresh conversations.
        """
        # Sanity-clamp to avoid runaway ratios on early outliers
        if not (0.2 <= calibration_ratio <= 5.0):
            calibration_ratio = 1.0

        local_total = 0
        if system:
            local_total += _count_text(system) + _FRAME_PER_SYSTEM
        for m in messages:
            local_total += _count_message(m)

        calibrated = int(round(local_total * calibration_ratio))
        limit = self.context_limit(provider)
        percent = (calibrated / limit * 100.0) if limit > 0 else 0.0
        source = "tiktoken" if _get_encoder() is not None else "heuristic"

        return TokenEstimate(
            input_tokens=calibrated,
            context_limit=limit,
            percent=percent,
            calibration_ratio=calibration_ratio,
            source=source,
        )

    @staticmethod
    def derive_calibration_ratio(
        observed_input_tokens: int,
        local_estimate: int,
        prior_ratio: float = 1.0,
        *,
        smoothing: float = 0.5,
    ) -> float:
        """Update calibration_ratio with one observation.

        Uses exponential smoothing so a single noisy turn doesn't whipsaw
        the estimate. ``smoothing=0.5`` means new evidence and prior ratio
        weighted equally — reaches steady-state in 3-4 turns.
        """
        if local_estimate <= 0 or observed_input_tokens <= 0:
            return prior_ratio
        new_ratio = observed_input_tokens / local_estimate
        # Clamp single-turn observation to a sane band before smoothing
        new_ratio = max(0.3, min(3.0, new_ratio))
        blended = smoothing * new_ratio + (1.0 - smoothing) * prior_ratio
        # Final clamp on the blended value
        return max(0.5, min(2.0, blended))


__all__ = [
    "CONTEXT_LIMITS",
    "DEFAULT_CONTEXT_LIMIT",
    "TokenCounter",
    "TokenEstimate",
]
