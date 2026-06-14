"""Application configuration loaded from environment variables."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings.

    All env vars are prefixed `BOT050_`. Defaults are tuned for local
    single-user development; deployment overrides via env.
    """

    model_config = SettingsConfigDict(
        env_prefix="BOT050_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    # Persistence
    db_path: str = Field(default="./data/graph.duckdb")
    data_uploads_dir: str = Field(default="./data/uploads")
    # Root for chat-attached files. Layout: <root>/scenes/<scene>/attachments/<id><ext>
    # Slice A (Phase C) introduces this; pre-existing /api/documents
    # uploads continue to live under data_uploads_dir. The "scenes/"
    # prefix is part of storage_path values so the on-disk layout is
    # self-explanatory regardless of the root setting.
    attachments_root: str = Field(default="./data")

    # HTTP server
    http_port: int = Field(default=8050)
    http_host: str = Field(default="127.0.0.1")

    # Security: CORS origins. None → default dev whitelist (vite ports
    # on localhost/127.0.0.1). Set to a comma-separated list to lock
    # CORS down for a deployment without code changes — the default
    # whitelist is dropped entirely when this is set.
    cors_origins: str | None = Field(default=None)

    # Security: OpenAPI surface. False → /docs, /redoc, /openapi.json
    # all 404 so a public-facing deployment doesn't expose the schema.
    # Default True keeps local dev exploration intact.
    enable_openapi: bool = Field(default=True)

    # Security: ceiling on per-request upload size. Applied uniformly
    # across attachments, documents/upload, and scenes ingest so no
    # entry point lets a 1GB blob through. 50MiB matches the previous
    # attachments-only limit.
    max_upload_bytes: int = Field(default=50 * 1024 * 1024)

    # Security: optional bearer-token gate on /api/*. When set, every
    # /api/ request must carry `Authorization: Bearer <token>`; /health
    # and OPTIONS preflight are exempt so liveness probes and CORS still
    # work. Default None preserves the local single-user no-auth flow.
    api_token: str | None = Field(default=None)

    # Multi-user: HS256 secret for JWTs from POST /api/auth/login. When
    # set, /api/* requires a valid JWT (except auth + health); graph data
    # lives in per-user DuckDB files under ``user_data_dir``.
    jwt_secret: str | None = Field(default=None)
    registry_db_path: str = Field(default="./data/registry.duckdb")
    user_data_dir: str = Field(default="./data/users")

    # LLM
    llm_provider: str = Field(default="glm")
    llm_model: str | None = Field(default=None)
    # Agent/chat panel defaults. If unset, the agent falls back to
    # llm_provider/llm_model for backward compatibility. Keeping this
    # separate lets the graph assistant move to Responses API models
    # without forcing the document-extraction LLMProvider path to change.
    agent_provider: str | None = Field(default=None)
    agent_model: str | None = Field(default=None)
    # Phase 3 — chunk extraction strategy. "single_pass" wraps the
    # existing one-shot prompt; "two_stage" runs entities-only then
    # relations-given-entities (KG-Gen style). Default keeps current
    # behaviour byte-for-byte.
    extraction_method: str = Field(default="single_pass")
    llm_base_url: str | None = Field(default=None)
    llm_api_key: str | None = Field(default=None)
    # Anthropic-compatible provider aliases. These let the graph assistant
    # consume the same env block used by Claude tooling while still keeping
    # BOT050_LLM_* as the provider-agnostic deployment contract.
    anthropic_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BOT050_ANTHROPIC_BASE_URL", "ANTHROPIC_BASE_URL"),
    )
    anthropic_auth_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BOT050_ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN"),
    )
    openai_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BOT050_OPENAI_BASE_URL", "OPENAI_BASE_URL"),
    )
    openai_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BOT050_OPENAI_API_KEY", "OPENAI_API_KEY"),
    )
    openai_reasoning_effort: str = Field(default="xhigh")
    openai_disable_response_storage: bool = Field(default=True)
    llm_max_concurrency: int = Field(default=5)
    # 300s = 5min. Document chunk extraction with retry can legitimately
    # take 60-120s per call against the GLM gateway; the previous 120s
    # ceiling triggered timeouts on long chunks and hid the failure
    # behind a confusing "LLM call exceeded 180s" surface (gateway-side
    # timeout layered on top of ours). 5min gives 5x headroom.
    llm_timeout_seconds: int = Field(default=300)

    # GLM provider tuning
    # GLM-5.1 enables extended thinking by default and can burn 60k+ chars
    # of CoT on broad prompts (e.g. "all stakeholders in dental procurement"),
    # never opening a tool_use block before timing out. Setting this True
    # appends `{"thinking": {"type": "disabled"}}` to the request — the
    # gateway forwards it as Zhipu's `enable_thinking: false`.
    glm_disable_thinking: bool = Field(default=True)
    # Hard ceiling on thinking_delta chars per call. If `disable_thinking`
    # is ignored by the gateway and CoT still runs away, the streaming
    # parser aborts at this limit with a friendly "请缩窄 prompt" message
    # instead of letting the user wait the full timeout.
    glm_max_thinking_chars: int = Field(default=20000)

    # Xiaomi MiMo provider (OpenAI-compatible).
    # Optional — only the agent panel uses these (one-shot extraction
    # still goes through llm_provider). The default base targets the
    # Token Plan (订阅制) SGP gateway, which expects a `tp-` key. The
    # 按量付费 endpoint `api.xiaomimimo.com` is intentionally NOT the
    # default — Token Plan is the sanctioned billing path. Other
    # regional gateways: token-plan-cn (mainland) / token-plan-ams (EU).
    # Default model is the flagship reasoning model; /api/agent/models
    # exposes the full menu.
    mimo_api_key: str | None = Field(default=None)
    mimo_base_url: str = Field(default="https://token-plan-sgp.xiaomimimo.com/v1")
    mimo_default_model: str = Field(default="mimo-v2.5-pro")
    # MiMo's reasoning_content stream can run away on broad prompts the
    # same way GLM thinking can. Same 20k char ceiling triggers an early
    # abort with a friendly "请缩窄 prompt" message.
    mimo_max_thinking_chars: int = Field(default=20000)
    # MiMo is a reasoning model — `max_completion_tokens` is the COMBINED
    # budget for chain-of-thought + final content + tool_calls. The skill's
    # documented gateway floor is 1024, but for file-analysis / multi-step
    # reasoning prompts the CoT can eat 4096+ tokens before any visible
    # output, leaving the runner with empty content and surfacing a
    # confusing "model returned nothing" error to the user. 16384 gives
    # reasoning models enough headroom to think AND respond on typical
    # graph-editing prompts; bump higher for very long file analysis.
    mimo_max_completion_tokens: int = Field(default=16384)

    # Document ingestion
    max_chunk_chars: int = Field(default=6000)
    chunk_overlap_chars: int = Field(default=200)

    # OCR (A3a) — OpenRouter baidu/qianfan-ocr-fast:free for scanned PDF
    # and image-document fallback. `openrouter_api_key` unset means OCR
    # is silently disabled: PdfText returns its (possibly empty) extract
    # and the pipeline carries on. When set, ingestion_service falls
    # through to PdfOcrIngestor for PDFs whose pdf_text output falls
    # below `ocr_fallback_chars_per_page` (characters per page average).
    openrouter_api_key: str | None = Field(default=None)
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1")
    ocr_model: str = Field(default="baidu/qianfan-ocr-fast:free")
    ocr_fallback_chars_per_page: int = Field(default=50)
    ocr_page_dpi: int = Field(default=200)

    # Agent context window (Slice G.1). GLM-5.1 supports 1M tokens of
    # context; the chat panel uses this as the denominator for the
    # context-usage pill (last_turn_input_tokens / context_window).
    agent_context_window_tokens: int = Field(default=1_000_000)

    # Agent per-call output budget. Broad policy/interview extraction
    # turns often need to emit many tool calls before the assistant can
    # summarize. 16k keeps Responses/MiMo-style reasoning models from
    # exhausting the default 4k output cap before any write tool appears.
    agent_max_output_tokens: int = Field(default=16_384)

    # Agent compact threshold (Slice G.1 + Slice G.2). When a turn's
    # input_tokens crosses this number, the chat panel turns the pill
    # red and Slice G.2's auto-compact summarises older messages so the
    # next turn fits comfortably under the threshold again. 81.5% of
    # the 1M window matches the documented GLM-5.1 warning line.
    agent_compact_threshold_tokens: int = Field(default=815_000)

    # Local Codex extraction. This path launches the local Codex CLI
    # under ChatGPT login and strips API-key env vars from the subprocess.
    # It is separate from the normal OpenAI/Claude/MiMo chat providers.
    codex_command: str = Field(default="codex")
    codex_model: str = Field(default="gpt-5.5")
    codex_timeout_seconds: int = Field(default=1800)
    codex_max_attachment_chars: int = Field(default=80_000)
    codex_jobs_dir: str = Field(default="./data/codex_jobs")


def get_settings() -> Settings:
    """Single-source Settings accessor (for FastAPI dependencies)."""
    return Settings()
