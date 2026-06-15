"""BOT100 Chat Server — FastAPI bridge between web frontend and the BOT100 harness.

Routes
------
GET  /api/bot100/health     liveness + active provider snapshot
GET  /api/bot100/providers  LLM providers with key-presence flag (drives picker)
GET  /api/bot100/tools      registered MCP tools (name + JSON schema + permission)
POST /api/bot100/chat       SSE stream of the agentic tool-use loop

The chat endpoint runs the BOT100 agentic loop:
    LLM ──tool_use──▶ ToolRegistry.execute ──tool_result──▶ LLM ──▶ ... ──▶ end_turn

Sandbox
-------
``BOT100_HOME`` env var must point at the canonical BOT100 root (this file's
grand-parent). All tool writes are gated by ``tools_io._secure_path`` plus the
secondary ``utils.env_config.assert_inside_sandbox`` guard.

Run
---
    cd backend/bot100
    python -m server.chat_server
or
    uvicorn server.chat_server:app --host 127.0.0.1 --port 8100
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple

# ── Resolve sandbox root + load .env BEFORE importing harness ─────────
_BOT100_HOME = (
    Path(os.environ.get("BOT100_HOME") or Path(__file__).resolve().parent.parent.parent.parent)
    .expanduser()
    .resolve()
)
os.environ["BOT100_HOME"] = str(_BOT100_HOME)
os.chdir(_BOT100_HOME)
_SRC = str(_BOT100_HOME / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from bot100.utils.env_config import EnvConfig, get_bot100_home  # noqa: E402

_ENV = EnvConfig.load(clear_os_environ=False)
# EnvConfig.SecretStore.store() unconditionally strips secrets from
# os.environ regardless of the `clear_os_environ` flag. We need them
# back in os.environ so LLMProviderRegistry can resolve `$env:KEY`
# references when it loads llm_config.json below. Re-export them.
for _name in _ENV.secrets.names():
    _val = _ENV.get_secret(_name)
    if _val:
        os.environ[_name] = _val
get_bot100_home(strict=True)

from bot100.harness.integration import build_runtime_with_context_router  # noqa: E402
from bot100.harness.llm_provider import LLMProviderRegistry  # noqa: E402
from bot100.harness.conversation_store import ConversationStore  # noqa: E402
from bot100.harness.token_counter import TokenCounter  # noqa: E402
from bot100.harness.system_prompt import (  # noqa: E402
    BuilderContext,
    SystemPromptBuilder,
    _baidu_search_block,
    _turn_budget_block,
    _web_search_block,
)
from bot100.intent_router import IntentRouter  # noqa: E402
from bot100.server.conversation_routes import (  # noqa: E402
    get_store as _get_conv_store,
    init_conversation_store,
    router as _conv_router,
)

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

logger = logging.getLogger("BOT100_ChatServer")
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)

# ── Build runtime + provider registry once ────────────────────────────
_RUNTIME = build_runtime_with_context_router(bot_root=str(_BOT100_HOME))
_PROVIDER_REGISTRY: Optional[LLMProviderRegistry] = (
    _RUNTIME.provider_registry if hasattr(_RUNTIME, "provider_registry") else None
)
if _PROVIDER_REGISTRY is None and _RUNTIME.llm_executor is not None:
    _PROVIDER_REGISTRY = _RUNTIME.llm_executor._registry

# ── Intent router (slash-command + keyword routing to ProSpec experts) ─
try:
    _ROUTER: Optional[IntentRouter] = IntentRouter(bot_root=str(_BOT100_HOME))
    _EXPERTS_BY_ID: Dict[str, Dict[str, Any]] = {
        e["expert_id"].upper(): e
        for e in _ROUTER.config.get("experts", [])
        if e.get("enabled", True)
    }
except Exception as exc:  # noqa: BLE001
    logger.warning("IntentRouter unavailable: %s", exc)
    _ROUTER = None
    _EXPERTS_BY_ID = {}

# ── Conversation store + cooperative cancellation registry ────────────
# Each chat stream registers a threading.Event under its request_id so
# POST /api/bot100/abort/{request_id} can flip it. The generator polls
# the event between deltas + tool boundaries (see _chat_stream).
_CONV_STORE: ConversationStore = init_conversation_store(str(_BOT100_HOME / "data"))
_ACTIVE_STREAMS: Dict[str, threading.Event] = {}
_ACTIVE_STREAMS_LOCK = threading.Lock()

# ── Token counter (per-provider context_limit overrides from llm_config) ─
def _build_token_counter() -> TokenCounter:
    overrides: Dict[str, int] = {}
    if _PROVIDER_REGISTRY is not None:
        for p in _PROVIDER_REGISTRY._providers:
            cl = getattr(p, "context_limit", None)
            if isinstance(cl, int) and cl > 0:
                overrides[p.tag.upper()] = cl
    # Fallback: also read raw llm_config.json if registry didn't propagate it
    try:
        cfg_path = _BOT100_HOME / "config" / "llm_config.json"
        if cfg_path.exists():
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            for prov in cfg.get("providers", []):
                tag = prov.get("tag")
                cl = prov.get("context_limit")
                if tag and isinstance(cl, int) and cl > 0:
                    overrides.setdefault(tag.upper(), cl)
    except Exception:  # noqa: BLE001
        logger.exception("Failed to merge context_limit overrides from llm_config.json")
    return TokenCounter(context_overrides=overrides)


_TOKEN_COUNTER: TokenCounter = _build_token_counter()

# Pre-built layered system-prompt assembler. Static layers are loaded
# from BOT100_HOME identity files at import time; dynamic layers (clock,
# turn budget, Expert routing) are rebuilt per request inside _chat_stream.
_SYSTEM_PROMPT_BUILDER: SystemPromptBuilder = SystemPromptBuilder(_BOT100_HOME)
_SYSTEM_PROMPT_BUILDER_COMPACT: SystemPromptBuilder = SystemPromptBuilder(
    _BOT100_HOME, compact=True
)


def _builder_for(*, compact: bool = False) -> SystemPromptBuilder:
    return _SYSTEM_PROMPT_BUILDER_COMPACT if compact else _SYSTEM_PROMPT_BUILDER

# Match leading /EXPERT_ID where EXPERT_ID is letters, digits, underscore.
# Case-insensitive (matches intent_router.json's explicit_expert_bypass contract).
# Whitespace before slash tolerated; trailing whitespace optional.
_SLASH_RE = re.compile(r"^\s*/([A-Za-z][A-Za-z0-9_]*)\b\s*")


# ── FastAPI app ───────────────────────────────────────────────────────
app = FastAPI(
    title="BOT100 Chat Server",
    description="Agentic chat backend for the BOT100 medical-policy research agent.",
    version="1.0.0",
)

_CORS = (
    os.environ.get("BOT100_CHAT_CORS_ORIGINS")
    or "http://localhost:5173"
).split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _CORS if o.strip()],
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# Mount conversation CRUD + file routes under /api/bot100/conv
app.include_router(_conv_router)


# ── Schemas ───────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str = Field(description="user | assistant")
    content: Any = Field(description="string or Anthropic-style content blocks")


class ChatRequest(BaseModel):
    provider: Optional[str] = Field(
        default=None,
        description="LLM provider tag (e.g. 'MIMO', 'ZHIPU'). None = use ACTIVE_LLM_PROVIDER.",
    )
    messages: List[ChatMessage]
    max_turns: int = Field(
        default=12,
        ge=1,
        le=32,
        description="Each turn = one LLM stream + optional tools. Increase if web_search + synthesis needs more hops.",
    )
    system: str = Field(
        default="",
        description=(
            "Appended to the SystemPromptBuilder output (or replaces it entirely "
            "when system_replace=True)."
        ),
    )
    system_replace: bool = Field(
        default=False,
        description=(
            "If True, bypass SystemPromptBuilder and use `system` verbatim. "
            "Use only for benchmarking / replays — the default builder injection "
            "is what gives the model its BOT100 persona."
        ),
    )
    builder_compact: bool = Field(
        default=False,
        description=(
            "If True, use the compact SystemPromptBuilder (skips L3/L5/L6). "
            "Useful for cheap utility calls that do not need full identity."
        ),
    )


# ── Routes ────────────────────────────────────────────────────────────

@app.get("/api/bot100/health")
def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "bot100_home": str(_BOT100_HOME),
        "active_provider": _ENV.get_active_llm_provider(),
        "tool_count": len(_RUNTIME.registry),
        "provider_count": len(_PROVIDER_REGISTRY._providers) if _PROVIDER_REGISTRY else 0,
        "llm_executor": _RUNTIME.llm_executor is not None,
    }


@app.get("/api/bot100/providers")
def providers() -> List[Dict[str, Any]]:
    if _PROVIDER_REGISTRY is None:
        return []
    active = _ENV.get_active_llm_provider().upper()
    out: List[Dict[str, Any]] = []
    for p in _PROVIDER_REGISTRY._providers:
        # is_healthy reflects whether the key resolved + provider hasn't been quarantined
        has_key = bool(p.api_key) and not str(p.api_key).startswith("$env:")
        out.append({
            "tag": p.tag,
            "model": p.model,
            "api_type": p.api_type,
            "has_key": has_key,
            "is_default": p.tag.upper() == active,
            "is_healthy": getattr(p, "is_healthy", has_key),
        })
    return out


@app.get("/api/bot100/tools")
def tools_list() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for schema in _RUNTIME.registry.get_all_schemas():
        perm = _RUNTIME.registry.get_permission(schema["name"])
        out.append({
            "name": schema["name"],
            "description": schema["description"],
            "input_schema": schema.get("input_schema", {}),
            "permission": perm.level,
            "catalog": schema.get("catalog", {}),
        })
    return out


@app.get("/api/bot100/experts")
def experts_list() -> List[Dict[str, Any]]:
    """Return enabled ProSpec experts (drives frontend slash-command menu)."""
    out: List[Dict[str, Any]] = []
    if _ROUTER is None:
        return out
    for expert in _ROUTER.config.get("experts", []):
        if not expert.get("enabled", True):
            continue
        eid = expert["expert_id"]
        kw = expert.get("trigger_keywords", {})
        out.append({
            "expert_id": eid,
            "slash_command": f"/{eid}",
            "description": expert.get("description", ""),
            "requires_pre_create": expert.get("pre_create", {}).get("enabled", False),
            "trigger_keywords_primary": kw.get("primary", []),
        })
    return out


# ── Tool-use loop helpers ─────────────────────────────────────────────


def _extract_text_from_content(content: Any) -> str:
    """Coerce Anthropic-style content (string OR list of blocks) to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
                elif "text" in block and isinstance(block["text"], str):
                    parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return ""


def _latest_user_text(messages: List[Dict[str, Any]]) -> tuple[Optional[int], Any, str]:
    """Return latest user message index, raw content, and plain text."""
    last_user_idx: Optional[int] = None
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].get("role") == "user":
            last_user_idx = i
            break
    if last_user_idx is None:
        return None, None, ""
    raw_content = messages[last_user_idx].get("content")
    return last_user_idx, raw_content, _extract_text_from_content(raw_content)


def _route_hint_from_expert(
    *,
    expert_id: str,
    expert: Dict[str, Any],
    stripped_text: str,
    source: str,
    confidence: float | None = None,
    matched_keywords: List[str] | None = None,
    is_explicit: bool = False,
) -> Dict[str, Any]:
    requires_pre_create = bool(expert.get("pre_create", {}).get("enabled", False))
    return {
        "expert_id": expert_id,
        "description": expert.get("description", ""),
        "requires_pre_create": requires_pre_create,
        "stripped_text": stripped_text,
        "source": source,
        "confidence": confidence,
        "matched_keywords": matched_keywords or [],
        "is_explicit": is_explicit,
    }


def _maybe_apply_expert_route(
    messages: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Detect explicit /EXPERT_ID or natural-language Expert routing.

    Slash routing strips the command prefix before sending the user message
    to the model. Natural-language routing keeps the user text intact and
    injects the route as BuilderContext L7 metadata.
    """
    if not messages or not _EXPERTS_BY_ID:
        return messages, None

    last_user_idx, raw_content, text = _latest_user_text(messages)
    if last_user_idx is None:
        return messages, None
    if not text:
        return messages, None

    match = _SLASH_RE.match(text)
    if match:
        candidate = match.group(1).upper()
        expert = _EXPERTS_BY_ID.get(candidate)
        if expert is None:
            return messages, None

        rest = text[match.end():]
        hint = _route_hint_from_expert(
            expert_id=candidate,
            expert=expert,
            stripped_text=rest,
            source="slash",
            confidence=1.0,
            is_explicit=True,
        )

        new_messages = [dict(m) for m in messages]
        if isinstance(raw_content, str):
            new_messages[last_user_idx]["content"] = rest
        elif isinstance(raw_content, list):
            rebuilt: List[Any] = []
            replaced = False
            for block in raw_content:
                if (
                    not replaced
                    and isinstance(block, dict)
                    and block.get("type") == "text"
                ):
                    new_block = dict(block)
                    new_block["text"] = rest
                    rebuilt.append(new_block)
                    replaced = True
                else:
                    rebuilt.append(block)
            new_messages[last_user_idx]["content"] = rebuilt
        return new_messages, hint

    if _ROUTER is None:
        return messages, None

    try:
        intent_match = _ROUTER.match(text)
    except Exception:  # noqa: BLE001
        logger.exception("IntentRouter failed during chat route matching")
        return messages, None

    expert_id = intent_match.expert_id.upper()
    if expert_id == "UNKNOWN":
        return messages, None
    expert = _EXPERTS_BY_ID.get(expert_id)
    if expert is None:
        return messages, None

    breadcrumbs = [
        *getattr(intent_match, "matched_keywords", []),
        *getattr(intent_match, "matched_patterns", []),
    ]
    hint = _route_hint_from_expert(
        expert_id=expert_id,
        expert=expert,
        stripped_text=text,
        source="intent_router",
        confidence=getattr(intent_match, "confidence", None),
        matched_keywords=breadcrumbs,
        is_explicit=bool(getattr(intent_match, "is_explicit", False)),
    )
    if intent_match.expert_description:
        hint["description"] = intent_match.expert_description
    return messages, hint


def _maybe_apply_slash_command(
    messages: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Backward-compatible alias for older tests/imports."""
    return _maybe_apply_expert_route(messages)


def _ctx_from_request(
    req: "ChatRequest",
    *,
    conv_id: Optional[str],
    slash_hint: Optional[Dict[str, Any]],
) -> BuilderContext:
    """Build a BuilderContext from a ChatRequest + optional Expert-route hint."""
    ctx = BuilderContext(
        max_turns=req.max_turns,
        conv_id=conv_id,
        extra_user_system=(req.system or "").strip(),
    )
    if req.system_replace:
        ctx.replace_with = req.system or ""
        ctx.extra_user_system = ""
    if slash_hint:
        ctx.slash_expert = slash_hint["expert_id"]
        ctx.slash_pre_create = bool(slash_hint["requires_pre_create"])
        ctx.slash_stripped_text = slash_hint.get("stripped_text", "")
        ctx.slash_description = slash_hint.get("description", "")
        ctx.expert_route_source = slash_hint.get("source", "slash")
        ctx.expert_route_confidence = slash_hint.get("confidence")
        ctx.expert_route_keywords = list(slash_hint.get("matched_keywords") or [])
    return ctx


def _build_anthropic_tools() -> List[Dict[str, Any]]:
    """Convert BOT100 registry schemas to Anthropic tool format (matches harness convention)."""
    out: List[Dict[str, Any]] = []
    for schema in _RUNTIME.registry.get_all_schemas():
        raw = schema.get("input_schema", {}) or {}
        properties: Dict[str, Any] = {}
        required: List[str] = []
        for prop_name, prop_def in raw.items():
            cleaned = {k: v for k, v in prop_def.items() if k not in ("required", "default")}
            properties[prop_name] = cleaned
            if prop_def.get("required"):
                required.append(prop_name)
        json_schema: Dict[str, Any] = {"type": "object", "properties": properties}
        if required:
            json_schema["required"] = required
        out.append({
            "name": schema["name"],
            "description": schema["description"],
            "input_schema": json_schema,
        })
    return out


def _execute_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Run a tool from the registry, return JSON-serialisable status payload."""
    tool = _RUNTIME.registry.get(name)
    if tool is None:
        return {"status": "failed", "error": f"Unknown tool: {name}"}

    perm = _RUNTIME.registry.get_permission(name)
    if perm.level == "approve":
        return {
            "status": "skipped",
            "error": (
                f"Tool '{name}' requires 'approve' permission and cannot run "
                "automatically from the chat surface. Use a different tool or "
                "escalate via the operator UI."
            ),
        }

    start = time.monotonic()
    try:
        result = tool.execute(args, {"ticket_id": "chat", "injected_context": ""})
        return {
            "status": result.status,
            "output": result.output,
            "error": result.error,
            "duration_ms": int((time.monotonic() - start) * 1000),
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("Tool %s raised", name)
        return {
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
            "duration_ms": int((time.monotonic() - start) * 1000),
        }


def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ── Backward-compatible thin wrappers ─────────────────────────────────
# Historical callers (and a few external scripts) imported these four
# functions directly. Their bodies now live in harness.system_prompt and
# the chat loop assembles via SystemPromptBuilder. We keep wrappers so
# any out-of-tree consumer keeps working; new code should use the builder.


def _agentic_runtime_clock_suffix() -> str:
    """[Deprecated] Use SystemPromptBuilder._build_l8_runtime_facts instead."""
    body = _SYSTEM_PROMPT_BUILDER._build_l8_runtime_facts(BuilderContext())
    return ("\n\n" + body) if body else ""


def _agentic_turn_budget_hint(max_turns: int) -> str:
    """[Deprecated] Use SystemPromptBuilder._build_l4_tools_dynamic instead."""
    return "\n\n" + _turn_budget_block(max_turns)


def _agentic_web_search_guidance() -> str:
    """[Deprecated] Use SystemPromptBuilder._build_l4_tools_dynamic instead."""
    return "\n\n" + _web_search_block()


def _agentic_baidu_search_hint() -> str:
    """[Deprecated] Use SystemPromptBuilder._build_l4_tools_dynamic instead."""
    return "\n\n" + _baidu_search_block()


def _effective_system_for_token_count(
    conv_id: Optional[str],
    req_system: str,
    *,
    max_turns_hint: int = 12,
    system_replace: bool = False,
    builder_compact: bool = False,
    slash_hint: Optional[Dict[str, Any]] = None,
) -> str:
    """Mirror the system prompt that _chat_stream will hand to the LLM.

    Used by /api/bot100/tokens/count so the frontend's token-budget meter
    matches reality. Same wiring as _chat_stream: SystemPromptBuilder
    (compact or full) + Expert-route detection + extra_user_system append.
    """
    extra = (req_system or "").strip()
    if not extra and conv_id:
        try:
            meta = _get_conv_store().get_meta(conv_id)
            if meta is not None and (meta.system or "").strip():
                extra = (meta.system or "").strip()
        except Exception:  # noqa: BLE001
            logger.exception("token count: meta lookup failed conv=%s", conv_id)

    if SystemPromptBuilder.is_disabled():
        return extra

    builder = _builder_for(compact=builder_compact)
    ctx = BuilderContext(
        max_turns=max_turns_hint,
        conv_id=conv_id,
        extra_user_system=extra,
        replace_with=extra if system_replace else None,
    )
    if slash_hint:
        ctx.slash_expert = slash_hint["expert_id"]
        ctx.slash_pre_create = bool(slash_hint["requires_pre_create"])
        ctx.slash_stripped_text = slash_hint.get("stripped_text", "")
        ctx.slash_description = slash_hint.get("description", "")
        ctx.expert_route_source = slash_hint.get("source", "slash")
        ctx.expert_route_confidence = slash_hint.get("confidence")
        ctx.expert_route_keywords = list(slash_hint.get("matched_keywords") or [])
    return builder.build(ctx)


def _chat_stream(
    req: ChatRequest,
    *,
    conv_id: Optional[str] = None,
    stop_event: Optional[threading.Event] = None,
) -> Generator[str, None, None]:
    """Run the agentic tool-use loop and yield SSE-formatted events.

    Persistence
    -----------
    When ``conv_id`` is supplied, each completed assistant turn (text +
    thinking + tool_use blocks) and each tool_result batch is appended to
    ``data/conversations/{conv_id}/messages.jsonl`` as the loop progresses.
    The user message is expected to have been persisted *before* this
    generator is invoked.

    Cooperative cancellation
    ------------------------
    When ``stop_event`` is supplied, the generator polls it between deltas
    and tool boundaries. On set: emits an ``interrupted`` SSE event,
    persists whatever partial state has accumulated, and exits cleanly.
    The event is registered in ``_ACTIVE_STREAMS[request_id]`` so the
    /abort endpoint can find it.
    """
    request_id = uuid.uuid4().hex[:8]
    if stop_event is not None:
        with _ACTIVE_STREAMS_LOCK:
            _ACTIVE_STREAMS[request_id] = stop_event

    def _interrupted() -> bool:
        return stop_event is not None and stop_event.is_set()

    def _persist(message: Dict[str, Any]) -> None:
        if conv_id is None:
            return
        try:
            _get_conv_store().append_message(conv_id, message)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist message to conv=%s", conv_id)

    try:
        yield _sse({
            "type": "start",
            "request_id": request_id,
            "provider": req.provider,
            "conv_id": conv_id,
        })

        if _PROVIDER_REGISTRY is None or not _PROVIDER_REGISTRY.has_providers:
            yield _sse({"type": "error", "message": "No LLM providers configured. Fill .env with at least one API key."})
            yield _sse({"type": "done", "request_id": request_id})
            return

        messages: List[Dict[str, Any]] = [
            {"role": m.role, "content": m.content} for m in req.messages
        ]

        # Expert-route interception. The hint is folded into the builder's
        # L7_slash layer below; we still emit the legacy SSE event type so the
        # frontend can render an Expert-routing banner without a schema break.
        messages, slash_hint = _maybe_apply_expert_route(messages)
        if slash_hint is not None:
            yield _sse({"type": "slash_hint", **slash_hint})

        builder = _builder_for(compact=req.builder_compact)
        builder_ctx = _ctx_from_request(req, conv_id=conv_id, slash_hint=slash_hint)
        tools_def = _build_anthropic_tools()

        for turn_idx in range(req.max_turns):
            if _interrupted():
                yield _sse({
                    "type": "interrupted",
                    "request_id": request_id,
                    "stage": "between_turns",
                })
                yield _sse({"type": "done", "request_id": request_id})
                return

            yield _sse({"type": "turn_start", "turn": turn_idx + 1, "max_turns": req.max_turns})

            text_buf = ""
            thinking_buf = ""
            tool_calls: List[Dict[str, Any]] = []
            last_provider: Optional[str] = None
            usage_snapshot: Optional[Dict[str, Any]] = None
            # Rebuild every turn: L8 clock and L4_dynamic turn-budget can
            # change between tool follow-ups (minutes apart, max_turns hint
            # carried through).
            if SystemPromptBuilder.is_disabled():
                effective_system = (req.system or "").rstrip()
            else:
                effective_system = builder.build(builder_ctx)

            try:
                stream_gen = _PROVIDER_REGISTRY.call_stream(
                    messages=messages,
                    tools=tools_def,
                    system_prompt=effective_system,
                    provider_tag=req.provider,
                )
                if stream_gen is None:
                    yield _sse({"type": "error", "message": "All providers exhausted (no stream)"})
                    yield _sse({"type": "done", "request_id": request_id})
                    return

                for chunk in stream_gen:
                    if _interrupted():
                        # Persist whatever partial assistant text has accumulated
                        if text_buf:
                            partial_blocks: List[Dict[str, Any]] = [
                                {"type": "text", "text": text_buf}
                            ]
                            _persist({"role": "assistant", "content": partial_blocks})
                        yield _sse({
                            "type": "interrupted",
                            "request_id": request_id,
                            "stage": "mid_stream",
                            "partial_text_length": len(text_buf),
                        })
                        yield _sse({"type": "done", "request_id": request_id})
                        return
                    ctype = chunk.get("type", "")
                    if ctype == "text_delta":
                        delta = chunk.get("text", "")
                        text_buf += delta
                        yield _sse({"type": "text_delta", "text": delta})
                    elif ctype == "thinking_delta":
                        delta = chunk.get("text", "")
                        thinking_buf += delta
                        yield _sse({"type": "thinking_delta", "text": delta})
                    elif ctype == "tool_call":
                        tool_calls.append(chunk)
                        yield _sse({
                            "type": "tool_call",
                            "id": chunk.get("id"),
                            "name": chunk.get("name"),
                            "input": chunk.get("input", {}),
                        })
                    elif ctype == "usage":
                        # Provider may emit a final usage frame with input/output token counts
                        usage_snapshot = chunk
                    elif ctype == "done":
                        last_provider = chunk.get("provider")
                        if "usage" in chunk and isinstance(chunk["usage"], dict):
                            usage_snapshot = chunk["usage"]
            except Exception as exc:  # noqa: BLE001
                logger.exception("LLM stream failed")
                yield _sse({"type": "error", "message": f"LLM error: {type(exc).__name__}: {exc}"})
                yield _sse({"type": "done", "request_id": request_id})
                return

            # Build assistant message for both in-flight history + persistence
            assistant_blocks: List[Dict[str, Any]] = []
            if text_buf:
                assistant_blocks.append({"type": "text", "text": text_buf})
            for tc in tool_calls:
                assistant_blocks.append({
                    "type": "tool_use",
                    "id": tc.get("id", ""),
                    "name": tc.get("name", ""),
                    "input": tc.get("input", {}),
                })
            if assistant_blocks:
                msg = {"role": "assistant", "content": assistant_blocks}
                messages.append(msg)
                _persist(msg)

            # Surface provider usage as a token-tracking signal for the UI
            # AND derive an updated calibration_ratio for future estimates.
            if usage_snapshot:
                observed = (
                    usage_snapshot.get("input_tokens")
                    or usage_snapshot.get("prompt_tokens")
                )
                output = (
                    usage_snapshot.get("output_tokens")
                    or usage_snapshot.get("completion_tokens")
                )
                new_ratio: Optional[float] = None
                if conv_id is not None and isinstance(observed, int) and observed > 0:
                    try:
                        store = _get_conv_store()
                        cur_meta = store.get_meta(conv_id)
                        prior_ratio = (
                            cur_meta.calibration_ratio if cur_meta else 1.0
                        )
                        # Local estimate of what we just sent (without ratio applied):
                        local_est = _TOKEN_COUNTER.count(
                            messages,
                            provider=req.provider,
                            system=effective_system,
                            calibration_ratio=1.0,
                        ).input_tokens
                        new_ratio = TokenCounter.derive_calibration_ratio(
                            observed_input_tokens=observed,
                            local_estimate=local_est,
                            prior_ratio=prior_ratio,
                        )
                        store.update_meta(
                            conv_id,
                            total_tokens=observed,
                            calibration_ratio=new_ratio,
                        )
                    except Exception:  # noqa: BLE001
                        logger.exception(
                            "Failed to update token count / calibration for conv=%s",
                            conv_id,
                        )
                yield _sse({
                    "type": "usage",
                    "request_id": request_id,
                    "input_tokens": observed,
                    "output_tokens": output,
                    "calibration_ratio": new_ratio,
                })

            yield _sse({"type": "turn_done", "turn": turn_idx + 1, "provider": last_provider})

            if not tool_calls:
                yield _sse({"type": "done", "request_id": request_id, "provider": last_provider})
                return

            # Execute each tool; feed results back into the loop
            tool_result_blocks: List[Dict[str, Any]] = []
            for tc in tool_calls:
                if _interrupted():
                    if tool_result_blocks:
                        _persist({"role": "user", "content": tool_result_blocks})
                    yield _sse({
                        "type": "interrupted",
                        "request_id": request_id,
                        "stage": "during_tools",
                    })
                    yield _sse({"type": "done", "request_id": request_id})
                    return
                tool_id = tc.get("id", "")
                tool_name = tc.get("name", "")
                tool_input = tc.get("input", {}) or {}
                yield _sse({
                    "type": "tool_execution_start",
                    "id": tool_id,
                    "name": tool_name,
                    "input": tool_input,
                })
                result = _execute_tool(tool_name, tool_input)
                yield _sse({
                    "type": "tool_execution_end",
                    "id": tool_id,
                    "name": tool_name,
                    "result": result,
                })
                content = (
                    json.dumps(result.get("output"), ensure_ascii=False)
                    if result.get("status") == "success"
                    else f"Error: {result.get('error', 'unknown')}"
                )
                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": tool_id,
                    "content": content,
                })
            if tool_result_blocks:
                msg = {"role": "user", "content": tool_result_blocks}
                messages.append(msg)
                _persist(msg)

        yield _sse({"type": "max_turns_reached", "max_turns": req.max_turns})
        yield _sse({"type": "done", "request_id": request_id})
    finally:
        if stop_event is not None:
            with _ACTIVE_STREAMS_LOCK:
                _ACTIVE_STREAMS.pop(request_id, None)


# ── Conversation-aware chat helpers ──────────────────────────────────


def _inline_file_content(conv_id: str, file_id: str) -> str:
    """Render an uploaded file as a tagged text snippet for inline injection.

    Small text-like files are inlined verbatim; binaries get a structured
    reference (path included) so the agent can dispatch parse_pdf/read_file
    against them.
    """
    store = _get_conv_store()
    fm = store.get_file_meta(conv_id, file_id)
    path = store.get_file_path(conv_id, file_id)
    if fm is None or path is None:
        return f"<file id=\"{file_id}\" status=\"missing\"/>"
    text_exts = (".txt", ".md", ".markdown", ".json", ".jsonl", ".csv", ".tsv",
                 ".py", ".js", ".ts", ".tsx", ".html", ".log", ".yml", ".yaml")
    is_text = (fm.mime_type or "").startswith("text/") or fm.filename.lower().endswith(text_exts)
    if not is_text or fm.size > 200 * 1024:
        return (
            f"<file id=\"{file_id}\" name=\"{fm.filename}\" mime=\"{fm.mime_type}\" "
            f"size=\"{fm.size}\" path=\"{path}\"/>"
        )
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return f"<file id=\"{file_id}\" status=\"read_error\"/>"
    return f"<file id=\"{file_id}\" name=\"{fm.filename}\">\n{text}\n</file>"


def _build_user_message_with_files(
    conv_id: str,
    user_message: Any,
    file_ids: List[str],
) -> Dict[str, Any]:
    """Compose a user message dict, prepending file contents if file_ids supplied."""
    file_parts: List[str] = []
    for fid in file_ids or []:
        file_parts.append(_inline_file_content(conv_id, fid))
    file_blob = "\n\n".join(p for p in file_parts if p)

    if isinstance(user_message, str):
        if file_blob:
            return {"role": "user", "content": f"{file_blob}\n\n{user_message}"}
        return {"role": "user", "content": user_message}
    if isinstance(user_message, list):
        if file_blob:
            return {
                "role": "user",
                "content": [{"type": "text", "text": file_blob}, *user_message],
            }
        return {"role": "user", "content": user_message}
    # Fallback: stringify
    return {"role": "user", "content": str(user_message)}


# ── Routes ────────────────────────────────────────────────────────────


class ConvChatRequest(BaseModel):
    user_message: Any = Field(description="Plain string OR Anthropic-style content blocks")
    provider: Optional[str] = None
    max_turns: int = Field(
        default=12,
        ge=1,
        le=32,
        description="Each turn = one LLM stream + optional tools. Increase if web_search + synthesis needs more hops.",
    )
    file_ids: List[str] = Field(default_factory=list)
    extra_system: str = Field(default="", description="Appended to conversation's stored system prompt")


@app.post("/api/bot100/chat")
def chat(req: ChatRequest) -> StreamingResponse:
    """Legacy stateless chat — no conv_id, no persistence, no abort hook.

    Retained so existing scripts and the original frontend keep working
    while the new conv-aware flow rolls out.
    """
    return StreamingResponse(_chat_stream(req), media_type="text/event-stream")


@app.post("/api/bot100/conv/{conv_id}/chat")
def conv_chat(conv_id: str, req: ConvChatRequest) -> StreamingResponse:
    """Conversation-scoped chat: history loaded from JSONL, assistant turns
    persisted as the stream progresses, abortable via /api/bot100/abort.
    """
    store = _get_conv_store()
    meta = store.get_meta(conv_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")

    user_msg = _build_user_message_with_files(conv_id, req.user_message, req.file_ids)
    store.append_message(conv_id, user_msg)

    history = store.read_messages(conv_id)
    system_prompt = (meta.system or "").rstrip()
    if req.extra_system:
        system_prompt = f"{system_prompt}\n{req.extra_system}".strip()

    inner = ChatRequest(
        provider=req.provider or meta.provider,
        messages=[ChatMessage(role=m["role"], content=m["content"]) for m in history],
        max_turns=req.max_turns,
        system=system_prompt,
    )

    stop_event = threading.Event()
    return StreamingResponse(
        _chat_stream(inner, conv_id=conv_id, stop_event=stop_event),
        media_type="text/event-stream",
    )


class RewindRequest(BaseModel):
    """Truncate a conversation to its first ``keep_count`` JSONL rows, optionally
    appending an edited user message and re-running the LLM.

    Semantics
    ---------
    - ``keep_count`` is in *messages.jsonl row units*, not UI turn units. Caller
      must compute it from the conversation detail (server-authoritative).
    - ``edited_user_content``: when non-null, a new user message is appended
      after truncation. Plain string OR Anthropic-style content blocks.
    - ``regenerate``: when True (default), the response is an SSE stream from
      ``_chat_stream`` using the truncated+optionally-appended history. When
      False, returns a JSON snapshot of the new state (no LLM round-trip).

    Caller is expected to abort any in-flight stream on this conv before
    calling — the server does not auto-cancel because /abort is keyed by
    request_id, not conv_id, mirroring the existing /compact contract.
    """

    keep_count: int = Field(ge=0, description="Rows of messages.jsonl to retain")
    edited_user_content: Optional[Any] = Field(
        default=None,
        description="If set, append as a new user message after truncation",
    )
    file_ids: List[str] = Field(default_factory=list)
    regenerate: bool = Field(
        default=True,
        description="True → SSE chat stream on truncated history; False → JSON state only",
    )
    provider: Optional[str] = None
    max_turns: int = Field(default=12, ge=1, le=32)
    extra_system: str = Field(default="")


@app.post("/api/bot100/conv/{conv_id}/rewind")
def conv_rewind(conv_id: str, req: RewindRequest):
    """Roll the conversation back to row N, optionally edit + regenerate.

    On regenerate=True, returns a StreamingResponse (SSE) identical in shape
    to /conv/{cid}/chat — the frontend can reuse its existing SSE consumer.
    """
    store = _get_conv_store()
    meta = store.get_meta(conv_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")

    try:
        ckpt_id = store.truncate_messages(conv_id, req.keep_count)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if req.edited_user_content is not None:
        new_user_msg = _build_user_message_with_files(
            conv_id, req.edited_user_content, req.file_ids
        )
        store.append_message(conv_id, new_user_msg)

    if not req.regenerate:
        # JSON state snapshot — let the client re-hydrate via GET /conv/{cid}.
        new_meta = store.get_meta(conv_id)
        return {
            "ok": True,
            "ckpt_id": ckpt_id,
            "conv_id": conv_id,
            "message_count": new_meta.message_count if new_meta else 0,
        }

    history = store.read_messages(conv_id)
    system_prompt = (meta.system or "").rstrip()
    if req.extra_system:
        system_prompt = f"{system_prompt}\n{req.extra_system}".strip()

    inner = ChatRequest(
        provider=req.provider or meta.provider,
        messages=[ChatMessage(role=m["role"], content=m["content"]) for m in history],
        max_turns=req.max_turns,
        system=system_prompt,
    )

    stop_event = threading.Event()
    return StreamingResponse(
        _chat_stream(inner, conv_id=conv_id, stop_event=stop_event),
        media_type="text/event-stream",
        headers={"X-Rewind-Ckpt-Id": ckpt_id},
    )


@app.post("/api/bot100/abort/{request_id}")
def abort_stream(request_id: str) -> Dict[str, Any]:
    """Set the cooperative-cancel flag for an in-flight chat stream."""
    with _ACTIVE_STREAMS_LOCK:
        ev = _ACTIVE_STREAMS.get(request_id)
    if ev is None:
        return {"ok": False, "reason": "not_found", "request_id": request_id}
    ev.set()
    return {"ok": True, "request_id": request_id}


class TokenCountRequest(BaseModel):
    messages: List[ChatMessage] = Field(default_factory=list)
    provider: Optional[str] = None
    system: str = ""
    system_replace: bool = Field(
        default=False,
        description="Mirrors ChatRequest.system_replace; bypass builder if True.",
    )
    builder_compact: bool = Field(
        default=False,
        description="Mirrors ChatRequest.builder_compact; use compact builder if True.",
    )
    conv_id: Optional[str] = Field(
        default=None,
        description="When provided, calibration_ratio is read from the conversation store",
    )


class CompactRequest(BaseModel):
    keep_recent: int = Field(default=4, ge=0, le=50)
    provider: Optional[str] = None
    max_tokens: int = Field(default=1024, ge=128, le=8192)


@app.post("/api/bot100/conv/{conv_id}/compact")
def conv_compact(conv_id: str, req: CompactRequest) -> Dict[str, Any]:
    """Run compact_conversation directly without an LLM tool-use round trip.

    The tool is registered in the runtime; we look it up and call it with
    the requested params. Returns the tool's output dict.
    """
    tool = _RUNTIME.registry.get("compact_conversation")
    if tool is None:
        raise HTTPException(status_code=503, detail="compact_conversation tool not registered")
    payload = {
        "conv_id": conv_id,
        "keep_recent": req.keep_recent,
        "provider": req.provider,
        "max_tokens": req.max_tokens,
    }
    result = tool.execute(payload, {"ticket_id": "compact", "injected_context": ""})
    if result.status == "failed":
        raise HTTPException(status_code=500, detail=result.error or "compact failed")
    return {
        "ok": True,
        "status": result.status,
        "output": result.output,
    }


class SystemPromptPreviewRequest(BaseModel):
    """Inputs for /api/bot100/system-prompt/preview.

    All fields default to a sensible "what would a fresh chat see" snapshot.
    """

    max_turns: int = Field(default=12, ge=1, le=32)
    conv_id: Optional[str] = None
    extra_user_system: str = ""
    builder_compact: bool = False
    slash_expert: Optional[str] = Field(
        default=None,
        description="Simulate /EXPERT_ID routing. Use uppercase IDs from /api/bot100/experts.",
    )


@app.post("/api/bot100/system-prompt/preview")
def system_prompt_preview(req: SystemPromptPreviewRequest) -> Dict[str, Any]:
    """Return the layered system prompt the LLM will see for a given context.

    Used by the operator UI to inspect injection (and by tests). Layers are
    returned in build order with token estimates, plus the joined string.
    """
    slash_hint: Optional[Dict[str, Any]] = None
    if req.slash_expert:
        expert = _EXPERTS_BY_ID.get(req.slash_expert.upper())
        if expert is None:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown expert id: {req.slash_expert}",
            )
        slash_hint = {
            "expert_id": expert["expert_id"].upper(),
            "description": expert.get("description", ""),
            "requires_pre_create": bool(expert.get("pre_create", {}).get("enabled", False)),
            "stripped_text": "",
            "source": "slash",
            "confidence": 1.0,
            "matched_keywords": [],
        }

    # Build via the same path the live chat loop uses.
    builder = _builder_for(compact=req.builder_compact)
    ctx = BuilderContext(
        max_turns=req.max_turns,
        conv_id=req.conv_id,
        extra_user_system=req.extra_user_system,
    )
    if slash_hint:
        ctx.slash_expert = slash_hint["expert_id"]
        ctx.slash_pre_create = slash_hint["requires_pre_create"]
        ctx.slash_stripped_text = slash_hint["stripped_text"]
        ctx.slash_description = slash_hint["description"]
        ctx.expert_route_source = slash_hint["source"]
        ctx.expert_route_confidence = slash_hint["confidence"]
        ctx.expert_route_keywords = list(slash_hint.get("matched_keywords") or [])

    layers = builder.build_layered(ctx)
    return {
        "builder_version": SystemPromptBuilder.VERSION,
        "compact": req.builder_compact,
        "disabled": SystemPromptBuilder.is_disabled(),
        "total_tokens": sum(layer.token_estimate for layer in layers),
        "layers": [
            {
                "name": layer.name,
                "content": layer.content,
                "token_estimate": layer.token_estimate,
            }
            for layer in layers
        ],
        "joined": builder.build(ctx),
    }


@app.post("/api/bot100/tokens/count")
def tokens_count(req: TokenCountRequest) -> Dict[str, Any]:
    """Estimate tokens for a draft message-list. Reads calibration_ratio
    from the conversation when conv_id is supplied so the estimate
    matches the provider's accounting after a few turns of feedback."""
    calibration = 1.0
    if req.conv_id:
        try:
            meta = _get_conv_store().get_meta(req.conv_id)
            if meta is not None:
                calibration = float(meta.calibration_ratio or 1.0)
        except Exception:  # noqa: BLE001
            logger.exception("calibration lookup failed for conv=%s", req.conv_id)
    msg_dicts = [{"role": m.role, "content": m.content} for m in req.messages]
    routed_msg_dicts, slash_hint = _maybe_apply_expert_route(msg_dicts)
    eff_system = _effective_system_for_token_count(
        req.conv_id,
        req.system,
        max_turns_hint=12,
        system_replace=req.system_replace,
        builder_compact=req.builder_compact,
        slash_hint=slash_hint,
    )
    est = _TOKEN_COUNTER.count(
        routed_msg_dicts,
        provider=req.provider,
        system=eff_system,
        calibration_ratio=calibration,
    )
    return est.to_dict()


@app.get("/api/bot100/active_streams")
def active_streams() -> List[str]:
    """Diagnostic: list request_ids of streams currently in flight."""
    with _ACTIVE_STREAMS_LOCK:
        return list(_ACTIVE_STREAMS.keys())


def main() -> None:
    import uvicorn

    host = os.environ.get("BOT100_CHAT_SERVER_HOST", "127.0.0.1")
    port = int(os.environ.get("BOT100_CHAT_SERVER_PORT", "8100"))
    logger.info("BOT100 Chat Server starting on %s:%s", host, port)
    logger.info("  BOT100_HOME      = %s", _BOT100_HOME)
    logger.info("  active provider  = %s", _ENV.get_active_llm_provider())
    logger.info("  tool count       = %d", len(_RUNTIME.registry))
    logger.info(
        "  llm registry     = %s providers",
        len(_PROVIDER_REGISTRY._providers) if _PROVIDER_REGISTRY else 0,
    )
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
