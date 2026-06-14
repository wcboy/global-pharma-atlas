"""/api/agent — agent session lifecycle + multi-turn chat.

Core endpoints:
  POST /api/agent/sessions          create a session for a scene
  GET  /api/agent/sessions/{id}     read session + full message history
  POST /api/agent/sessions/{id}/turn  SSE — stream one agent turn
  POST /api/agent/sessions/{id}/codex-extract  SSE — attachment-focused relation extraction
  POST /api/agent/sessions/{id}/codex-fact-extract  SSE — attachment-focused fact extraction

Phase A scope: read-only tools; no graph mutations occur here. Routes
are thin wrappers over AgentRunner (which owns the model→tool loop).

Cancellation pattern mirrors /generate/stream from Plan C: the
asyncio.Task carrying the runner is cancelled in the SSE generator's
finally block when the client disconnects, so the GLM upstream
connection is closed promptly instead of running for the full timeout.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse

import bot050.agents.api_json_job as api_json_job
import bot050.agents.codex_local as codex_local
from bot050.agents.citation_anchors import (
    CitationAnchorError,
    SourceAnchor,
    build_source_anchors,
    validate_codex_fact_result_citations,
    validate_codex_result_citations,
)
from bot050.agents.codex_contract import CodexExtractionResult, write_codex_output_schema
from bot050.agents.codex_fact_contract import (
    CodexFactExtractionResult,
    write_codex_fact_output_schema,
)
from bot050.agents.codex_fact_replay import _fact_payload, replay_codex_facts
from bot050.agents.codex_replay import replay_codex_operations
from bot050.agents.glm_client import GLMAgentClient
from bot050.agents.image_attachments import image_blocks_for_attachments
from bot050.agents.mimo_client import MimoAgentClient
from bot050.agents.openai_responses_client import OpenAIResponsesAgentClient
from bot050.agents.policy_extraction_guidance import (
    POLICY_RESEARCH_EXTRACTION_GRANULARITY,
    source_anchor_payload,
)
from bot050.agents.runner import AgentRunner
from bot050.agents.system_prompt import build_system_prompt
from bot050.agents.tools.attachments import _read_attachment, _ReadAttachmentInput
from bot050.agents.tools.read import _get_graph_snapshot, _GetGraphSnapshotInput
from bot050.agents.tools.registry import ToolContext
from bot050.agents.tools.write import (
    _entity_payload,
    _group_payload,
    _issue_payload,
    _relation_payload,
    _solution_payload,
)
from bot050.api.dependencies import get_conn
from bot050.api.errors import BadRequestError, NotFoundError
from bot050.api.llm_context import merge_llm_settings
from bot050.api.request_scope import set_attachment_disk_user_id
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.agent import (
    AgentCodexExtractRequest,
    AgentCommitResponse,
    AgentCommitTableSummary,
    AgentDiscardResponse,
    AgentDraftCounts,
    AgentDraftItems,
    AgentMessageRead,
    AgentModelOption,
    AgentModelsResponse,
    AgentSessionCreate,
    AgentSessionDetail,
    AgentSessionRead,
    AgentTurnRequest,
)
from bot050.config import Settings, get_settings
from bot050.persistence.ids import new_id
from bot050.persistence.models import AgentMessage, AgentSession, Commit
from bot050.persistence.repositories.agent_messages import AgentMessagesRepo
from bot050.persistence.repositories.agent_sessions import AgentSessionsRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.commits import CommitsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import AgentRole

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import duckdb

    from bot050.agents.client import AgentClient

router = APIRouter(prefix="/api/agent", tags=["agent"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


# Static catalog of Claude models returned by the configured Anthropic gateway.
_OPENAI_DEFAULT_MODEL = "gpt-5.5"
_OPENAI_MODELS: list[tuple[str, str, str | None]] = [
    ("gpt-5.5", "GPT-5.5", "OpenAI Responses API,1M 上下文,工具调用已验证"),
    ("gpt-5.4", "GPT-5.4", "OpenAI Responses API"),
    ("gpt-5.4-mini", "GPT-5.4 Mini", "OpenAI Responses API"),
    ("gpt-5.3-codex", "GPT-5.3 Codex", "OpenAI Responses API"),
    ("gpt-5.3-codex-spark", "GPT-5.3 Codex Spark", "OpenAI Responses API"),
    ("gpt-5.2", "GPT-5.2", "OpenAI Responses API"),
]

_CLAUDE_DEFAULT_MODEL = "claude-opus-4-7"
_CLAUDE_MODELS: list[tuple[str, str, str | None]] = [
    ("claude-opus-4-7", "Claude Opus 4.7", "Token-Recyclebin Anthropic 网关,工具调用已验证"),
    ("claude-opus-4-6", "Claude Opus 4.6", "Token-Recyclebin Anthropic 网关"),
    ("claude-opus-4-5-20251101", "Claude Opus 4.5", "Token-Recyclebin Anthropic 网关"),
    ("claude-sonnet-4-6", "Claude Sonnet 4.6", "Token-Recyclebin Anthropic 网关"),
    ("claude-sonnet-4-5-20250929", "Claude Sonnet 4.5", "Token-Recyclebin Anthropic 网关"),
    ("claude-haiku-4-5-20251001", "Claude Haiku 4.5", "Token-Recyclebin Anthropic 网关"),
]

# Kept for backwards-compatible request handling only. The chat panel no
# longer advertises GLM because the configured gateway is stale locally.
_GLM_MODELS: list[tuple[str, str, str | None]] = [
    ("GLM-5.1", "智谱 GLM-5.1", "默认推理模型,1M 上下文,工具调用稳定"),
]
# Static catalog of Xiaomi MiMo models exposed via the Token Plan
# Anthropic-compatible gateway. TTS variants are deliberately omitted —
# they don't speak the messages protocol.
_MIMO_MODELS: list[tuple[str, str, str | None]] = [
    ("mimo-v2.5-pro", "小米 MiMo v2.5 Pro", "旗舰推理模型,1M 上下文"),
    ("mimo-v2.5", "小米 MiMo v2.5", "标准对话/推理"),
    ("mimo-v2-pro", "小米 MiMo v2 Pro", "上代旗舰,稳定回退"),
    ("mimo-v2-omni", "小米 MiMo v2 Omni", "多模态(支持视觉/音频输入)"),
]


def _build_glm_client(*, model: str, settings: Settings) -> AgentClient:
    if not settings.llm_base_url or not settings.llm_api_key:
        raise NotFoundError(
            "AGENT_NOT_CONFIGURED",
            "BOT050_LLM_BASE_URL and BOT050_LLM_API_KEY must be set in .env",
        )
    return GLMAgentClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=model,
        timeout_seconds=settings.llm_timeout_seconds,
        disable_thinking=settings.glm_disable_thinking,
        max_thinking_chars=settings.glm_max_thinking_chars,
    )


def _build_claude_client(*, model: str, settings: Settings) -> AgentClient:
    base_url = settings.anthropic_base_url or settings.llm_base_url
    api_key = settings.anthropic_auth_token or settings.llm_api_key
    if not base_url or not api_key:
        raise NotFoundError(
            "AGENT_NOT_CONFIGURED",
            "ANTHROPIC_BASE_URL / ANTHROPIC_AUTH_TOKEN or "
            "BOT050_LLM_BASE_URL / BOT050_LLM_API_KEY must be set in .env",
        )
    return GLMAgentClient(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_seconds=settings.llm_timeout_seconds,
        disable_thinking=False,
        max_thinking_chars=0,
    )


def _build_openai_responses_client(*, model: str, settings: Settings) -> AgentClient:
    base_url = settings.openai_base_url or settings.llm_base_url
    api_key = settings.openai_api_key or settings.llm_api_key
    if not base_url or not api_key:
        raise NotFoundError(
            "AGENT_NOT_CONFIGURED",
            "BOT050_OPENAI_BASE_URL / OPENAI_API_KEY or "
            "BOT050_LLM_BASE_URL / BOT050_LLM_API_KEY must be set in .env",
        )
    return OpenAIResponsesAgentClient(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_seconds=settings.llm_timeout_seconds,
        reasoning_effort=settings.openai_reasoning_effort,
        store=not settings.openai_disable_response_storage,
    )


def _build_mimo_client(*, model: str, settings: Settings) -> AgentClient:
    if not settings.mimo_api_key:
        raise NotFoundError(
            "AGENT_NOT_CONFIGURED",
            "BOT050_MIMO_API_KEY must be set in .env to use MiMo models",
        )
    return MimoAgentClient(
        base_url=settings.mimo_base_url,
        api_key=settings.mimo_api_key,
        model=model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_thinking_chars=settings.mimo_max_thinking_chars,
        max_completion_tokens=settings.mimo_max_completion_tokens,
    )


def _resolve_agent_client(
    *, provider: str | None, model: str | None, request: Request | None = None
) -> AgentClient:
    """Pick a provider+model and instantiate the matching AgentClient.

    Resolution order:
      1. If both `provider` and `model` are provided (per-turn override),
         use them.
      2. Otherwise fall back to the deployment default (settings.llm_provider
         + per-provider default model).

    Unknown provider/model raises 400 instead of silently falling back —
    a typo in the chat-panel dropdown should surface, not get masked.
    """
    settings = merge_llm_settings(request) if request is not None else get_settings()
    eff_provider = (provider or settings.agent_provider or settings.llm_provider).lower()
    default_model = model or settings.agent_model or settings.llm_model
    if eff_provider == "openai":
        eff_model = default_model or _OPENAI_DEFAULT_MODEL
        if model is not None and not any(m == eff_model for m, _, _ in _OPENAI_MODELS):
            raise NotFoundError("AGENT_BAD_MODEL", f"unknown openai model {eff_model!r}")
        return _build_openai_responses_client(model=eff_model, settings=settings)
    if eff_provider == "glm":
        eff_model = default_model or "GLM-5.1"
        if model is not None and not any(m == eff_model for m, _, _ in _GLM_MODELS):
            raise NotFoundError("AGENT_BAD_MODEL", f"unknown glm model {eff_model!r}")
        return _build_glm_client(model=eff_model, settings=settings)
    if eff_provider in {"claude", "anthropic"}:
        eff_model = default_model or _CLAUDE_DEFAULT_MODEL
        if model is not None and not any(m == eff_model for m, _, _ in _CLAUDE_MODELS):
            raise NotFoundError("AGENT_BAD_MODEL", f"unknown claude model {eff_model!r}")
        return _build_claude_client(model=eff_model, settings=settings)
    if eff_provider == "mimo":
        eff_model = default_model or settings.mimo_default_model
        if model is not None and not any(m == eff_model for m, _, _ in _MIMO_MODELS):
            raise NotFoundError("AGENT_BAD_MODEL", f"unknown mimo model {eff_model!r}")
        return _build_mimo_client(model=eff_model, settings=settings)
    raise NotFoundError(
        "AGENT_BAD_PROVIDER",
        f"unknown provider {eff_provider!r}; supported: openai, claude, mimo",
    )


def _get_agent_client() -> AgentClient:
    """Default-config AgentClient. Used by routes that don't accept a
    per-turn model override (currently none — kept for backwards-compat
    with any stray callers that might appear during test setup)."""
    return _resolve_agent_client(provider=None, model=None, request=None)


AgentClientDep = Annotated["AgentClient", Depends(_get_agent_client)]


_CODEX_EXTRACT_DEFAULT_INSTRUCTIONS = (
    "请先调 get_graph_snapshot 或 query_graph 看本场景已有实体、关系、issue、solution 和分类颗粒度,"
    "然后按 **同等颗粒度** 抽取实体、关系、角色分组,以及访谈中涉及的问题与回复(以 issue+solution 形式落库),"
    "全部补充进当前场景。"
    "只抽取附件原文支持、且直接属于当前场景主题的内容。"
    "政策工具、政策产品、机制、目录、清单、支付标准、集采、飞行检查、配送考核等无能动性对象用 "
    "add_artifact(node_kind='instrument')；数字系统、结算平台、追溯平台等用 node_kind='platform'。"
    "主体/组织/人群用 add_entity,并复用当前场景已有的大颗粒度角色。"
    "具体公司名(如礼来/辉瑞/恒瑞)应该归类到大颗粒度角色类型(如'大型跨国药企'/'国产创新药企业'),"
    "公司名作为该实体的 aliases,不要为每家公司单独建实体——除非用户明确要求保留公司粒度。"
    "关系用 add_relation,问题用 add_issue,解决办法必须用 first-class add_solution,不能只写进自然语言或 "
    "issue.resolution_notes。"
    "每个文档驱动 issue 必须包含 anchored_entity_ids 或 anchored_relation_ids、source_doc_ids、citations,并设置 "
    "attributes.policy_tools 为相关政策工具 label/id 列表；无法归属时设置 ['无']。"
    "每个文档驱动 solution 必须包含 source_doc_ids 和 citations,且直接回应对应 issue 的因果机制。"
    "同一因果链和近义方案不要重复新建；优先 update_issue 补证据/补 policy_tools,再 add_solution。"
)

_CODEX_FACT_EXTRACT_DEFAULT_INSTRUCTIONS = (
    "你正在执行 Evidence/Fact 事实抽取,不是关系抽取。"
    "不要创建或更新实体、关系、group、issue、solution；只输出 facts。"
    "事实层用于承接参保率、赔付率、运营成本、专班机制、操作口径、典型赔付案例等可引用细节。"
    "每条事实必须来自附件原文,必须保留原始数值/口径/单位/时间/地区/主体,并写入 source_doc_ids 和 citations。"
    "优先使用 scene snapshot 中已有 entity/relation/issue/solution id 填入 linked_*_ids；"
    "不要编造 id。确实无法关联时,只允许在 attributes.unlinked_reason 写明原因。"
    "专家最终报告或二手汇总报告不是本轮事实来源；遇到此类附件请跳过并放入 warnings。"
)


def _build_codex_extract_turn_text(body: AgentCodexExtractRequest) -> str:
    instructions = (body.instructions or "").strip() or _CODEX_EXTRACT_DEFAULT_INSTRUCTIONS
    attachment_block = "\n".join(f"- {attachment_id}" for attachment_id in body.attachment_ids)
    return (
        f"{instructions}\n\n"
        "本次 Codex 抽取限定处理以下附件 ID:\n"
        f"{attachment_block}\n\n"
        "请先调用 list_attachments 核对这些附件是否属于当前场景；随后按 ID 调用 "
        "read_attachment(mode=\"full\") 逐个读取。不要扩大到未列出的附件。"
    )


def _session_to_read(s: AgentSession) -> AgentSessionRead:
    # Pulled from get_settings() rather than injected so callers
    # (create_session / list_sessions / get_session) don't all need a
    # Settings dependency. Cheap because Settings instantiation is just
    # a Pydantic env-read.
    settings = get_settings()
    return AgentSessionRead(
        id=s.id,
        scene_id=s.scene_id,
        title=s.title,
        settings=s.settings,
        created_at=s.created_at,
        updated_at=s.updated_at,
        last_turn_input_tokens=s.last_turn_input_tokens,
        cumulative_output_tokens=s.cumulative_output_tokens,
        context_window_tokens=settings.agent_context_window_tokens,
        compact_threshold_tokens=settings.agent_compact_threshold_tokens,
    )


def _sse(event: str, data: object) -> bytes:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n".encode()


@router.post(
    "/sessions",
    response_model=AgentSessionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_session(body: AgentSessionCreate, conn: ConnDep) -> AgentSessionRead:
    # Scene must exist + be alive — agent sessions are scene-scoped per
    # the architecture decision (sandbox = scene = independent project).
    scene_repo = ScenesRepo(conn)
    try:
        scene = scene_repo.get(body.scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {body.scene_id!r} is deleted")

    ts = datetime.now(tz=UTC)
    session = AgentSession(
        id=new_id(),
        scene_id=body.scene_id,
        title=body.title,
        settings=body.settings,
        created_at=ts,
        updated_at=ts,
    )
    AgentSessionsRepo(conn).insert(session)
    return _session_to_read(session)


@router.get("/sessions/{session_id}", response_model=AgentSessionDetail)
def read_session(session_id: str, conn: ConnDep) -> AgentSessionDetail:
    sessions = AgentSessionsRepo(conn)
    try:
        session = sessions.get(session_id)
    except RepoNotFound as exc:
        raise NotFoundError("AGENT_SESSION_NOT_FOUND", str(exc)) from exc
    if session.deleted_at is not None:
        raise NotFoundError("AGENT_SESSION_NOT_FOUND", f"session {session_id!r} is deleted")
    msgs = AgentMessagesRepo(conn).list_by_session(session_id)
    return AgentSessionDetail(
        session=_session_to_read(session),
        messages=[
            AgentMessageRead(
                id=m.id,
                session_id=m.session_id,
                role=m.role,
                content=m.content,
                ts=m.ts,
            )
            for m in msgs
        ],
    )


@router.get("/sessions", response_model=list[AgentSessionRead])
def list_sessions(scene_id: str, conn: ConnDep) -> list[AgentSessionRead]:
    assert_scene_alive(conn, scene_id)
    return [_session_to_read(s) for s in AgentSessionsRepo(conn).list_by_scene(scene_id)]


@router.get("/models", response_model=AgentModelsResponse)
def list_agent_models(request: Request) -> AgentModelsResponse:
    """Catalog of (provider, model) pairs the chat panel may switch to.

    Disabled options (missing creds in env) are still returned so the
    user sees WHY the dropdown row is greyed out rather than wondering
    whether the option exists at all. The first option marked
    `is_default` matches the deployment-level default and is what the
    panel selects on first load.
    """
    settings = merge_llm_settings(request)
    openai_disabled_reason: str | None = None
    if not (settings.openai_base_url or settings.llm_base_url) or not (
        settings.openai_api_key or settings.llm_api_key
    ):
        openai_disabled_reason = "未配置 OpenAI Responses 网关地址 / API Key（.env 或登录后在个人设置中填写）"
    claude_disabled_reason: str | None = None
    if not (settings.anthropic_base_url or settings.llm_base_url) or not (
        settings.anthropic_auth_token or settings.llm_api_key
    ):
        claude_disabled_reason = "未配置 Anthropic 网关地址 / Auth Token（.env 或登录后在个人设置中填写）"
    mimo_disabled_reason: str | None = None
    if not settings.mimo_api_key:
        mimo_disabled_reason = "未配置 MiMo API Key（.env 或登录后在个人设置中填写）"

    default_provider = (settings.agent_provider or settings.llm_provider).lower()
    default_agent_model = settings.agent_model or settings.llm_model
    default_openai = default_agent_model or _OPENAI_DEFAULT_MODEL
    default_claude = default_agent_model or _CLAUDE_DEFAULT_MODEL
    default_mimo = default_agent_model or settings.mimo_default_model

    options: list[AgentModelOption] = []
    for model_id, label, desc in _OPENAI_MODELS:
        options.append(
            AgentModelOption(
                provider="openai",
                model=model_id,
                label=label,
                description=desc,
                is_default=(default_provider == "openai" and model_id == default_openai),
                disabled=openai_disabled_reason is not None,
                disabled_reason=openai_disabled_reason,
            )
        )
    for model_id, label, desc in _CLAUDE_MODELS:
        options.append(
            AgentModelOption(
                provider="claude",
                model=model_id,
                label=label,
                description=desc,
                is_default=(default_provider in {"claude", "anthropic"} and model_id == default_claude),
                disabled=claude_disabled_reason is not None,
                disabled_reason=claude_disabled_reason,
            )
        )
    for model_id, label, desc in _MIMO_MODELS:
        options.append(
            AgentModelOption(
                provider="mimo",
                model=model_id,
                label=label,
                description=desc,
                is_default=(default_provider == "mimo" and model_id == default_mimo),
                disabled=mimo_disabled_reason is not None,
                disabled_reason=mimo_disabled_reason,
            )
        )
    return AgentModelsResponse(options=options)


@router.post("/sessions/{session_id}/turn")
async def turn_stream(
    session_id: str,
    body: AgentTurnRequest,
    conn: ConnDep,
    request: Request,
) -> StreamingResponse:
    """SSE: stream one agent turn. The route is a thin shell around
    AgentRunner.run; it just JSON-encodes each event dict to an SSE
    frame.

    Pattern matches /generate/stream from Plan C: the runner runs in
    a foreground async generator, but because the runner's loop
    contains an HTTP call to GLM (which itself can take 30-90s), we
    wrap the whole event-streaming body in try/finally so client
    disconnects propagate cancellation to the upstream gateway.
    """
    sessions_repo = AgentSessionsRepo(conn)
    try:
        session = sessions_repo.get(session_id)
    except RepoNotFound as exc:
        raise NotFoundError("AGENT_SESSION_NOT_FOUND", str(exc)) from exc
    if session.deleted_at is not None:
        raise NotFoundError("AGENT_SESSION_NOT_FOUND", f"session {session_id!r} is deleted")

    # Resolve client AFTER session validation but BEFORE the runner —
    # an override pointing at an unconfigured provider should 400 here,
    # not after the user's message has been persisted.
    if (body.provider is None) != (body.model is None):
        raise NotFoundError(
            "AGENT_BAD_REQUEST",
            "provider and model must be supplied together",
        )
    client = _resolve_agent_client(provider=body.provider, model=body.model, request=request)
    extra_user_content_blocks = image_blocks_for_attachments(
        conn=conn,
        scene_id=session.scene_id,
        attachment_ids=body.attachment_ids,
        user_id=getattr(request.state, "user_id", None),
    )

    system_prompt = build_system_prompt(conn=conn, scene_id=session.scene_id)
    settings = get_settings()
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=session_id,
        scene_id=session.scene_id,
        system_prompt=system_prompt,
        compact_threshold_tokens=settings.agent_compact_threshold_tokens,
        max_model_output_tokens=settings.agent_max_output_tokens,
    )

    async def events() -> AsyncIterator[bytes]:
        # We don't spawn the runner in a separate task here because
        # `runner.run()` is itself an async generator and FastAPI's
        # StreamingResponse handles cancellation via the underlying
        # async-generator close protocol — when the client disconnects,
        # the consumer of `events()` raises GeneratorExit, which
        # propagates into runner.run() and bubbles down into the GLM
        # stream's `async with` cleanup path.
        set_attachment_disk_user_id(getattr(request.state, "user_id", None))
        try:
            async for event_dict in runner.run(
                body.text,
                extra_user_content_blocks=extra_user_content_blocks,
            ):
                yield _sse(event_dict["type"], event_dict)
        except asyncio.CancelledError:
            # Cooperate with FastAPI's cancellation — re-raise so the
            # framework knows we've shut down cleanly.
            raise
        except Exception as exc:  # pragma: no cover - last-resort surface
            yield _sse("error", {"message": f"INTERNAL: {exc}"})
        finally:
            set_attachment_disk_user_id(None)

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/sessions/{session_id}/codex-extract")
async def codex_extract_stream(
    session_id: str,
    body: AgentCodexExtractRequest,
    conn: ConnDep,
    request: Request,
) -> StreamingResponse:
    """SSE wrapper for local `codex exec` extraction.

    This path deliberately does not resolve an OpenAI/Claude/MiMo
    AgentClient. The backend prepares a prompt bundle, launches the local
    Codex CLI under ChatGPT login, validates the structured result, and
    replays draft writes through the normal Policy Graph tools.
    """
    session = _load_alive_session(conn, session_id)
    if not body.attachment_ids:
        raise BadRequestError("AGENT_CODEX_NO_ATTACHMENTS", "attachment_ids must not be empty")

    async def events() -> AsyncIterator[bytes]:
        set_attachment_disk_user_id(getattr(request.state, "user_id", None))
        try:
            async for event_dict in run_codex_extraction_events(
                conn=conn,
                session=session,
                attachment_ids=body.attachment_ids,
                instructions=body.instructions,
                provider=body.provider,
                model=body.model,
            ):
                yield _sse(event_dict["type"], event_dict)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - last-resort surface
            yield _sse("error", {"type": "error", "message": str(exc)})
        finally:
            set_attachment_disk_user_id(None)

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/sessions/{session_id}/codex-fact-extract")
async def codex_fact_extract_stream(
    session_id: str,
    body: AgentCodexExtractRequest,
    conn: ConnDep,
    request: Request,
) -> StreamingResponse:
    """SSE wrapper for local `codex exec` fact extraction.

    Relation extraction builds topology. This path only writes draft
    evidence_facts rows that link concrete source facts back to known graph
    IDs.
    """
    session = _load_alive_session(conn, session_id)
    if not body.attachment_ids:
        raise BadRequestError("AGENT_CODEX_NO_ATTACHMENTS", "attachment_ids must not be empty")

    async def events() -> AsyncIterator[bytes]:
        set_attachment_disk_user_id(getattr(request.state, "user_id", None))
        try:
            async for event_dict in run_codex_fact_extraction_events(
                conn=conn,
                session=session,
                attachment_ids=body.attachment_ids,
                instructions=body.instructions,
                provider=body.provider,
                model=body.model,
            ):
                yield _sse(event_dict["type"], event_dict)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - last-resort surface
            yield _sse("error", {"type": "error", "message": str(exc)})
        finally:
            set_attachment_disk_user_id(None)

    return StreamingResponse(events(), media_type="text/event-stream")


def _load_alive_session(conn: duckdb.DuckDBPyConnection, session_id: str) -> AgentSession:
    sessions_repo = AgentSessionsRepo(conn)
    try:
        session = sessions_repo.get(session_id)
    except RepoNotFound as exc:
        raise NotFoundError("AGENT_SESSION_NOT_FOUND", str(exc)) from exc
    if session.deleted_at is not None:
        raise NotFoundError("AGENT_SESSION_NOT_FOUND", f"session {session_id!r} is deleted")
    return session


def _codex_repo_root() -> Path:
    # backend/bot050 is the working root for BOT050 runtime data and the
    # local extraction code. Relative codex_jobs_dir paths resolve here.
    return Path(__file__).resolve().parents[5]


def _resolve_codex_jobs_root(settings: Settings, repo_root: Path) -> Path:
    path = Path(settings.codex_jobs_dir)
    if path.is_absolute():
        return path
    return repo_root / path


def _api_json_settings(
    *,
    provider: str | None,
    model: str | None,
    settings: Settings,
) -> api_json_job.ApiJsonJobSettings | None:
    if (provider or "").lower() != "mimo":
        return None
    return api_json_job.ApiJsonJobSettings(
        provider="mimo",
        base_url=settings.mimo_base_url,
        api_key=settings.mimo_api_key or "",
        model=model or settings.mimo_default_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_completion_tokens=settings.mimo_max_completion_tokens,
        max_thinking_chars=settings.mimo_max_thinking_chars,
    )


def _validate_api_graph_result(
    raw_result: dict[str, Any],
    source_anchors: list[SourceAnchor],
) -> CodexExtractionResult:
    result = CodexExtractionResult.model_validate(raw_result)
    try:
        return validate_codex_result_citations(result, source_anchors)
    except CitationAnchorError:
        pass

    raw = result.model_dump(mode="json")
    kept_operations: list[dict[str, Any]] = []
    warnings = list(raw.get("warnings") or [])
    for operation in raw.get("operations") or []:
        candidate = dict(raw)
        candidate["operations"] = [operation]
        candidate["warnings"] = []
        try:
            validate_codex_result_citations(
                CodexExtractionResult.model_validate(candidate),
                source_anchors,
            )
        except CitationAnchorError as exc:
            warnings.append(
                "Skipped API operation with invalid citation anchors: "
                f"{operation.get('tool')}: {exc}"
            )
            continue
        kept_operations.append(operation)
    raw["operations"] = kept_operations
    raw["warnings"] = warnings
    return validate_codex_result_citations(CodexExtractionResult.model_validate(raw), source_anchors)


def _validate_api_fact_result(
    raw_result: dict[str, Any],
    source_anchors: list[SourceAnchor],
) -> CodexFactExtractionResult:
    result = CodexFactExtractionResult.model_validate(raw_result)
    try:
        return validate_codex_fact_result_citations(result, source_anchors)
    except CitationAnchorError:
        pass

    raw = result.model_dump(mode="json")
    kept_operations: list[dict[str, Any]] = []
    warnings = list(raw.get("warnings") or [])
    for operation in raw.get("operations") or []:
        candidate = dict(raw)
        candidate["operations"] = [operation]
        candidate["warnings"] = []
        try:
            validate_codex_fact_result_citations(
                CodexFactExtractionResult.model_validate(candidate),
                source_anchors,
            )
        except CitationAnchorError as exc:
            warnings.append(
                "Skipped API operation with invalid citation anchors: "
                f"{operation.get('tool')}: {exc}"
            )
            continue
        kept_operations.append(operation)
    raw["operations"] = kept_operations
    raw["warnings"] = warnings
    return validate_codex_fact_result_citations(
        CodexFactExtractionResult.model_validate(raw),
        source_anchors,
    )


async def _read_codex_attachments(
    *,
    conn: duckdb.DuckDBPyConnection,
    session: AgentSession,
    attachment_ids: list[str],
    max_chars: int,
) -> list[dict[str, Any]]:
    ctx = ToolContext(conn=conn, scene_id=session.scene_id, session_id=session.id)
    attachments: list[dict[str, Any]] = []
    for attachment_id in attachment_ids:
        payload, _events = await _read_attachment(
            ctx,
            _ReadAttachmentInput(attachment_id=attachment_id, mode="full"),
        )
        if "error" in payload:
            raise BadRequestError("AGENT_CODEX_ATTACHMENT_READ_FAILED", str(payload["error"]))
        if payload.get("unsupported"):
            raise BadRequestError(
                "AGENT_CODEX_ATTACHMENT_UNSUPPORTED",
                str(payload.get("hint") or "unsupported attachment"),
            )
        text = str(payload.get("text") or "")
        truncated = False
        if len(text) > max_chars:
            text = text[:max_chars]
            truncated = True
        attachments.append(
            {
                "id": payload["id"],
                "filename": payload["filename"],
                "mime_type": payload.get("mime_type"),
                "size_bytes": payload.get("size_bytes"),
                "kind": payload.get("kind"),
                "char_count": payload.get("char_count", len(text)),
                "truncated": truncated or bool(payload.get("truncated")),
                "text": text,
            }
        )
    return attachments


async def _codex_scene_snapshot(
    *, conn: duckdb.DuckDBPyConnection, session: AgentSession
) -> dict[str, Any]:
    ctx = ToolContext(conn=conn, scene_id=session.scene_id, session_id=session.id)
    snapshot, _events = await _get_graph_snapshot(ctx, _GetGraphSnapshotInput())
    return _budget_codex_scene_snapshot(snapshot)


_CODEX_SCENE_SNAPSHOT_MAX_CHARS = 180_000


def _clip_for_codex(value: object, *, limit: int = 120) -> object:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _budget_codex_scene_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Keep enough graph context for dedupe/anchoring without exceeding Codex context.

    The live graph can grow to hundreds of relations and solutions. Injecting
    the full read-tool snapshot verbatim made later corpus batches exceed the
    model context window. This compact shape keeps stable IDs and labels, which
    are the fields Codex needs to avoid duplicates and link issues/solutions.
    """

    def compact_entity(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item.get("id"),
            "label": item.get("label"),
            "node_kind": item.get("node_kind"),
            "actor_type": item.get("actor_type"),
            "description_short": _clip_for_codex(item.get("description_short")),
            "attributes": item.get("attributes") or {},
        }

    def compact_relation(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item.get("id"),
            "label": item.get("label"),
            "interaction_type": item.get("interaction_type"),
            "src_id": item.get("src_id"),
            "src_label": item.get("src_label"),
            "dst_id": item.get("dst_id"),
            "dst_label": item.get("dst_label"),
        }

    def compact_group(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item.get("id"),
            "label": item.get("label"),
            "semantic_type": item.get("semantic_type"),
            "member_node_ids": item.get("member_node_ids") or [],
        }

    def compact_issue(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item.get("id"),
            "label": item.get("label"),
            "severity": item.get("severity"),
            "status": item.get("status"),
            "anchored_entity_ids": item.get("anchored_entity_ids") or [],
            "anchored_relation_ids": item.get("anchored_relation_ids") or [],
            "resolution_notes": _clip_for_codex(item.get("resolution_notes")),
            "source_doc_ids": item.get("source_doc_ids") or [],
            "attributes": item.get("attributes") or {},
        }

    def compact_solution(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item.get("id"),
            "issue_id": item.get("issue_id"),
            "label": item.get("label"),
            "status": item.get("status"),
            "source_doc_ids": item.get("source_doc_ids") or [],
        }

    compact = {
        "scene_id": snapshot.get("scene_id"),
        "counts": snapshot.get("counts") or {},
        "budgeted_for_codex": True,
        "entities": [compact_entity(item) for item in snapshot.get("entities", [])],
        "relations": [compact_relation(item) for item in snapshot.get("relations", [])],
        "groups": [compact_group(item) for item in snapshot.get("groups", [])],
        "issues": [compact_issue(item) for item in snapshot.get("issues", [])],
        "solutions": [compact_solution(item) for item in snapshot.get("solutions", [])],
    }
    encoded = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
    if len(encoded) <= _CODEX_SCENE_SNAPSHOT_MAX_CHARS:
        return compact

    # Keep all entities/issues. Trim high-volume cross-links first; they are
    # helpful for relation dedupe but less critical than issue/solution IDs.
    compact["relations"] = compact["relations"][:300]
    compact["snapshot_truncation"] = {
        "relations_kept": len(compact["relations"]),
        "relations_total": len(snapshot.get("relations", [])),
    }
    encoded = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
    if len(encoded) <= _CODEX_SCENE_SNAPSHOT_MAX_CHARS:
        return compact

    compact["solutions"] = compact["solutions"][:300]
    compact["snapshot_truncation"].update(
        {
            "solutions_kept": len(compact["solutions"]),
            "solutions_total": len(snapshot.get("solutions", [])),
        }
    )
    encoded = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
    if len(encoded) <= _CODEX_SCENE_SNAPSHOT_MAX_CHARS:
        return compact

    # Final safety valve for very dense scenes: preserve all primary entity and
    # issue IDs, but shorten optional descriptive fields further.
    for item in compact["entities"]:
        item["description_short"] = _clip_for_codex(item.get("description_short"), limit=60)
        item["attributes"] = {}
    for item in compact["issues"]:
        item["resolution_notes"] = _clip_for_codex(item.get("resolution_notes"), limit=60)
    compact["relations"] = compact["relations"][:150]
    compact["solutions"] = compact["solutions"][:150]
    compact["snapshot_truncation"].update(
        {
            "relations_kept": len(compact["relations"]),
            "solutions_kept": len(compact["solutions"]),
            "description_fields_compacted": True,
        }
    )
    return compact


def _build_codex_extraction_prompt(
    *,
    system_prompt: str,
    session: AgentSession,
    attachments: list[dict[str, Any]],
    source_anchors: list[SourceAnchor],
    scene_snapshot: dict[str, Any],
    instructions: str | None,
    output_schema: Path,
) -> str:
    attachment_blocks = []
    for item in attachments:
        attachment_blocks.append(
            "\n".join(
                [
                    f"## Attachment {item['id']}: {item['filename']}",
                    f"- mime_type: {item.get('mime_type')}",
                    f"- kind: {item.get('kind')}",
                    f"- truncated: {item.get('truncated')}",
                    "",
                    "```text",
                    str(item.get("text") or ""),
                    "```",
                ]
            )
        )
    extra_instructions = (
        instructions.strip()
        if instructions and instructions.strip()
        else _CODEX_EXTRACT_DEFAULT_INSTRUCTIONS
    )
    anchor_payload = source_anchor_payload(source_anchors)
    return "\n\n".join(
        [
            "# BOT050 Policy Graph Local Codex Extraction",
            "You are the local Codex CLI running under the user's ChatGPT login. "
            "Extract Policy Graph draft operations from the provided attachments only.",
            "Do not use shell commands, file reads, HTTP calls, or any Codex tools. "
            "The scene snapshot, instructions, and attachment text below are the complete input. "
            "Your next and only assistant message must be the final JSON object.",
            "This is the exec-equivalent of the frontend Codex extraction button: "
            "the frontend posts attachment_ids plus optional user instructions; when "
            "instructions are empty, the backend injects the same default attachment "
            "extraction prompt used by the chat attachment path.",
            f"- session_id: {session.id}",
            f"- scene_id: {session.scene_id}",
            "- output_contract: backend-validated JSON object described below",
            "",
            "# Required Final JSON Shape",
            "Return exactly one JSON object and no Markdown fences:",
            "```json",
            json.dumps(
                {
                    "summary": "brief Chinese summary of what was extracted or why nothing was extracted",
                    "read_receipts": {
                        "entity_ids": [],
                        "relation_ids": [],
                        "group_ids": [],
                        "issue_ids": [],
                        "solution_ids": [],
                    },
                    "operations": [
                        {
                            "tool": "add_entity | update_entity | add_artifact | update_artifact | add_relation | update_relation | add_group | update_group | add_issue | update_issue | add_solution | update_solution",
                            "client_ref": "optional local ref such as ent_1, rel_1, issue_1, or null",
                            "input": {
                                "use": "the exact input fields for the named BOT050 write tool from the injected system prompt"
                            },
                        }
                    ],
                    "warnings": [],
                },
                ensure_ascii=False,
                indent=2,
            ),
            "```",
            "When no substantive operation is supported, return operations: [] with a concise summary.",
            "",
            "# Injected BOT050 System Prompt",
            system_prompt,
            "",
            POLICY_RESEARCH_EXTRACTION_GRANULARITY,
            "",
            "# Existing Scene Snapshot",
            "Use these existing IDs for deduplication, anchors, and issue-solution links. "
            "Do not reference IDs that are not in this snapshot or created earlier in your operations.",
            "```json",
            json.dumps(scene_snapshot, ensure_ascii=False, separators=(",", ":")),
            "```",
            "",
            "# Source Anchor Index",
            "Every citation for add_relation/add_issue/add_solution must point to one of these source anchors. "
            "Set citation.anchor_id to the chosen anchor_id and copy citation.snippet literally from that anchor text. "
            "Use citation.evidence_role='relation_evidence' for relation citations, 'issue_problem_evidence' for issue citations, "
            "and 'solution_evidence' for solution citations when possible. "
            "The backend rejects draft operations whose citation snippets cannot be matched back to this index.",
            "```json",
            json.dumps(anchor_payload, ensure_ascii=False, separators=(",", ":")),
            "```",
            "",
            "# Local Operation Protocol",
            "- Return only a final JSON object matching the output schema.",
            "- The normal BOT050 get_graph_snapshot/read_attachment calls have already been executed and injected here. "
            "Do not try to call HTTP APIs or external tools; emit operations for backend replay.",
            "- This exec job should process one source file. If multiple attachments are present, treat them as chunks of the same source file.",
            "- Allowed operation tools: add_entity, update_entity, add_artifact, update_artifact, add_relation, update_relation, "
            "add_group, update_group, add_issue, update_issue, add_solution, update_solution.",
            "- Every operation must have exactly these top-level keys: tool, input, and optional client_ref. "
            "Put all tool parameters inside input; do not place source_doc_ids, status, src_id, dst_id, citations, or labels at the operation top level.",
            "- Do not emit incomplete operations. If you cannot identify the target id for update_entity/update_artifact/update_group/"
            "update_issue/update_solution, skip that update. If you cannot identify member_node_ids for add_group/update_group, skip the group operation.",
            "- For add_relation, use input.src and input.dst, not src_id/dst_id. "
            "For edge descriptions, use description_short.",
            "- When a later operation must reference a row created earlier in the same result, set the earlier operation's client_ref "
            "to a stable token such as ent_1, rel_1, issue_1, then use that exact token in later inputs.",
            "- Example: add_artifact client_ref='tool_1'; add_relation src='payer_1' dst='tool_1'; "
            "add_solution issue_id='issue_1'. The backend will resolve these refs during replay.",
            "- For policy tools, mechanisms, catalogues, lists, payment standards, platforms, and systems, use add_artifact with node_kind "
            "instrument or platform; do not model them as actors.",
            "- For every document-driven issue, include anchored_entity_ids or anchored_relation_ids, source_doc_ids, citations, and "
            "attributes.policy_tools. Use ['无'] only when the issue truly cannot be assigned to a policy tool.",
            "- For every document-driven solution, include source_doc_ids and citations. The solution must directly answer the linked issue.",
            "- Do not invent citations. Use literal snippets from the Source Anchor Index / attachment text, each 500 Chinese characters or less.",
            "- For every citation, include citation.anchor_id when possible. If you omit it, the backend will still search the same doc_id, but unmatched snippets are rejected.",
            "- If an attachment is just a roster, itinerary, template, or has no substantive policy content, skip it or only extract clear actors.",
            "- Avoid duplicate entities, duplicate issues, and duplicate solutions by comparing against the scene snapshot.",
            "",
            f"# User Instructions\n{extra_instructions}",
            "",
            "# Attachments",
            "\n\n".join(attachment_blocks),
        ]
    )


def _build_codex_fact_extraction_prompt(
    *,
    system_prompt: str,
    session: AgentSession,
    attachments: list[dict[str, Any]],
    source_anchors: list[SourceAnchor],
    scene_snapshot: dict[str, Any],
    instructions: str | None,
    output_schema: Path,
) -> str:
    attachment_blocks = []
    for item in attachments:
        attachment_blocks.append(
            "\n".join(
                [
                    f"## Attachment {item['id']}: {item['filename']}",
                    f"- mime_type: {item.get('mime_type')}",
                    f"- kind: {item.get('kind')}",
                    f"- truncated: {item.get('truncated')}",
                    "",
                    "```text",
                    str(item.get("text") or ""),
                    "```",
                ]
            )
        )
    extra_instructions = (
        instructions.strip()
        if instructions and instructions.strip()
        else _CODEX_FACT_EXTRACT_DEFAULT_INSTRUCTIONS
    )
    anchor_payload = source_anchor_payload(source_anchors)
    return "\n\n".join(
        [
            "# BOT050 Policy Graph Local Codex Fact Extraction",
            "You are the local Codex CLI running under the user's ChatGPT login. "
            "Extract Evidence/Fact rows from the provided attachments only.",
            "Do not use shell commands, file reads, HTTP calls, or any Codex tools. "
            "The scene snapshot, instructions, and attachment text below are the complete input. "
            "Your next and only assistant message must be the final JSON object.",
            "This is the exec-equivalent of the frontend extraction button, but for "
            "the Evidence/Fact layer rather than topology-changing graph operations.",
            f"- session_id: {session.id}",
            f"- scene_id: {session.scene_id}",
            f"- output_schema_path: {output_schema}",
            "- output_contract: backend-validated JSON object described below",
            "",
            "# Required Final JSON Shape",
            "Return exactly one JSON object and no Markdown fences:",
            "```json",
            json.dumps(
                {
                    "summary": "brief Chinese summary of extracted facts or why none were extracted",
                    "read_receipts": {
                        "entity_ids": [],
                        "relation_ids": [],
                        "group_ids": [],
                        "issue_ids": [],
                        "solution_ids": [],
                    },
                    "operations": [
                        {
                            "tool": "add_fact",
                            "client_ref": "fact_1",
                            "input": {
                                "fact_type": "metric_observation | mechanism_evidence | case_example | source_note",
                                "subject_label": "existing graph label or source subject",
                                "predicate": "e.g. 参保率 / 赔付率 / 运营成本上限",
                                "object_text": "literal fact statement with original denominator/scope",
                                "metric_key": "optional normalized key such as enrollment_rate",
                                "value": 95.4,
                                "value_text": "95.4%",
                                "unit": "%",
                                "time_period": "2021-2024 / 三年累计 / 2023年",
                                "geography": "丽水 / 厦门",
                                "source_doc_ids": ["attachment_id"],
                                "linked_entity_ids": [],
                                "linked_relation_ids": [],
                                "linked_issue_ids": [],
                                "linked_solution_ids": [],
                                "material_type": "policy | interview | meeting | literature | other",
                                "description": "short analyst note",
                                "confidence": "direct | inferred | conflicting",
                                "attributes": {"raw_label": "optional"},
                                "tags": [],
                                "extra": {},
                                "citations": [
                                    {
                                        "doc_id": "attachment_id",
                                        "anchor_id": "attachment_id#p001-l001-l003",
                                        "snippet": "literal source snippet, <=500 Chinese chars",
                                        "offset_start": None,
                                        "offset_end": None,
                                        "evidence_role": "fact_evidence",
                                        "note": None,
                                    }
                                ],
                            },
                        }
                    ],
                    "facts": [],
                    "warnings": [],
                },
                ensure_ascii=False,
                indent=2,
            ),
            "```",
            "When no substantive fact is supported, return operations: [] and facts: [] with a concise summary.",
            "",
            "# Existing BOT050 System Prompt For Ontology Reference",
            system_prompt,
            "",
            POLICY_RESEARCH_EXTRACTION_GRANULARITY,
            "",
            "# Existing Scene Snapshot",
            "Use these existing IDs for linking and dedupe. Do not reference IDs "
            "that are not in this snapshot.",
            "```json",
            json.dumps(scene_snapshot, ensure_ascii=False, separators=(",", ":")),
            "```",
            "",
            "# Source Anchor Index",
            "Every citation for add_fact must point to one of these source anchors. "
            "Set citation.anchor_id to the chosen anchor_id, set citation.evidence_role to fact_evidence, "
            "and copy citation.snippet literally from that anchor text. The backend rejects fact drafts whose "
            "citation snippets cannot be matched back to this index.",
            "```json",
            json.dumps(anchor_payload, ensure_ascii=False, separators=(",", ":")),
            "```",
            "",
            "# Fact Extraction Protocol",
            "- Return only a final JSON object matching the output schema.",
            "- This exec job should process one source file. If multiple attachments are present, treat them as chunks of the same source file.",
            "- Allowed operation tool: add_fact only. Do not emit add_entity/add_relation/add_issue/add_solution operations in this mode.",
            "- Fact types: metric_observation for numbers and rates; mechanism_evidence for governance/process rules; "
            "case_example for concrete claim/payment cases; source_note for important qualitative facts that do not fit the first three.",
            "- Every fact must include source_doc_ids and citations[].snippet copied from the Source Anchor Index / attachment. Do not invent citations.",
            "- For every fact citation, include citation.anchor_id and citation.evidence_role='fact_evidence' when possible. "
            "If you omit anchor_id, the backend will search the same doc_id, but unmatched snippets are rejected.",
            "- Avoid duplicate facts. Treat a fact as duplicate when the scene, fact_type, subject_label, predicate, and "
            "literal object_text are substantively the same as a fact you already emitted for this source file.",
            "- Link facts to known graph rows using linked_entity_ids / linked_relation_ids / linked_issue_ids / linked_solution_ids whenever possible.",
            "- If a fact cannot be linked to a known graph row, set attributes.unlinked_reason and keep the fact only when it is substantively useful.",
            "- Preserve denominator, time window, geographic scope, and original wording for metrics. Use value for clean numeric values only; keep value_text for original strings.",
            "- If this attachment is a final expert report, generated report, roster, itinerary, or operational template, skip it and explain in warnings.",
            "",
            f"# User Instructions\n{extra_instructions}",
            "",
            "# Attachments",
            "\n\n".join(attachment_blocks),
        ]
    )


async def run_codex_extraction_events(
    *,
    conn: duckdb.DuckDBPyConnection,
    session: AgentSession,
    attachment_ids: list[str],
    instructions: str | None,
    provider: str | None = None,
    model: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    settings = get_settings()
    api_settings = _api_json_settings(provider=provider, model=model, settings=settings)
    codex_settings = codex_local.CodexLocalSettings(
        command=settings.codex_command,
        model=model or settings.codex_model,
        timeout_seconds=settings.codex_timeout_seconds,
    )

    if api_settings is None:
        yield {"type": "phase", "phase": "checking_codex_login", "progress": 5}
        await codex_local.check_codex_login(settings.codex_command)

    yield {"type": "phase", "phase": "preparing_context", "progress": 20}
    attachments = await _read_codex_attachments(
        conn=conn,
        session=session,
        attachment_ids=attachment_ids,
        max_chars=settings.codex_max_attachment_chars,
    )
    source_anchors = build_source_anchors(attachments)
    scene_snapshot = await _codex_scene_snapshot(conn=conn, session=session)
    system_prompt = build_system_prompt(conn=conn, scene_id=session.scene_id)

    repo_root = _codex_repo_root()
    job_dir = _resolve_codex_jobs_root(settings, repo_root) / session.id / new_id()
    output_schema = write_codex_output_schema(job_dir)
    prompt = _build_codex_extraction_prompt(
        system_prompt=system_prompt,
        session=session,
        attachments=attachments,
        source_anchors=source_anchors,
        scene_snapshot=scene_snapshot,
        instructions=instructions,
        output_schema=output_schema,
    )
    prompt_path = codex_local.write_prompt_bundle(
        job_dir,
        prompt=prompt,
        attachments=attachments,
    )

    if api_settings is None:
        yield {"type": "phase", "phase": "running_codex", "progress": 45}
        raw_result = await codex_local.run_codex_job(
            settings=codex_settings,
            repo_root=repo_root,
            prompt_path=prompt_path,
            output_schema=output_schema,
        )
    else:
        yield {"type": "phase", "phase": "running_api_model", "progress": 45}
        raw_result = await api_json_job.run_api_json_job(
            settings=api_settings,
            prompt_path=prompt_path,
        )

    yield {"type": "phase", "phase": "validating_output", "progress": 80}
    if api_settings is None:
        result = validate_codex_result_citations(
            CodexExtractionResult.model_validate(raw_result),
            source_anchors,
        )
    else:
        result = _validate_api_graph_result(raw_result, source_anchors)
    ctx = ToolContext(conn=conn, scene_id=session.scene_id, session_id=session.id)
    draft_events = await replay_codex_operations(ctx, result)
    for event in draft_events:
        yield event

    summary_content = [{"type": "text", "text": result.summary}]
    summary_msg = AgentMessage(
        id=new_id(),
        session_id=session.id,
        role=AgentRole.ASSISTANT,
        content=summary_content,
        ts=datetime.now(tz=UTC),
    )
    AgentMessagesRepo(conn).insert(summary_msg)
    yield {
        "type": "assistant_message_persisted",
        "id": summary_msg.id,
        "content": summary_content,
    }
    yield {
        "type": "done",
        "summary": result.summary,
        "draft_events": len(draft_events),
        "warnings": result.warnings,
        "progress": 100,
    }


async def run_codex_fact_extraction_events(
    *,
    conn: duckdb.DuckDBPyConnection,
    session: AgentSession,
    attachment_ids: list[str],
    instructions: str | None,
    provider: str | None = None,
    model: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    settings = get_settings()
    api_settings = _api_json_settings(provider=provider, model=model, settings=settings)
    codex_settings = codex_local.CodexLocalSettings(
        command=settings.codex_command,
        model=model or settings.codex_model,
        timeout_seconds=settings.codex_timeout_seconds,
    )

    if api_settings is None:
        yield {"type": "phase", "phase": "checking_codex_login", "progress": 5}
        await codex_local.check_codex_login(settings.codex_command)

    yield {"type": "phase", "phase": "preparing_context", "progress": 20}
    attachments = await _read_codex_attachments(
        conn=conn,
        session=session,
        attachment_ids=attachment_ids,
        max_chars=settings.codex_max_attachment_chars,
    )
    source_anchors = build_source_anchors(attachments)
    scene_snapshot = await _codex_scene_snapshot(conn=conn, session=session)
    system_prompt = build_system_prompt(conn=conn, scene_id=session.scene_id)

    repo_root = _codex_repo_root()
    job_dir = _resolve_codex_jobs_root(settings, repo_root) / session.id / new_id()
    output_schema = write_codex_fact_output_schema(job_dir)
    prompt = _build_codex_fact_extraction_prompt(
        system_prompt=system_prompt,
        session=session,
        attachments=attachments,
        source_anchors=source_anchors,
        scene_snapshot=scene_snapshot,
        instructions=instructions,
        output_schema=output_schema,
    )
    prompt_path = codex_local.write_prompt_bundle(
        job_dir,
        prompt=prompt,
        attachments=attachments,
    )

    if api_settings is None:
        yield {"type": "phase", "phase": "running_codex", "progress": 45}
        raw_result = await codex_local.run_codex_job(
            settings=codex_settings,
            repo_root=repo_root,
            prompt_path=prompt_path,
            output_schema=output_schema,
        )
    else:
        yield {"type": "phase", "phase": "running_api_model", "progress": 45}
        raw_result = await api_json_job.run_api_json_job(
            settings=api_settings,
            prompt_path=prompt_path,
        )

    yield {"type": "phase", "phase": "validating_output", "progress": 80}
    if api_settings is None:
        result = validate_codex_fact_result_citations(
            CodexFactExtractionResult.model_validate(raw_result),
            source_anchors,
        )
    else:
        result = _validate_api_fact_result(raw_result, source_anchors)
    ctx = ToolContext(conn=conn, scene_id=session.scene_id, session_id=session.id)
    draft_events = await replay_codex_facts(ctx, result)
    for event in draft_events:
        yield event

    summary_content = [{"type": "text", "text": result.summary}]
    summary_msg = AgentMessage(
        id=new_id(),
        session_id=session.id,
        role=AgentRole.ASSISTANT,
        content=summary_content,
        ts=datetime.now(tz=UTC),
    )
    AgentMessagesRepo(conn).insert(summary_msg)
    yield {
        "type": "assistant_message_persisted",
        "id": summary_msg.id,
        "content": summary_content,
    }
    yield {
        "type": "done",
        "summary": result.summary,
        "draft_events": len(draft_events),
        "warnings": result.warnings,
        "progress": 100,
    }


@router.get("/sessions/{session_id}/drafts", response_model=AgentDraftCounts)
def get_draft_counts(session_id: str, conn: ConnDep) -> AgentDraftCounts:
    """Counts of currently-pending drafts owned by this session per table.

    The chat panel's sandbox status bar polls this on draft_* SSE events
    (and on session resume) to render "草稿中：N 项变更". Cheap query: each
    table has an index on draft_session_id.
    """
    _load_alive_session(conn, session_id)
    e = len(EntitiesRepo(conn).list_drafts(session_id))
    r = len(RelationsRepo(conn).list_drafts(session_id))
    g = len(GroupsRepo(conn).list_drafts(session_id))
    i = len(IssuesRepo(conn).list_drafts(session_id))
    s = len(SolutionsRepo(conn).list_drafts(session_id))
    f = len(EvidenceFactsRepo(conn).list_drafts(session_id))
    return AgentDraftCounts(
        entities=e,
        relations=r,
        groups=g,
        issues=i,
        solutions=s,
        facts=f,
        total=e + r + g + i + s + f,
    )


@router.get(
    "/sessions/{session_id}/drafts/items",
    response_model=AgentDraftItems,
)
def get_draft_items(session_id: str, conn: ConnDep) -> AgentDraftItems:
    """Replay every draft row this session owns as SSE-shaped events.

    Used by the chat panel on session bind to hydrate the canvas after
    a page refresh: without this endpoint, drafts persist on disk but
    disappear from the UI because the public REST returns committed-only.

    Each row is converted to the same draft_* event shape the runner
    emits during a live turn (see write.py _entity_payload + the
    AgentDraftEvent union in frontend/src/chat/types.ts), so the
    frontend pipes the result through applyAgentDraftEvent without
    special-casing rehydration.

    Order matters: entities first (relation payloads need a label
    lookup that includes draft entities). Within each table we order
    additions → replacements → tombstones; this is what the user saw
    while the agent was working, so the canvas state ends up identical.
    """
    _load_alive_session(conn, session_id)

    entities_repo = EntitiesRepo(conn)
    entity_drafts = entities_repo.list_drafts(session_id)

    # Label lookup for relation payloads: committed entities + this
    # session's drafts. Drafts win on collision because a replacement
    # carries the up-to-date label the agent intended.
    label_lookup: dict[str, str] = {e.id: e.label for e in entities_repo.list_alive()}
    for d in entity_drafts:
        label_lookup[d.id] = d.label

    events: list[dict[str, Any]] = []

    def _emit_entity_drafts(rows: list[Any]) -> None:
        for d in rows:
            if d.draft_pending_delete:
                # Tombstone: replay the delete with the ORIGINAL id so
                # the canvas marks the committed row as tombstoned, not
                # the draft (which has its own random id).
                events.append({"type": "draft_entity_deleted", "id": d.draft_replaces_id or d.id})
            elif d.draft_replaces_id:
                events.append({"type": "draft_entity_updated", **_entity_payload(d)})
            else:
                events.append({"type": "draft_entity_added", **_entity_payload(d)})

    def _emit_relation_drafts(rows: list[Any]) -> None:
        for d in rows:
            if d.draft_pending_delete:
                events.append({"type": "draft_relation_deleted", "id": d.draft_replaces_id or d.id})
            elif d.draft_replaces_id:
                events.append(
                    {"type": "draft_relation_updated", **_relation_payload(d, label_lookup)}
                )
            else:
                events.append(
                    {"type": "draft_relation_added", **_relation_payload(d, label_lookup)}
                )

    def _emit_group_drafts(rows: list[Any]) -> None:
        for d in rows:
            if d.draft_pending_delete:
                events.append({"type": "draft_group_deleted", "id": d.draft_replaces_id or d.id})
            elif d.draft_replaces_id:
                events.append({"type": "draft_group_updated", **_group_payload(d)})
            else:
                events.append({"type": "draft_group_added", **_group_payload(d)})

    def _emit_issue_drafts(rows: list[Any]) -> None:
        # Issues never tombstone via `delete_issue` — only resolve_issue
        # which is an update. Keep the delete branch defensively.
        for d in rows:
            if d.draft_pending_delete:
                events.append({"type": "draft_issue_deleted", "id": d.draft_replaces_id or d.id})
            elif d.draft_replaces_id:
                events.append({"type": "draft_issue_updated", **_issue_payload(d)})
            else:
                events.append({"type": "draft_issue_added", **_issue_payload(d)})

    def _emit_solution_drafts(rows: list[Any]) -> None:
        for d in rows:
            if d.draft_pending_delete:
                events.append({"type": "draft_solution_deleted", "id": d.draft_replaces_id or d.id})
            elif d.draft_replaces_id:
                events.append({"type": "draft_solution_updated", **_solution_payload(d)})
            else:
                events.append({"type": "draft_solution_added", **_solution_payload(d)})

    def _emit_fact_drafts(rows: list[Any]) -> None:
        for d in rows:
            if d.draft_pending_delete:
                events.append({"type": "draft_fact_deleted", "id": d.draft_replaces_id or d.id})
            elif d.draft_replaces_id:
                events.append({"type": "draft_fact_updated", **_fact_payload(d)})
            else:
                events.append({"type": "draft_fact_added", **_fact_payload(d)})

    _emit_entity_drafts(entity_drafts)
    _emit_relation_drafts(RelationsRepo(conn).list_drafts(session_id))
    _emit_group_drafts(GroupsRepo(conn).list_drafts(session_id))
    _emit_issue_drafts(IssuesRepo(conn).list_drafts(session_id))
    _emit_solution_drafts(SolutionsRepo(conn).list_drafts(session_id))
    _emit_fact_drafts(EvidenceFactsRepo(conn).list_drafts(session_id))

    return AgentDraftItems(events=events)


@router.post(
    "/sessions/{session_id}/commit",
    response_model=AgentCommitResponse,
    status_code=status.HTTP_200_OK,
)
def commit_session_drafts(session_id: str, conn: ConnDep) -> AgentCommitResponse:
    """Apply every draft this session owns across all 5 draftable tables.

    Operations within a single table run atomically (the helper handles
    add/replace/tombstone in the documented order). Across tables we do
    NOT wrap in a single transaction — DuckDB's connection-level transaction
    state is shared with the FastAPI dependency, and the per-table helper
    already commits implicitly. Worst case (process crash mid-commit) the
    user sees a partial commit and can re-run discard for the rest.

    Returns per-table counts plus a top-level total so the UI can render
    a confirmation toast in one read.
    """
    session = _load_alive_session(conn, session_id)
    actor = f"agent:{session_id}"
    # Allocate one commit row up-front so all five repo's revisions
    # share its id. The unified revision timeline groups by commit_id;
    # without this every batch would still appear as N standalone
    # entries (the pre-Phase-1 behaviour).
    commit_row = Commit(
        id=new_id(),
        scene_id=session.scene_id,
        actor=actor,
        message=None,
        source="agent_commit",
        recorded_at=datetime.now(tz=UTC),
    )
    CommitsRepo(conn).insert(commit_row)
    e_summary = EntitiesRepo(conn).commit_drafts(
        session_id,
        actor=actor,
        scene_id=session.scene_id,
        commit_id=commit_row.id,
    )
    r_summary = RelationsRepo(conn).commit_drafts(
        session_id,
        actor=actor,
        scene_id=session.scene_id,
        commit_id=commit_row.id,
    )
    g_summary = GroupsRepo(conn).commit_drafts(
        session_id,
        actor=actor,
        scene_id=session.scene_id,
        commit_id=commit_row.id,
    )
    # Issues/solutions audit hooks land in a later slice — committing
    # those drafts is silent for now.
    i_summary = IssuesRepo(conn).commit_drafts(session_id)
    s_summary = SolutionsRepo(conn).commit_drafts(session_id)
    f_summary = EvidenceFactsRepo(conn).commit_drafts(session_id)
    summaries = [e_summary, r_summary, g_summary, i_summary, s_summary, f_summary]
    total = sum(s["added"] + s["replaced"] + s["deleted"] for s in summaries)
    return AgentCommitResponse(
        entities=AgentCommitTableSummary(**e_summary),
        relations=AgentCommitTableSummary(**r_summary),
        groups=AgentCommitTableSummary(**g_summary),
        issues=AgentCommitTableSummary(**i_summary),
        solutions=AgentCommitTableSummary(**s_summary),
        facts=AgentCommitTableSummary(**f_summary),
        total=total,
    )


@router.post(
    "/sessions/{session_id}/discard",
    response_model=AgentDiscardResponse,
    status_code=status.HTTP_200_OK,
)
def discard_session_drafts(session_id: str, conn: ConnDep) -> AgentDiscardResponse:
    """Drop every draft this session owns. Originals are untouched
    because copy-on-write never mutates them in place.

    Order matters: drafts referencing entities (relations, group members,
    issue anchors, solutions/facts tying to graph rows) must be dropped first or
    DuckDB raises a FK violation when deleting the entity drafts they
    point at. Reverse-FK order: facts → solutions → issues → groups →
    relations → entities.
    """
    _load_alive_session(conn, session_id)
    f = EvidenceFactsRepo(conn).discard_drafts(session_id)
    s = SolutionsRepo(conn).discard_drafts(session_id)
    i = IssuesRepo(conn).discard_drafts(session_id)
    g = GroupsRepo(conn).discard_drafts(session_id)
    r = RelationsRepo(conn).discard_drafts(session_id)
    e = EntitiesRepo(conn).discard_drafts(session_id)
    return AgentDiscardResponse(
        entities=e,
        relations=r,
        groups=g,
        issues=i,
        solutions=s,
        facts=f,
        total=e + r + g + i + s + f,
    )
