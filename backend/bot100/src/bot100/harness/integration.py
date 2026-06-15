"""
BOT100 Harness — Integration Factory

Assembles a fully configured HarnessRuntime with:
- Real connectors (Telegram, Feishu, XHS)
- ContextRouter integration
- All harness tools registered with correct permissions
- Multi-provider LLM executor with fallback chain

Usage:
    from bot100.harness.integration import build_runtime
    runtime = build_runtime()
    response = runtime.execute("ticket_001", "scrape_policy", {"url": "..."})
"""
from __future__ import annotations

import logging
import os
import platform
import sys
from typing import Any

from .conversation_store import ConversationStore
from .llm_provider import LLMProviderRegistry
from .models import ToolPermission
from .runtime import HarnessRuntime
from .tools import (
    BOT050_READ_TOOL_CLASSES,
    DRUG_PRICE_TOOL_CLASSES,
    DRUG_PRICE_TOOL_PERMISSIONS,
    BaiduSearchTool,
    BroadcastTool,
    CompactConversationTool,
    EscalateTool,
    KairosDreamTool,
    ParsePdfTool,
    ProspecCreateTool,
    ProspecResumeTool,
    ProspecStatusTool,
    ReadFileTool,
    RunItsTool,
    ScrapePolicyTool,
    ScrapeTool,
    ScrapeWebTool,
    SelfCheckTool,
    ToolConfig,
    WebSearchTool,
)

logger = logging.getLogger("BOT100_Integration")


def _register_bot050_read_tools(runtime: HarnessRuntime, config: ToolConfig) -> None:
    """Register BOT050 read-through tools as auto-approved GET-only actions."""
    for tool_cls in BOT050_READ_TOOL_CLASSES:
        runtime.register_tool(tool_cls(config), ToolPermission("auto"))


def _register_drug_price_tools(runtime: HarnessRuntime, config: ToolConfig) -> None:
    """Register BOT003/BOT002 drug-price tools with read/update permission tiers."""
    for tool_cls in DRUG_PRICE_TOOL_CLASSES:
        permission = DRUG_PRICE_TOOL_PERMISSIONS.get(tool_cls.name, "auto")
        runtime.register_tool(tool_cls(config), ToolPermission(permission))


def _load_dotenv(bot_root: str) -> None:
    """Load .env file if present. Falls back silently if python-dotenv not installed."""
    env_path = os.path.join(bot_root, ".env")
    if not os.path.exists(env_path):
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
        logger.debug(f"Loaded .env from {env_path}")
    except ImportError:
        # Manual fallback: parse KEY=VALUE lines
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip()
                    if key and key not in os.environ:
                        os.environ[key] = value


def _build_provider_registry(bot_root: str = "") -> LLMProviderRegistry:
    """Build the multi-provider LLM registry (llm_config.json → .env fallback)."""
    return LLMProviderRegistry.from_config(bot_root=bot_root)


def build_runtime(
    bot_root: str | None = None,
    api_config_override: dict[str, Any] | None = None,
    provider_registry: LLMProviderRegistry | None = None,
) -> HarnessRuntime:
    """
    Build a fully wired HarnessRuntime.

    1. Load .env
    2. Build multi-provider LLM registry (or use override)
    3. Create connectors
    4. Create tool config
    5. Instantiate all 10 tools
    6. Register with permissions
    7. Return ready-to-use runtime

    Args:
        bot_root: Project root directory (auto-detected if None)
        api_config_override: Legacy single-provider config dict (deprecated)
        provider_registry: Pre-built provider registry (overrides env parsing)
    """
    if bot_root is None:
        # Derive from this file's location: src/bot100/harness/integration.py → BOT100/
        bot_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        )

    # Ensure src/ is importable
    src_dir = os.path.join(bot_root, "src")
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)

    # Load environment
    _load_dotenv(bot_root)

    # Build LLM provider registry
    if provider_registry is None:
        provider_registry = _build_provider_registry(bot_root)

    # Bridge: if legacy api_config_override is provided, use it;
    # otherwise derive from provider registry
    if api_config_override:
        api_config = api_config_override
    else:
        api_config = provider_registry.to_api_config()

    # Tool config — Windows: venv/Scripts/python.exe  |  Unix: venv/bin/python3
    if platform.system() == "Windows":
        _venv_py = os.path.join(bot_root, "venv", "Scripts", "python.exe")
    else:
        _venv_py = os.path.join(bot_root, "venv", "bin", "python3")
    config = ToolConfig(
        bot_root=bot_root,
        data_dir=os.path.join(bot_root, "data"),
        venv_python=_venv_py if os.path.exists(_venv_py) else sys.executable,
    )

    # Real connectors (loaded from env by their own __init__)
    from bot100.connectors import FeishuConnector, OmniNotifier, TelegramConnector, XiaohongshuConnector
    tg = TelegramConnector()
    feishu = FeishuConnector()
    xhs = XiaohongshuConnector()
    notifier = OmniNotifier()

    # Build runtime
    runtime = HarnessRuntime(
        data_dir=config.data_dir,
        api_config=api_config,
        provider_registry=provider_registry,
    )

    # Register tools with permissions from tool_inventory.json
    runtime.register_tool(ScrapeTool(config),                    ToolPermission("notify"))
    runtime.register_tool(ScrapePolicyTool(config),              ToolPermission("notify"))
    runtime.register_tool(ScrapeWebTool(config),                 ToolPermission("notify"))
    runtime.register_tool(ParsePdfTool(config),                  ToolPermission("auto"))
    runtime.register_tool(RunItsTool(config),                    ToolPermission("notify"))
    runtime.register_tool(BroadcastTool(tg, feishu, xhs),       ToolPermission("approve"))
    runtime.register_tool(EscalateTool(notifier),                ToolPermission("approve"))
    runtime.register_tool(SelfCheckTool(config, tg, feishu),     ToolPermission("auto"))
    runtime.register_tool(ReadFileTool(config),                  ToolPermission("auto"))
    runtime.register_tool(ProspecStatusTool(config),             ToolPermission("auto"))
    runtime.register_tool(ProspecCreateTool(config),             ToolPermission("notify"))
    runtime.register_tool(ProspecResumeTool(config),             ToolPermission("auto"))
    runtime.register_tool(KairosDreamTool(config),               ToolPermission("auto"))
    runtime.register_tool(WebSearchTool(),                       ToolPermission("auto"))
    runtime.register_tool(BaiduSearchTool(),                     ToolPermission("auto"))
    _register_bot050_read_tools(runtime, config)
    _register_drug_price_tools(runtime, config)
    # CompactConversation requires conv_store + provider_registry; both
    # available here. Permission "auto" — it's reversible via checkpoints.
    runtime.register_tool(
        CompactConversationTool(
            conv_store=ConversationStore(data_dir=config.data_dir),
            provider_registry=provider_registry,
        ),
        ToolPermission("auto"),
    )

    # Expose connectors and context router on runtime for direct access
    runtime.connectors = {
        "telegram": tg,
        "feishu": feishu,
        "xhs": xhs,
        "notifier": notifier,
    }

    # Provider diagnostics
    provider_info = (
        f"providers={provider_registry.provider_count}, "
        f"primary={provider_registry.primary.tag}/{provider_registry.primary.model}"
        if provider_registry.primary else "providers=0"
    )

    logger.info(
        f"HarnessRuntime assembled: "
        f"{len(runtime.registry)} tools, "
        f"LLM={'ON' if runtime.llm_executor else 'OFF'}, "
        f"{provider_info}, "
        f"TG={'configured' if tg.token else 'no-token'}"
    )

    return runtime


def build_runtime_with_context_router(
    bot_root: str | None = None,
    api_config_override: dict[str, Any] | None = None,
    provider_registry: LLMProviderRegistry | None = None,
) -> HarnessRuntime:
    """
    Same as build_runtime, but also attaches ContextRouter for
    injecting domain context into each execution.

    The returned runtime has a .context_router attribute.
    """
    runtime = build_runtime(bot_root, api_config_override, provider_registry)

    if bot_root is None:
        bot_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        )

    from bot100.context_router import ContextRouter
    runtime.context_router = ContextRouter(bot_root)

    return runtime
