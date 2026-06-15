"""
BOT100 Harness — Multi-Provider LLM Client v2

Configuration Protocol:
    1. llm_config.json (preferred) — structured, per-provider params
    2. .env LLM__<TAG>__<FIELD> (fallback) — flat key-value

Capabilities:
    - Multi-provider fallback chain with health tracking
    - Per-provider temperature, top_p, max_tokens overrides
    - Streaming output (OpenAI SSE + Anthropic SSE)
    - Thinking / Extended Reasoning mode (provider-aware injection)
    - $env: variable resolution for secrets
    - Resilience: retry with exponential backoff

Usage:
    from bot100.harness.llm_provider import LLMProviderRegistry
    registry = LLMProviderRegistry.from_config()  # auto-detect json or env
    response, tag = registry.call(messages, tools=[], system_prompt="")
    # or streaming:
    for chunk in registry.call_stream(messages, system_prompt=""):
        print(chunk["text"], end="")
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any

# Resilience imports
from .resilience.retry import RetryPolicy, with_retry

logger = logging.getLogger("BOT100_LLMProvider")


# ---------------------------------------------------------------------------
#  Provider Data Model
# ---------------------------------------------------------------------------

@dataclass
class LLMProvider:
    """Single LLM provider configuration with generation parameters."""
    tag: str                       # e.g. "SILICONFLOW", "OPENAI"
    api_key: str
    base_url: str                  # Raw URL (normalized at call time)
    model: str
    api_type: str = "openai"       # "openai" | "anthropic"
    max_tokens: int = 4096

    # Generation parameters
    temperature: float = 0.7
    top_p: float = 0.95
    stream: bool = False

    # Thinking / Extended reasoning
    thinking_enabled: bool = False
    thinking_budget_tokens: int = 8192

    # Vendor-specific pass-through (injected raw into request body)
    extra_params: dict[str, Any] = field(default_factory=dict)

    # Per-provider timeout
    timeout: int = 120

    # Runtime stats (not persisted)
    consecutive_failures: int = 0
    last_failure_time: float = 0.0
    total_calls: int = 0
    total_failures: int = 0

    @property
    def is_healthy(self) -> bool:
        """Provider is healthy if < 3 consecutive failures or cooldown expired."""
        if self.consecutive_failures < 3:
            return True
        # 60s cooldown after 3+ consecutive failures
        return (time.monotonic() - self.last_failure_time) > 60.0

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.total_calls += 1

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        self.last_failure_time = time.monotonic()
        self.total_calls += 1
        self.total_failures += 1

    @property
    def clean_base_url(self) -> str:
        """
        Normalize base_url:
        - Strip trailing slash
        - Strip trailing /v1, /v1beta, etc. (caller appends the right path)
        """
        url = self.base_url.rstrip("/")
        for suffix in ("/v1", "/v1beta", "/v4"):
            if url.endswith(suffix):
                url = url[:-len(suffix)]
                break
        return url

    def __repr__(self) -> str:
        status = "✓" if self.is_healthy else "✗"
        flags = []
        if self.stream:
            flags.append("stream")
        if self.thinking_enabled:
            flags.append(f"thinking:{self.thinking_budget_tokens}")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        return (
            f"LLMProvider({status} {self.tag}: {self.model} @ {self.base_url}, "
            f"T={self.temperature}, type={self.api_type}{flag_str})"
        )


# ---------------------------------------------------------------------------
#  Provider Registry
# ---------------------------------------------------------------------------

class LLMProviderRegistry:
    """
    Multi-provider LLM registry with fallback chain, streaming, and thinking.

    Loading priority:
        1. llm_config.json (structured, preferred)
        2. .env LLM__<TAG>__<FIELD> (fallback)
    """

    _ENV_PATTERN = re.compile(r"^LLM__([A-Z0-9_]+)__([A-Z_]+)$")

    def __init__(
        self,
        providers: list[LLMProvider] | None = None,
        retry_policy: RetryPolicy | None = None,
    ):
        self._providers: list[LLMProvider] = providers or []
        self._max_turns: int = 5
        # Resilience: retry policy with exponential backoff
        self._retry_policy = retry_policy or RetryPolicy(
            max_attempts=3,
            base_delay=1.0,
            max_delay=60.0,
            exponential_base=2.0,
            jitter=True,
            retryable_status_codes=(408, 429, 500, 502, 503, 504),
        )

    # ------------------------------------------------------------------
    #  Factory Methods
    # ------------------------------------------------------------------

    @classmethod
    def from_config(cls, bot_root: str = "") -> LLMProviderRegistry:
        """
        Auto-detect configuration source:
        1. Try config/llm_config.json (new location)
        2. Try llm_config.json in bot_root (legacy location)
        3. Fallback to .env parsing
        """
        # Check new config/ location first
        if bot_root:
            json_path = os.path.join(bot_root, "config", "llm_config.json")
            legacy_path = os.path.join(bot_root, "llm_config.json")
        else:
            json_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                "config", "llm_config.json",
            )
            legacy_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                "llm_config.json",
            )

        if os.path.exists(json_path):
            logger.info(f"Loading LLM config from {json_path}")
            return cls.from_config_file(json_path)
        elif os.path.exists(legacy_path):
            logger.info(f"Loading LLM config from legacy path {legacy_path}")
            return cls.from_config_file(legacy_path)
        else:
            logger.info("No llm_config.json found, falling back to .env")
            return cls.from_env()

    @classmethod
    def from_config_file(cls, config_path: str) -> LLMProviderRegistry:
        """
        Load from llm_config.json with $env: variable resolution.

        Config format:
        {
            "defaults": { "temperature": 0.7, ... },
            "providers": [ { "tag": "X", "api_key": "$env:VAR", ... } ],
            "priority": ["X", "Y"],
            "max_turns": 5
        }
        """
        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)

        defaults = config.get("defaults", {})
        default_thinking = defaults.get("thinking", {})

        providers: dict[str, LLMProvider] = {}

        for p_conf in config.get("providers", []):
            tag = p_conf.get("tag", "UNKNOWN")
            api_key = _resolve_env_ref(p_conf.get("api_key", ""))
            if not api_key:
                logger.debug(f"Skipping provider {tag}: no API key")
                continue

            thinking = p_conf.get("thinking", default_thinking)

            providers[tag] = LLMProvider(
                tag=tag,
                api_key=api_key,
                base_url=p_conf.get("base_url", "https://api.openai.com/v1"),
                model=p_conf.get("model", "gpt-4o"),
                api_type=p_conf.get("api_type", "openai").lower(),
                max_tokens=p_conf.get("max_tokens", defaults.get("max_tokens", 4096)),
                temperature=p_conf.get("temperature", defaults.get("temperature", 0.7)),
                top_p=p_conf.get("top_p", defaults.get("top_p", 0.95)),
                stream=p_conf.get("stream", defaults.get("stream", False)),
                thinking_enabled=thinking.get("enabled", False),
                thinking_budget_tokens=thinking.get("budget_tokens", 8192),
                extra_params=p_conf.get("extra_params", {}),
                timeout=p_conf.get("timeout", defaults.get("timeout", 120)),
            )

        # Apply priority ordering
        priority = config.get("priority", list(providers.keys()))

        # Override primary provider if specified in environment
        active_provider = os.environ.get("ACTIVE_LLM_PROVIDER", "").strip().upper()
        if active_provider and active_provider in providers:
            priority = [active_provider] + [p for p in priority if p != active_provider]

        ordered = _apply_priority(providers, priority)

        registry = cls(ordered)
        registry._max_turns = config.get("max_turns", 5)

        if ordered:
            logger.info(
                f"LLM Provider chain: {' → '.join(p.tag for p in ordered)} "
                f"(primary: {ordered[0].tag}/{ordered[0].model})"
            )
        else:
            logger.warning("No LLM providers configured (all API keys empty).")

        return registry

    @classmethod
    def from_env(cls) -> LLMProviderRegistry:
        """
        Build registry from environment variables.

        Scans in order:
        1. LLM__<TAG>__<FIELD> (legacy structured format)
        2. <TAG>_API_KEY (simplified format from new .env)
        3. LLM_API_KEY (ancient flat format)
        """
        tag_fields: dict[str, dict[str, str]] = {}

        # 1. Legacy structured format: LLM__TAG__FIELD
        for key, value in os.environ.items():
            m = cls._ENV_PATTERN.match(key)
            if m and value.strip():
                tag = m.group(1)
                field_name = m.group(2)
                tag_fields.setdefault(tag, {})[field_name] = value.strip()

        # 2. Simplified format: TAG_API_KEY (new .env style)
        #    Known provider tags to scan for
        _KNOWN_TAGS = [
            "SILICONFLOW", "DEEPSEEK", "OPENAI", "ANTHROPIC",
            "GEMINI", "MINIMAX", "ZHIPU", "OPENROUTER",
        ]
        _TAG_DEFAULTS: dict[str, dict[str, str]] = {
            "SILICONFLOW": {"BASE_URL": "https://api.siliconflow.cn/v1", "MODEL": "Pro/zai-org/GLM-5", "API_TYPE": "openai"},
            "DEEPSEEK": {"BASE_URL": "https://api.deepseek.com/v1", "MODEL": "deepseek-chat", "API_TYPE": "openai"},
            "OPENAI": {"BASE_URL": "https://api.openai.com/v1", "MODEL": "gpt-4o", "API_TYPE": "openai"},
            "ANTHROPIC": {"BASE_URL": "https://api.anthropic.com", "MODEL": "claude-sonnet-4-20250514", "API_TYPE": "anthropic"},
            "GEMINI": {"BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai", "MODEL": "gemini-2.5-flash", "API_TYPE": "openai"},
            "MINIMAX": {"BASE_URL": "https://api.minimax.chat/v1", "MODEL": "MiniMax-M1", "API_TYPE": "openai"},
            "ZHIPU": {"BASE_URL": "https://open.bigmodel.cn/api/paas/v4", "MODEL": "glm-4-plus", "API_TYPE": "openai"},
            "OPENROUTER": {"BASE_URL": "https://openrouter.ai/api/v1", "MODEL": "qwen/qwen3.6-plus:free", "API_TYPE": "openai"},
        }
        for tag in _KNOWN_TAGS:
            env_key = f"{tag}_API_KEY"
            api_key = os.getenv(env_key, "").strip()
            if api_key and tag not in tag_fields:
                defaults = _TAG_DEFAULTS.get(tag, {})
                tag_fields[tag] = {
                    "API_KEY": api_key,
                    "BASE_URL": defaults.get("BASE_URL", "https://api.openai.com/v1"),
                    "MODEL": defaults.get("MODEL", "gpt-4o"),
                    "API_TYPE": defaults.get("API_TYPE", "openai"),
                }
                logger.info(f"Discovered provider {tag} via simplified {env_key}")

        # 3. Ancient flat env var support
        legacy_key = os.getenv("LLM_API_KEY", "").strip()
        if legacy_key and "LEGACY" not in tag_fields and not tag_fields:
            tag_fields["LEGACY"] = {
                "API_KEY": legacy_key,
                "BASE_URL": os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
                "MODEL": os.getenv("LLM_MODEL", "gpt-4o"),
                "API_TYPE": _detect_api_type(os.getenv("LLM_BASE_URL", "")),
            }
            logger.warning("Using legacy LLM_API_KEY. Migrate to llm_config.json.")

        providers: dict[str, LLMProvider] = {}
        for tag, fields in tag_fields.items():
            api_key = fields.get("API_KEY", "")
            if not api_key:
                continue
            providers[tag] = LLMProvider(
                tag=tag,
                api_key=api_key,
                base_url=fields.get("BASE_URL", "https://api.openai.com/v1"),
                model=fields.get("MODEL", "gpt-4o"),
                api_type=fields.get("API_TYPE", "openai").lower(),
                max_tokens=int(fields.get("MAX_TOKENS", "4096")),
                temperature=float(fields.get("TEMPERATURE", "0.7")),
                top_p=float(fields.get("TOP_P", "0.95")),
                stream=fields.get("STREAM", "").lower() in ("true", "1", "yes"),
                timeout=int(fields.get("TIMEOUT", "120")),
            )

        # Priority: ACTIVE_LLM_PROVIDER > LLM_PROVIDER_PRIORITY > discovery order
        active_provider = os.getenv("ACTIVE_LLM_PROVIDER", "").strip().upper()
        priority_str = os.getenv("LLM_PROVIDER_PRIORITY", "")
        if priority_str:
            priority = [t.strip().upper() for t in priority_str.split(",") if t.strip()]
        else:
            priority = list(providers.keys())
        if active_provider and active_provider in providers:
            priority = [active_provider] + [p for p in priority if p != active_provider]

        ordered = _apply_priority(providers, priority)
        registry = cls(ordered)
        registry._max_turns = int(os.getenv("LLM_MAX_TURNS", "5"))

        if ordered:
            logger.info(
                f"LLM Provider chain: {' → '.join(p.tag for p in ordered)} "
                f"(primary: {ordered[0].tag}/{ordered[0].model})"
            )
        else:
            logger.warning("No LLM providers configured. LLM executor will be disabled.")

        return registry

    # ------------------------------------------------------------------
    #  Public API
    # ------------------------------------------------------------------

    @property
    def has_providers(self) -> bool:
        return len(self._providers) > 0

    @property
    def primary(self) -> LLMProvider | None:
        return self._providers[0] if self._providers else None

    @property
    def provider_count(self) -> int:
        return len(self._providers)

    @property
    def max_turns(self) -> int:
        return self._max_turns

    def get_provider(self, tag: str) -> LLMProvider | None:
        for p in self._providers:
            if p.tag == tag:
                return p
        return None

    def list_providers(self) -> list[dict[str, Any]]:
        """List all providers with status for diagnostics."""
        return [
            {
                "tag": p.tag,
                "model": p.model,
                "api_type": p.api_type,
                "base_url": p.base_url,
                "healthy": p.is_healthy,
                "calls": p.total_calls,
                "failures": p.total_failures,
                "temperature": p.temperature,
                "stream": p.stream,
                "thinking": p.thinking_enabled,
            }
            for p in self._providers
        ]

    def call(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        system_prompt: str = "",
        provider_tag: str | None = None,
        *,
        stream: bool | None = None,
        temperature: float | None = None,
    ) -> tuple[dict | None, str]:
        """
        Call LLM with automatic fallback.

        Args:
            messages: Conversation messages
            tools: Tool definitions (Anthropic format — auto-converted for OpenAI)
            system_prompt: System instruction
            provider_tag: Force a specific provider (skip fallback chain)
            stream: Override provider's stream setting (None = use provider default)
            temperature: Override provider's temperature (None = use provider default)

        Returns:
            (response_dict, provider_tag_used) or (None, "") on total failure.
            Response is normalized to Anthropic format regardless of provider type.
        """
        try:
            import httpx  # noqa: F401
        except ImportError:
            logger.error("httpx not installed — run: pip install httpx")
            return None, ""

        tools = tools or []
        overrides = _CallOverrides(stream=stream, temperature=temperature)

        if provider_tag:
            provider = self.get_provider(provider_tag)
            if provider is None:
                logger.error(f"Provider '{provider_tag}' not found")
                return None, ""
            result = self._call_single(provider, messages, tools, system_prompt, overrides)
            return result, provider_tag if result else (None, "")

        for provider in self._providers:
            if not provider.is_healthy:
                logger.warning(
                    f"Skipping unhealthy {provider.tag} "
                    f"({provider.consecutive_failures} consecutive failures)"
                )
                continue
            result = self._call_single(provider, messages, tools, system_prompt, overrides)
            if result is not None:
                return result, provider.tag

        logger.error("All LLM providers exhausted.")
        return None, ""

    def call_stream(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        system_prompt: str = "",
        provider_tag: str | None = None,
        *,
        temperature: float | None = None,
    ) -> Generator[dict[str, Any], None, str | None]:
        """
        Stream LLM response as progressive chunks.

        Yields dicts:
            {"type": "text_delta", "text": "..."}
            {"type": "thinking_delta", "text": "..."}
            {"type": "tool_call_delta", "data": {...}}
            {"type": "done", "full_text": "...", "provider": "TAG"}

        Returns provider_tag via generator return value.

        T3.5: stream retry. We attempt each provider up to
        ``self._retry_policy.max_attempts`` times for transient failures
        (5xx, connection drop, timeout) — BUT only if no chunks have been
        emitted yet. Once the first delta is yielded we can't safely
        retry without duplicating output, so a mid-stream error falls
        through to provider fallback as before.
        """
        try:
            import httpx  # noqa: F401
        except ImportError:
            logger.error("httpx not installed")
            return None

        tools = tools or []
        overrides = _CallOverrides(stream=True, temperature=temperature)
        providers_to_try = (
            [self.get_provider(provider_tag)] if provider_tag
            else [p for p in self._providers if p.is_healthy]
        )

        policy = self._retry_policy

        for provider in providers_to_try:
            if provider is None:
                continue

            for attempt in range(policy.max_attempts):
                yielded_any = False
                try:
                    stream_iter = (
                        self._stream_anthropic(provider, messages, tools, system_prompt, overrides)
                        if provider.api_type == "anthropic"
                        else self._stream_openai(provider, messages, tools, system_prompt, overrides)
                    )
                    for chunk in stream_iter:
                        yielded_any = True
                        yield chunk
                    provider.record_success()
                    return provider.tag
                except Exception as e:
                    # Mid-stream failure: provider has partially answered.
                    # Don't retry within the same provider (would
                    # duplicate the consumer's view) and don't fall
                    # through to the next provider either — the caller
                    # asked for THIS provider's voice and a retry on
                    # another would mix outputs. Surface the failure.
                    if yielded_any:
                        provider.record_failure()
                        logger.error(
                            "Stream failed mid-flight for %s after %d byte(s) yielded: %s",
                            provider.tag,
                            attempt,
                            e,
                            exc_info=True,
                        )
                        # Break out of attempt-retry loop; caller sees the
                        # partial output already yielded and the
                        # consumer's done-or-not signal (no "done" event
                        # emitted) flags the truncation.
                        break

                    # Pre-first-chunk failure: classify with the shared
                    # retry policy. Non-retryable errors (auth, 4xx) bail
                    # immediately to the next provider. Retryable ones
                    # sleep + retry up to max_attempts, then fall through.
                    if not policy.should_retry(e):
                        provider.record_failure()
                        logger.warning(
                            "Stream non-retryable error on %s: %s",
                            provider.tag,
                            e,
                        )
                        break
                    if attempt == policy.max_attempts - 1:
                        provider.record_failure()
                        logger.error(
                            "Stream exhausted %d attempts on %s: %s",
                            policy.max_attempts,
                            provider.tag,
                            e,
                        )
                        break
                    delay = policy.calculate_delay(attempt)
                    policy.on_retry(attempt, e, delay)
                    time.sleep(delay)

        logger.error("All providers exhausted for streaming.")
        return None

    # ------------------------------------------------------------------
    #  Compatibility bridge
    # ------------------------------------------------------------------

    def to_api_config(self) -> dict[str, Any] | None:
        """Build legacy api_config dict from primary provider."""
        p = self.primary
        if p is None:
            return None
        return {
            "api_key": p.api_key,
            "model": p.model,
            "base_url": p.clean_base_url,
            "max_turns": self._max_turns,
            "api_type": p.api_type,
        }

    # ------------------------------------------------------------------
    #  Internal: Non-streaming calls
    # ------------------------------------------------------------------

    def _call_single(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> dict | None:
        """Call a single provider (non-streaming) with retry. Returns normalized response."""

        logger.debug(f"Calling {provider.tag}: {provider.model}")

        @with_retry(self._retry_policy)
        def _execute_call():
            if provider.api_type == "anthropic":
                return self._call_anthropic(provider, messages, tools, system_prompt, overrides)
            else:
                return self._call_openai(provider, messages, tools, system_prompt, overrides)

        try:
            result = _execute_call()

            if result is not None:
                provider.record_success()
            else:
                provider.record_failure()
            return result
        except Exception as e:
            provider.record_failure()
            logger.error(f"Provider {provider.tag} failed after retries: {e}", exc_info=True)
            return None

    def _build_openai_body(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> dict[str, Any]:
        """Build request body for OpenAI-compatible APIs."""
        api_messages: list[dict] = []
        if system_prompt:
            api_messages.append({"role": "system", "content": system_prompt})
        api_messages.extend(normalize_messages_for_openai_chat_api(messages))

        temp = overrides.temperature if overrides.temperature is not None else provider.temperature

        body: dict[str, Any] = {
            "model": provider.model,
            "max_tokens": provider.max_tokens,
            "messages": api_messages,
            "temperature": temp,
            "top_p": provider.top_p,
        }

        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("input_schema", {
                            "type": "object", "properties": {}, "required": [],
                        }),
                    },
                }
                for t in tools
            ]

        # Inject thinking parameters
        body = self._inject_thinking_params(provider, body)

        # Inject vendor-specific extra params
        if provider.extra_params:
            body.update(provider.extra_params)

        return body

    def _build_anthropic_body(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> dict[str, Any]:
        """Build request body for Anthropic Messages API."""
        temp = overrides.temperature if overrides.temperature is not None else provider.temperature

        body: dict[str, Any] = {
            "model": provider.model,
            "max_tokens": provider.max_tokens,
            "messages": messages,
            "temperature": temp,
            "top_p": provider.top_p,
        }
        if tools:
            body["tools"] = tools
        if system_prompt:
            body["system"] = system_prompt

        # Inject thinking parameters
        body = self._inject_thinking_params(provider, body)

        # Inject vendor-specific extra params
        if provider.extra_params:
            body.update(provider.extra_params)

        return body

    def _call_openai(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> dict | None:
        """Call OpenAI-compatible API. Returns normalized Anthropic-format response."""
        import httpx

        url = provider.clean_base_url + "/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        }
        # OpenRouter-specific headers for attribution and leaderboard
        if provider.tag == "OPENROUTER":
            headers["HTTP-Referer"] = "https://github.com/BOT100"
            headers["X-Title"] = "BOT100 Policy Research Agent"
        body = self._build_openai_body(provider, messages, tools, system_prompt, overrides)
        body["stream"] = False

        with httpx.Client(timeout=provider.timeout) as client:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()

        return _normalize_openai_response(data, provider)

    def _call_anthropic(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> dict | None:
        """Call Anthropic Messages API. Returns raw Anthropic response (already native format)."""
        import httpx

        url = provider.clean_base_url + "/v1/messages"
        headers = {
            "x-api-key": provider.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        body = self._build_anthropic_body(provider, messages, tools, system_prompt, overrides)
        body["stream"] = False

        with httpx.Client(timeout=provider.timeout) as client:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            result = resp.json()

        # Tag provider for tracing
        result["_provider"] = provider.tag
        return result

    # ------------------------------------------------------------------
    #  Internal: Streaming calls
    # ------------------------------------------------------------------

    def _stream_openai(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> Generator[dict[str, Any], None, None]:
        """Stream OpenAI-compatible SSE. Yields normalized chunks."""
        import httpx

        url = provider.clean_base_url + "/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        }
        # OpenRouter-specific headers for attribution and leaderboard
        if provider.tag == "OPENROUTER":
            headers["HTTP-Referer"] = "https://github.com/BOT100"
            headers["X-Title"] = "BOT100 Policy Research Agent"
        body = self._build_openai_body(provider, messages, tools, system_prompt, overrides)
        body["stream"] = True

        full_text = ""
        tool_calls_buffer: dict[int, dict] = {}

        with httpx.Client(timeout=provider.timeout) as client:
            with client.stream("POST", url, headers=headers, json=body) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload == "[DONE]":
                        break

                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue

                    choices = chunk.get("choices", [])
                    if not choices:
                        continue

                    delta = choices[0].get("delta", {})

                    # Text content
                    text = delta.get("content", "")
                    if text:
                        full_text += text
                        yield {"type": "text_delta", "text": text}

                    # Reasoning / thinking content (DeepSeek R1, Qwen3)
                    reasoning = delta.get("reasoning_content", "")
                    if reasoning:
                        yield {"type": "thinking_delta", "text": reasoning}

                    # Tool calls
                    for tc_delta in delta.get("tool_calls", []):
                        idx = tc_delta.get("index", 0)
                        if idx not in tool_calls_buffer:
                            tool_calls_buffer[idx] = {
                                "id": tc_delta.get("id", ""),
                                "name": tc_delta.get("function", {}).get("name", ""),
                                "arguments": "",
                            }
                        arg_chunk = tc_delta.get("function", {}).get("arguments", "")
                        if arg_chunk:
                            tool_calls_buffer[idx]["arguments"] += arg_chunk

        # Emit tool calls if any
        for tc in tool_calls_buffer.values():
            try:
                args = json.loads(tc["arguments"])
            except json.JSONDecodeError:
                args = {}
            yield {
                "type": "tool_call",
                "id": tc["id"],
                "name": tc["name"],
                "input": args,
            }

        yield {
            "type": "done",
            "full_text": full_text,
            "provider": provider.tag,
        }

    def _stream_anthropic(
        self,
        provider: LLMProvider,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str,
        overrides: _CallOverrides,
    ) -> Generator[dict[str, Any], None, None]:
        """Stream Anthropic SSE. Yields normalized chunks."""
        import httpx

        url = provider.clean_base_url + "/v1/messages"
        headers = {
            "x-api-key": provider.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        body = self._build_anthropic_body(provider, messages, tools, system_prompt, overrides)
        body["stream"] = True

        full_text = ""
        current_tool: dict | None = None
        tool_json_buffer = ""

        with httpx.Client(timeout=provider.timeout) as client:
            with client.stream("POST", url, headers=headers, json=body) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:]

                    try:
                        event = json.loads(payload)
                    except json.JSONDecodeError:
                        continue

                    event_type = event.get("type", "")

                    if event_type == "content_block_start":
                        block = event.get("content_block", {})
                        if block.get("type") == "tool_use":
                            current_tool = {
                                "id": block.get("id", ""),
                                "name": block.get("name", ""),
                            }
                            tool_json_buffer = ""

                    elif event_type == "content_block_delta":
                        delta = event.get("delta", {})
                        delta_type = delta.get("type", "")

                        if delta_type == "text_delta":
                            text = delta.get("text", "")
                            full_text += text
                            yield {"type": "text_delta", "text": text}

                        elif delta_type == "thinking_delta":
                            yield {"type": "thinking_delta", "text": delta.get("thinking", "")}

                        elif delta_type == "input_json_delta":
                            tool_json_buffer += delta.get("partial_json", "")

                    elif event_type == "content_block_stop":
                        if current_tool:
                            try:
                                args = json.loads(tool_json_buffer) if tool_json_buffer else {}
                            except json.JSONDecodeError:
                                args = {}
                            yield {
                                "type": "tool_call",
                                "id": current_tool["id"],
                                "name": current_tool["name"],
                                "input": args,
                            }
                            current_tool = None
                            tool_json_buffer = ""

                    elif event_type == "message_stop":
                        break

        yield {
            "type": "done",
            "full_text": full_text,
            "provider": provider.tag,
        }

    # ------------------------------------------------------------------
    #  Internal: Thinking mode injection
    # ------------------------------------------------------------------

    @staticmethod
    def _inject_thinking_params(provider: LLMProvider, body: dict) -> dict:
        """
        Inject provider-specific thinking/reasoning parameters.

        Protocol mapping:
            Anthropic  → "thinking": {"type": "enabled", "budget_tokens": N}
            OpenAI o*  → "reasoning_effort": "high"
            Gemini     → "generationConfig.thinkingConfig.thinkingBudget"
            SiliconFlow → extra_body.enable_thinking
            DeepSeek   → model swap to deepseek-reasoner (handled at config level)
        """
        if not provider.thinking_enabled:
            return body

        if provider.api_type == "anthropic":
            body["thinking"] = {
                "type": "enabled",
                "budget_tokens": provider.thinking_budget_tokens,
            }
            # Anthropic extended thinking requires temperature removal or =1
            body.pop("temperature", None)
            body.pop("top_p", None)

        elif provider.tag == "GEMINI":
            # Gemini thinking mode via OpenAI-compat endpoint
            body.setdefault("extra_body", {})
            body["extra_body"]["thinkingConfig"] = {
                "thinkingBudget": provider.thinking_budget_tokens,
            }

        elif provider.tag == "SILICONFLOW":
            # SiliconFlow models (Qwen3, etc.) with thinking support
            body["enable_thinking"] = True
            body["thinking_budget"] = provider.thinking_budget_tokens

        elif provider.tag in ("OPENAI",):
            # For o1/o3 models, set reasoning effort
            body["reasoning_effort"] = "high"
            # o-series models don't support temperature
            body.pop("temperature", None)
            body.pop("top_p", None)

        return body


# ---------------------------------------------------------------------------
#  Internal: Call overrides (per-request parameter injection)
# ---------------------------------------------------------------------------

@dataclass
class _CallOverrides:
    """Per-request overrides that take priority over provider defaults."""
    stream: bool | None = None
    temperature: float | None = None


# ---------------------------------------------------------------------------
#  Helpers
# ---------------------------------------------------------------------------

def normalize_messages_for_openai_chat_api(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Anthropic-style tool blocks to OpenAI Chat Completions format.

    The chat server persists ``assistant`` turns with ``content`` as a list of
    ``tool_use`` blocks and follows with ``user`` turns whose ``content`` is a
    list of ``tool_result`` blocks. Anthropic Messages API accepts that shape;
    OpenAI-compatible APIs require ``assistant.tool_calls`` plus separate
    ``role: \"tool\"`` messages. Without this mapping the second LLM round
    fails (400 / empty stream) and the agentic loop appears \"stuck\" after
    ``web_search``.
    """
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role")
        content = m.get("content")

        if role == "assistant" and isinstance(content, list):
            text_parts: list[str] = []
            tool_calls_oai: list[dict[str, Any]] = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    text_parts.append(str(block.get("text") or ""))
                elif btype == "tool_use":
                    tid = str(block.get("id") or "")
                    name = str(block.get("name") or "")
                    raw_in = block.get("input", {})
                    try:
                        arg_str = json.dumps(raw_in, ensure_ascii=False) if raw_in is not None else "{}"
                    except (TypeError, ValueError):
                        arg_str = "{}"
                    tool_calls_oai.append(
                        {
                            "id": tid,
                            "type": "function",
                            "function": {"name": name, "arguments": arg_str},
                        },
                    )
            msg: dict[str, Any] = {"role": "assistant"}
            joined = "".join(text_parts)
            if tool_calls_oai:
                msg["content"] = joined if joined.strip() else None
                msg["tool_calls"] = tool_calls_oai
                out.append(msg)
                continue
            # List of blocks but no tool_use (e.g. only text or unknown types)
            if joined.strip():
                out.append({"role": "assistant", "content": joined})
                continue
            out.append(dict(m))
            continue

        if role == "user" and isinstance(content, list):
            text_bits: list[str] = []
            tool_results: list[dict[str, Any]] = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text_bits.append(str(block.get("text") or ""))
                elif block.get("type") == "tool_result":
                    tool_results.append(block)
            if tool_results:
                plain = "".join(text_bits).strip()
                if plain:
                    out.append({"role": "user", "content": plain})
                for tr in tool_results:
                    tcid = str(tr.get("tool_use_id") or tr.get("id") or "")
                    c = tr.get("content", "")
                    if not isinstance(c, str):
                        c = json.dumps(c, ensure_ascii=False)
                    out.append({"role": "tool", "tool_call_id": tcid, "content": c})
                continue

        out.append(dict(m))
    return out


def _resolve_env_ref(value: str) -> str:
    """Resolve '$env:VAR_NAME' to os.environ.get(VAR_NAME, '')."""
    if isinstance(value, str) and value.startswith("$env:"):
        var_name = value[5:]
        return os.environ.get(var_name, "")
    return value


def _detect_api_type(base_url: str) -> str:
    """Auto-detect API type from base URL."""
    if not base_url:
        return "openai"
    if "anthropic" in base_url.lower():
        return "anthropic"
    return "openai"


def _apply_priority(
    providers: dict[str, LLMProvider],
    priority: list[str],
) -> list[LLMProvider]:
    """Order providers by priority list, appending any unlisted at the end."""
    ordered: list[LLMProvider] = []
    remaining = dict(providers)
    for tag in priority:
        tag_upper = tag.strip().upper()
        if tag_upper in remaining:
            ordered.append(remaining.pop(tag_upper))
    ordered.extend(remaining.values())
    return ordered


def _normalize_openai_response(data: dict, provider: LLMProvider) -> dict | None:
    """Normalize OpenAI chat/completions response → Anthropic format."""
    choices = data.get("choices", [])
    if not choices:
        return None

    msg = choices[0].get("message", {})
    normalized_content: list[dict] = []

    # Thinking / reasoning content (DeepSeek R1, Qwen3)
    reasoning = msg.get("reasoning_content", "")
    if reasoning:
        normalized_content.append({"type": "thinking", "thinking": reasoning})

    # Text content
    raw_text = msg.get("content", "")
    if raw_text:
        normalized_content.append({"type": "text", "text": raw_text})

    # Tool calls
    for tc in msg.get("tool_calls", []):
        func = tc.get("function", {})
        try:
            args = json.loads(func.get("arguments", "{}"))
        except json.JSONDecodeError:
            args = {}
        normalized_content.append({
            "type": "tool_use",
            "id": tc.get("id", f"call_{tc.get('index', 0)}"),
            "name": func.get("name", ""),
            "input": args,
        })

    return {
        "content": normalized_content,
        "model": data.get("model", provider.model),
        "usage": data.get("usage", {}),
        "_provider": provider.tag,
    }
