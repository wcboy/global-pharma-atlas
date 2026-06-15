"""
BOT100 MCP Server — Expose all tools + high-level agent as MCP capabilities.

Implements MCP JSON-RPC over stdio transport (no external dependencies).
Any MCP client (Antigravity, Claude Code, Cursor) can connect and invoke
BOT100's registered research tools + 9 agent-level tools directly.

Protocol: MCP 2024-11-05 (JSON-RPC 2.0 over stdio)
Transport: stdin/stdout (line-delimited JSON)

High-level tools (agent-layer):
  - bot100_agent_query: Delegate LLM reasoning to BOT100 (multi-turn tool_use)
  - bot100_read_context: Read BOT100's domain memory and context
  - bot100_write_context: Write shared context for cross-system collaboration
  - bot100_submit_task: Submit async task to background worker
  - bot100_task_status: Poll task progress/result
  - bot100_task_cancel: Cancel a pending task
  - bot100_list_tasks: List tasks by status
  - bot100_run_recipe: Execute YAML workflow pipeline
  - bot100_list_recipes: List available recipe workflows

Usage:
    # As a subprocess (Antigravity / Claude Code / IDE integration):
    python run_mcp.py

    # In mcp_config.json:
    { "mcpServers": { "bot100": { "command": "python", "args": ["run_mcp.py"] } } }

Reference: https://spec.modelcontextprotocol.io/specification/2024-11-05/
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("BOT100_MCP")

# MCP protocol version
MCP_PROTOCOL_VERSION = "2024-11-05"

# JSON-RPC error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

# Security: allowed read paths (relative to bot_root)
_SAFE_READ_PREFIXES = ("memory/", "data/", ".agents/skills/", ".swarm/", "IDENTITY.md", "SOUL.md", "TOOLS.md", "USAGE.md")
# Security: allowed write path
_SAFE_WRITE_PREFIX = ("data/shared_context/", ".swarm/")


# ---------------------------------------------------------------------------
#  JSON Schema conversion (BaseTool → MCP tool definition)
# ---------------------------------------------------------------------------

def _tool_to_mcp_schema(tool) -> dict[str, Any]:
    """Convert a BaseTool's input_schema to standard JSON Schema for MCP."""
    raw = getattr(tool, "input_schema", {})
    properties = {}
    required = []
    for name, defn in raw.items():
        clean = {k: v for k, v in defn.items() if k not in ("required", "default")}
        properties[name] = clean
        if defn.get("required"):
            required.append(name)

    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


# ---------------------------------------------------------------------------
#  High-level agent tool definitions (for MCP tools/list)
# ---------------------------------------------------------------------------

_AGENT_TOOLS = [
    {
        "name": "bot100_agent_query",
        "description": (
            "Delegate a research task to BOT100's built-in LLM (MiniMax M2.7) "
            "for multi-turn reasoning with tool_use. BOT100 will autonomously "
            "decide which of its research tools to invoke, chain them, and "
            "return a synthesized answer. Use this for complex research queries "
            "that require domain knowledge injection and multi-step reasoning. "
            "Context hint controls which domain knowledge is injected: "
            "'its' for ITS analysis, 'policy' for policy scraping, "
            "'prospec' for ProSpec research, 'general' for no specific domain.\n\n"
            "NEW: IntentRouter integration - If the query matches a registered Expert "
            "(IEVBP, HE_EVAL, SIMULATION, etc.), returns expert_id and pre_create info "
            "instead of executing the query directly. Set skip_intent_router=true to bypass."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The research question or task to delegate to BOT100's LLM"
                },
                "context_hint": {
                    "type": "string",
                    "enum": ["its", "policy", "prospec", "general"],
                    "description": "Domain context to inject. Default: general"
                },
                "max_tokens": {
                    "type": "integer",
                    "description": "Max tokens for LLM response. Default: 4096"
                },
                "skip_intent_router": {
                    "type": "boolean",
                    "description": "Skip IntentRouter Expert matching and go directly to LLM. Default: false"
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "bot100_read_context",
        "description": (
            "Read BOT100's domain memory, context files, or shared state. "
            "Provide either a context_id to load a pre-defined context bundle "
            "(its_ctx, scraping_ctx, prospec_ctx, research_ctx, broadcast_ctx) "
            "or a file_path relative to BOT100 root to read a specific file. "
            "Restricted to safe paths: memory/, data/, .agents/skills/, .swarm/"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "context_id": {
                    "type": "string",
                    "description": "Pre-defined context bundle ID from context_manifest.json"
                },
                "file_path": {
                    "type": "string",
                    "description": "Relative path to a file within BOT100 (e.g. memory/INDEX.md)"
                },
            },
        },
    },
    {
        "name": "bot100_rewind_conversation",
        "description": (
            "Roll a BOT100 chat conversation back to a specific message-row "
            "boundary, optionally appending an edited user message. The "
            "operation is reversible — a 'pre_rewind' checkpoint is saved "
            "before truncation and returned as ckpt_id. This MCP path does "
            "NOT trigger LLM regeneration (JSON-RPC is request/response, "
            "not streaming); call the HTTP /conv/{cid}/chat endpoint or "
            "bot100_agent_query afterwards if a fresh assistant reply is "
            "needed. keep_count is in messages.jsonl row units (e.g. one user "
            "+ one assistant + one tool_result row = 3 rows), not UI turns."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "conv_id": {
                    "type": "string",
                    "description": "16-hex conversation id (from bot100_read_context or HTTP /conv listing)",
                },
                "keep_count": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Number of leading rows to retain. 0 wipes all messages.",
                },
                "edited_user_content": {
                    "type": "string",
                    "description": "If set, appended as a new user message after truncation",
                },
            },
            "required": ["conv_id", "keep_count"],
        },
    },
    {
        "name": "bot100_write_context",
        "description": (
            "Write shared context for cross-system collaboration between "
            "Antigravity and BOT100. Content is persisted to .swarm/ or "
            "data/shared_context/. Both systems can read/write this area. "
            "Use for task plans, analysis results, handshake logs, etc."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "description": "Context key (becomes filename: .swarm/{key}.md or data/shared_context/{key}.md)"
                },
                "content": {
                    "type": "string",
                    "description": "Content to write (Markdown format recommended)"
                },
                "target": {
                    "type": "string",
                    "enum": ["swarm", "shared_context"],
                    "description": "Target directory. 'swarm' for .swarm/, 'shared_context' for data/shared_context/. Default: swarm"
                },
            },
            "required": ["key", "content"],
        },
    },
]

# v4.1: Async task management + recipe orchestration tools
_TASK_TOOLS = [
    {
        "name": "bot100_submit_task",
        "description": (
            "Submit an asynchronous task to BOT100's background worker. "
            "Returns immediately with a task_id. Use bot100_task_status to "
            "poll for progress and results. Tasks are executed through the "
            "HarnessRuntime with full tool access and context injection."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": (
                        "The action to execute (e.g. 'scrape_policy', "
                        "'run_its_analysis', 'agent_query', 'self_check')"
                    ),
                },
                "params": {
                    "type": "object",
                    "description": "Action-specific parameters (e.g. {url: '...'} for scrape_policy)",
                },
                "priority": {
                    "type": "integer",
                    "description": "Task priority 1-10 (higher = sooner). Default: 5",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "bot100_task_status",
        "description": (
            "Check the status and progress of a previously submitted task. "
            "Returns status (pending/running/done/failed/cancelled), progress "
            "percentage, current step, and output when completed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "The task_id returned by bot100_submit_task",
                },
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "bot100_task_cancel",
        "description": (
            "Cancel a pending task. Only tasks in 'pending' status can be "
            "cancelled. Running tasks will complete normally."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "The task_id to cancel",
                },
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "bot100_list_tasks",
        "description": (
            "List tasks submitted through MCP, optionally filtered by status. "
            "Returns task summaries including id, action, status, and timestamps."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["pending", "running", "done", "failed", "cancelled", ""],
                    "description": "Filter by status. Empty string for all statuses.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results to return. Default: 20",
                },
            },
        },
    },
    {
        "name": "bot100_run_recipe",
        "description": (
            "Execute a YAML-defined multi-step research workflow (recipe). "
            "Recipes chain multiple actions with dependency ordering, failure "
            "policies, and variable substitution. Use bot100_list_recipes to "
            "see available recipes and their required variables."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "recipe_name": {
                    "type": "string",
                    "description": "Name of the recipe (e.g. 'deep_research', 'policy_monitor')",
                },
                "variables": {
                    "type": "object",
                    "description": "Variables to inject into the recipe template (e.g. {url: '...'})",
                },
            },
            "required": ["recipe_name"],
        },
    },
    {
        "name": "bot100_list_recipes",
        "description": (
            "List all available YAML recipe workflows with their descriptions, "
            "step counts, and required/optional variables."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


# ---------------------------------------------------------------------------
#  MCP Server
# ---------------------------------------------------------------------------

class MCPServer:
    """
    MCP server implementing handshake + tools + resources capabilities.

    Exposes BOT100's registered research tools + 3 agent-level tools.
    Supports resources/list and resources/read for domain knowledge access.

    Lifecycle (stdio transport):
        Client → initialize (with capabilities)
        Server ← initialize result (with server capabilities)
        Client → initialized (notification)
        Client → tools/list
        Server ← tool definitions
        Client → tools/call
        Server ← tool result
        ...
    """

    def __init__(self, runtime=None, bot_root: str = "", graceful_init: bool = True):
        self._runtime = runtime
        self._bot_root = bot_root
        self._intent_router = None  # Lazy-loaded IntentRouter
        self._initialized = False
        self._running = True
        self._graceful_init = graceful_init

        # Thread safety for stdout (MCP notifications from worker threads)
        self._stdout_lock = threading.Lock()

        # Async task management infrastructure (lazy-initialized)
        self._queue = None       # EventQueue instance
        self._worker = None      # MCPWorker instance
        self._telemetry = None   # RuntimeTelemetry instance
        self._recipe_engine = None  # RecipeEngine instance
        self._conv_store = None  # ConversationStore (lazy-initialized)

        # Method dispatch table
        self._handlers = {
            "initialize": self._handle_initialize,
            "initialized": self._handle_initialized,
            "ping": self._handle_ping,
            "tools/list": self._handle_tools_list,
            "tools/call": self._handle_tools_call,
            "resources/list": self._handle_resources_list,
            "resources/read": self._handle_resources_read,
            "prompts/list": self._handle_prompts_list,
        }

    def _ensure_runtime(self):
        """Lazy-build HarnessRuntime + async infrastructure on first use."""
        if self._runtime is not None:
            return

        sys.path.insert(0, os.path.join(self._bot_root, "src"))

        from bot100.harness.integration import build_runtime_with_context_router

        try:
            self._runtime = build_runtime_with_context_router(bot_root=self._bot_root)
            logger.info(
                f"MCP Runtime ready: {len(self._runtime.registry)} tools, "
                f"LLM={'ON' if self._runtime.llm_executor else 'OFF'}"
            )
        except Exception as e:
            if self._graceful_init:
                logger.warning(f"Runtime init with context router failed, falling back: {e}")
                try:
                    from bot100.harness.integration import build_runtime

                    self._runtime = build_runtime(bot_root=self._bot_root)
                    logger.info(
                        f"MCP Runtime ready (no context router): {len(self._runtime.registry)} tools"
                    )
                except Exception as e2:
                    logger.error(f"Runtime init completely failed: {e2}")
                    raise
            else:
                raise

        self._init_async_infra()

    def _get_intent_router(self):
        """Lazy-load IntentRouter for natural language Expert matching."""
        if self._intent_router is not None:
            return self._intent_router

        try:
            sys.path.insert(0, os.path.join(self._bot_root, "src"))
            from bot100.intent_router import IntentRouter

            self._intent_router = IntentRouter(bot_root=self._bot_root)
            return self._intent_router
        except Exception as e:
            logger.warning(f"Failed to load IntentRouter: {e}")
            return None

    def _init_async_infra(self) -> None:
        """
        Initialize EventQueue, MCPWorker, RuntimeTelemetry, and RecipeEngine.
        Called once after runtime is ready. All components are optional —
        failures here degrade gracefully (tools return error messages).
        """
        # 1. EventQueue
        try:
            from bot100.event_queue import EventQueue
            queue_path = os.path.join(self._bot_root, "data", "mcp_queue.db")
            os.makedirs(os.path.dirname(queue_path), exist_ok=True)
            self._queue = EventQueue(queue_path)
            logger.info(f"MCP EventQueue ready: {queue_path}")
        except Exception as e:
            logger.warning(f"EventQueue init failed (async tasks disabled): {e}")
            return  # Can't proceed without queue

        # 2. RuntimeTelemetry
        try:
            from bot100.runtime_telemetry import RuntimeTelemetry
            self._telemetry = RuntimeTelemetry(
                runtime=self._runtime,
                event_queue=self._queue,
                bot_root=self._bot_root,
            )
            logger.info("RuntimeTelemetry ready")
        except Exception as e:
            logger.warning(f"RuntimeTelemetry init failed: {e}")

        # 3. MCPWorker
        try:
            from bot100.mcp_worker import MCPWorker
            worker_threads = int(os.environ.get("MCP_WORKER_THREADS", "2"))
            worker_threads = min(max(worker_threads, 1), 4)  # Clamp [1, 4]
            sse_port = int(os.environ.get("MCP_SSE_PORT", "8765"))
            enable_sse = os.environ.get("MCP_SSE_ENABLED", "true").lower() != "false"

            self._worker = MCPWorker(
                event_queue=self._queue,
                runtime=self._runtime,
                notify_callback=self._send_notification,
                max_workers=worker_threads,
                sse_port=sse_port,
                enable_sse=enable_sse,
            )
            self._worker.start()
            logger.info(
                f"MCPWorker started: threads={worker_threads}, "
                f"sse={'ON' if enable_sse else 'OFF'}"
            )
        except Exception as e:
            logger.warning(f"MCPWorker init failed (async tasks degraded): {e}")

        # 4. RecipeEngine
        try:
            from bot100.recipe_engine import RecipeEngine
            recipes_dir = os.path.join(self._bot_root, "recipes")
            self._recipe_engine = RecipeEngine(
                event_queue=self._queue,
                recipes_dir=recipes_dir,
                notify_callback=self._send_notification,
            )
            recipe_count = len(self._recipe_engine.list_recipes())
            logger.info(f"RecipeEngine ready: {recipe_count} recipe(s) loaded")
        except Exception as e:
            logger.warning(f"RecipeEngine init failed: {e}")

    def _send_notification(self, method: str, params: dict[str, Any]) -> None:
        """
        Send a JSON-RPC notification to stdout (thread-safe).

        Used by MCPWorker and RecipeEngine to push real-time progress
        updates to the MCP client. Notifications have no 'id' field
        per JSON-RPC spec — they are fire-and-forget.
        """
        msg = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        try:
            with self._stdout_lock:
                sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        except Exception as e:
            logger.debug(f"Notification write failed: {e}")

    def _ensure_swarm_dir(self):
        """Ensure .swarm/ directory exists."""
        swarm_dir = os.path.join(self._bot_root, ".swarm")
        os.makedirs(swarm_dir, exist_ok=True)
        return swarm_dir

    def _ensure_shared_context_dir(self):
        """Ensure data/shared_context/ directory exists."""
        sc_dir = os.path.join(self._bot_root, "data", "shared_context")
        os.makedirs(sc_dir, exist_ok=True)
        return sc_dir

    # ------------------------------------------------------------------
    #  Transport: stdio (line-delimited JSON-RPC)
    # ------------------------------------------------------------------

    def run_stdio(self) -> None:
        """
        Main loop: read JSON-RPC requests from stdin, write responses to stdout.
        """
        logger.info("BOT100 MCP Server starting (stdio transport)...")

        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue

            try:
                request = json.loads(line)
            except json.JSONDecodeError as e:
                self._write_response(self._error_response(
                    None, PARSE_ERROR, f"Parse error: {e}"
                ))
                continue

            response = self._dispatch(request)
            if response is not None:
                self._write_response(response)

        logger.info("MCP Server: stdin closed, shutting down.")

    def _write_response(self, response: dict[str, Any]) -> None:
        """Write a JSON-RPC response to stdout (thread-safe)."""
        out = json.dumps(response, ensure_ascii=False)
        with self._stdout_lock:
            sys.stdout.write(out + "\n")
            sys.stdout.flush()

    # ------------------------------------------------------------------
    #  Dispatch
    # ------------------------------------------------------------------

    def _dispatch(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Route a JSON-RPC request to the appropriate handler."""
        method = request.get("method", "")
        params = request.get("params", {})
        req_id = request.get("id")  # None for notifications

        handler = self._handlers.get(method)
        if handler is None:
            if req_id is not None:
                return self._error_response(req_id, METHOD_NOT_FOUND, f"Unknown method: {method}")
            return None  # Ignore unknown notifications

        try:
            result = handler(params)
            if req_id is not None:
                return {"jsonrpc": "2.0", "id": req_id, "result": result}
            return None  # Notifications don't get responses
        except Exception as e:
            logger.error(f"Handler error for {method}: {e}", exc_info=True)
            if req_id is not None:
                return self._error_response(req_id, INTERNAL_ERROR, str(e))
            return None

    @staticmethod
    def _error_response(req_id, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }

    # ------------------------------------------------------------------
    #  MCP Handlers
    # ------------------------------------------------------------------

    def _handle_initialize(self, params: dict) -> dict:
        """MCP initialize handshake."""
        client_info = params.get("clientInfo", {})
        logger.info(
            f"MCP initialize from {client_info.get('name', 'unknown')} "
            f"v{client_info.get('version', '?')}"
        )

        # Build runtime now (before first tool call)
        self._ensure_runtime()

        return {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {
                "tools": {},
                "resources": {},
            },
            "serverInfo": {
                "name": "BOT100",
                "version": "4.1.0",
            },
        }

    def _handle_initialized(self, params: dict) -> None:
        """MCP initialized notification — client confirms handshake."""
        self._initialized = True
        logger.info("MCP session initialized successfully")

        # Log handshake to .swarm/
        self._log_handshake("initialized")
        return None

    def _handle_ping(self, params: dict) -> dict:
        return {}

    def _handle_tools_list(self, params: dict) -> dict:
        """Return all registered tools + agent-level tools as MCP tool definitions."""
        self._ensure_runtime()
        tools = []

        # 1. Registered BaseTool instances (research tools from HarnessRuntime)
        for schema in self._runtime.registry.get_all_schemas():
            tools.append({
                "name": schema["name"],
                "description": schema["description"],
                "inputSchema": _tool_to_mcp_schema(
                    self._runtime.registry.get(schema["name"])
                ),
            })

        # 2. Agent-level tools (3 high-level tools)
        tools.extend(_AGENT_TOOLS)

        # 3. Async task management + recipe tools (6 tools)
        tools.extend(_TASK_TOOLS)

        return {"tools": tools}

    def _handle_tools_call(self, params: dict) -> dict:
        """Execute a tool and return the result."""
        self._ensure_runtime()

        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})

        if not tool_name:
            raise ValueError("Missing 'name' in tools/call params")

        # Route: agent-level tools
        if tool_name == "bot100_agent_query":
            return self._exec_agent_query(arguments)
        elif tool_name == "bot100_read_context":
            return self._exec_read_context(arguments)
        elif tool_name == "bot100_write_context":
            return self._exec_write_context(arguments)
        elif tool_name == "bot100_rewind_conversation":
            return self._exec_rewind_conversation(arguments)

        # Route: async task management tools
        elif tool_name == "bot100_submit_task":
            return self._exec_submit_task(arguments)
        elif tool_name == "bot100_task_status":
            return self._exec_task_status(arguments)
        elif tool_name == "bot100_task_cancel":
            return self._exec_task_cancel(arguments)
        elif tool_name == "bot100_list_tasks":
            return self._exec_list_tasks(arguments)

        # Route: recipe tools
        elif tool_name == "bot100_run_recipe":
            return self._exec_run_recipe(arguments)
        elif tool_name == "bot100_list_recipes":
            return self._exec_list_recipes(arguments)

        # Route: registered BaseTool tools
        tool = self._runtime.registry.get(tool_name)
        if tool is None:
            return {
                "content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}],
                "isError": True,
            }

        # Check permission
        perm = self._runtime.registry.get_permission(tool_name)
        if perm.level == "approve":
            return {
                "content": [{
                    "type": "text",
                    "text": (
                        f"Tool '{tool_name}' requires approval. "
                        "This tool sends data to external channels and "
                        "should be invoked with user confirmation."
                    ),
                }],
                "isError": True,
            }

        # Build context for the tool
        context = {"ticket_id": f"mcp_{tool_name}", "source": "mcp"}

        # Resolve domain context if available
        if hasattr(self._runtime, "context_router") and self._runtime.context_router:
            try:
                ctx = self._runtime.context_router.resolve(tool_name, arguments)
                context["injected_context"] = ctx["payload"]
                context["context_trace"] = ctx["trace"]
            except Exception as e:
                logger.warning(f"Context router failed for {tool_name}: {e}")

        logger.info(f"MCP tools/call: {tool_name}({json.dumps(arguments, ensure_ascii=False)[:200]})")

        try:
            result = tool.execute(arguments, context)
        except Exception as e:
            logger.error(f"MCP tool execution failed: {e}", exc_info=True)
            return {
                "content": [{"type": "text", "text": f"Execution error: {e}"}],
                "isError": True,
            }

        # Format result as MCP content blocks
        if result.status == "success":
            text = json.dumps(result.output, ensure_ascii=False, indent=2)
            return {
                "content": [{"type": "text", "text": text}],
            }
        else:
            return {
                "content": [{"type": "text", "text": f"[{result.status}] {result.error or 'Unknown error'}"}],
                "isError": result.status == "failed",
            }

    # ------------------------------------------------------------------
    #  Agent-Level Tool Implementations
    # ------------------------------------------------------------------

    def _exec_agent_query(self, args: dict) -> dict:
        """
        Delegate a research task to BOT100's LLM with multi-turn tool_use.

        The LLM autonomously chains tools (scrape, parse, ITS, read_file, etc.)
        and returns a synthesized answer.

        Enhanced with IntentRouter: If query matches an Expert, returns
        expert_id and pre_create info for the caller to decide next steps.
        """
        query = args.get("query", "")
        context_hint = args.get("context_hint", "general")
        max_tokens = args.get("max_tokens", 4096)
        skip_intent_router = args.get("skip_intent_router", False)

        if not query:
            return {
                "content": [{"type": "text", "text": "Error: 'query' is required"}],
                "isError": True,
            }

        # Step 1: Try IntentRouter for Expert matching (unless skipped)
        if not skip_intent_router and self._get_intent_router():
            intent_match = self._intent_router.match(query)

            if intent_match.expert_id != "UNKNOWN":
                # Matched an Expert - return this info for caller to decide
                logger.info(
                    f"IntentRouter matched Expert: {intent_match.expert_id} "
                    f"(confidence: {intent_match.confidence:.2f})"
                )

                return {
                    "content": [{
                        "type": "text",
                        "text": json.dumps({
                            "intent_match": {
                                "expert_id": intent_match.expert_id,
                                "confidence": intent_match.confidence,
                                "matched_keywords": intent_match.matched_keywords,
                                "requires_pre_create": intent_match.requires_pre_create,
                                "pre_create_config": intent_match.pre_create_config,
                                "expert_description": intent_match.expert_description,
                                "is_explicit": intent_match.is_explicit,
                            },
                            "message": (
                                f"已识别研究需求：{intent_match.expert_id}\n"
                                f"描述：{intent_match.expert_description}\n"
                                f"置信度：{intent_match.confidence:.0%}\n"
                                f"需要预对话：{'是' if intent_match.requires_pre_create else '否'}"
                            ),
                            "next_step": (
                                "pre_create_dialogue" if intent_match.requires_pre_create
                                else "prospec_create"
                            ),
                        }, ensure_ascii=False, indent=2)
                    }],
                }

        # Step 2: Proceed with LLM-based agent query
        if not self._runtime.llm_executor:
            return {
                "content": [{"type": "text", "text": (
                    "BOT100 LLM executor is not configured. "
                    "Check ACTIVE_LLM_PROVIDER and API keys in .env"
                )}],
                "isError": True,
            }

        # Map context_hint to context_router action for domain injection
        _hint_to_action = {
            "its": "run_its_analysis",
            "policy": "scrape_policy",
            "prospec": "prospec_status",
            "general": None,
        }
        inject_action = _hint_to_action.get(context_hint)

        injected_context = ""
        context_trace = []

        if inject_action and hasattr(self._runtime, "context_router") and self._runtime.context_router:
            try:
                ctx = self._runtime.context_router.resolve(inject_action)
                injected_context = ctx.get("payload", "")
                context_trace = ctx.get("trace", [])
                logger.info(f"Agent query: injected context for '{context_hint}' ({len(injected_context)} chars)")
            except Exception as e:
                logger.warning(f"Context injection failed for hint '{context_hint}': {e}")

        # Execute via HarnessRuntime's streaming agentic loop
        ticket_id = f"mcp_agent_{int(time.time())}"

        try:
            # Use the runtime.execute method which handles the full agentic loop
            response = self._runtime.execute(
                ticket_id=ticket_id,
                action="agent_query",
                payload={"query": query, "max_tokens": max_tokens},
                injected_context=injected_context,
                context_trace=context_trace,
            )

            # Format response
            parts = []

            # Collect text outputs from tool results
            for r in response.results:
                if r.status == "success" and r.output:
                    parts.append(f"[{r.tool_name}] {json.dumps(r.output, ensure_ascii=False)[:2000]}")
                elif r.status == "failed":
                    parts.append(f"[{r.tool_name}] ERROR: {r.error}")

            # Build summary
            summary = {
                "status": response.final_status,
                "executor": response.executor_used,
                "session_id": response.session_id,
                "tool_calls": len(response.results),
                "results": parts,
            }

            return {
                "content": [{"type": "text", "text": json.dumps(summary, ensure_ascii=False, indent=2)}],
            }

        except Exception as e:
            logger.error(f"Agent query failed: {e}", exc_info=True)
            return {
                "content": [{"type": "text", "text": f"Agent query error: {e}"}],
                "isError": True,
            }

    def _exec_read_context(self, args: dict) -> dict:
        """Read domain context by context_id or file_path."""
        context_id = args.get("context_id", "")
        file_path = args.get("file_path", "")

        if not context_id and not file_path:
            return {
                "content": [{"type": "text", "text": "Error: provide either 'context_id' or 'file_path'"}],
                "isError": True,
            }

        # Path: context_id → use ContextRouter
        if context_id:
            if not hasattr(self._runtime, "context_router") or not self._runtime.context_router:
                return {
                    "content": [{"type": "text", "text": "Context router not available"}],
                    "isError": True,
                }

            try:
                # Map context_id to trigger action
                _id_to_action = {
                    "its_ctx": "run_its_analysis",
                    "scraping_ctx": "scrape_policy",
                    "prospec_ctx": "prospec_status",
                    "research_ctx": "deep_research",
                    "broadcast_ctx": "broadcast_findings",
                    "core_ctx": None,  # Always-loaded core context
                }
                action = _id_to_action.get(context_id)

                if action:
                    ctx = self._runtime.context_router.resolve(action)
                    return {
                        "content": [{
                            "type": "text",
                            "text": json.dumps({
                                "context_id": context_id,
                                "trace": ctx.get("trace", []),
                                "payload_length": len(ctx.get("payload", "")),
                                "payload": ctx.get("payload", "")[:8000],
                            }, ensure_ascii=False, indent=2),
                        }],
                    }
                else:
                    # Core context: read identity files
                    parts = []
                    for fname in ("IDENTITY.md", "SOUL.md", "TOOLS.md"):
                        fpath = os.path.join(self._bot_root, fname)
                        if os.path.exists(fpath):
                            with open(fpath, encoding="utf-8") as f:
                                parts.append(f"--- {fname} ---\n{f.read()}")
                    return {
                        "content": [{"type": "text", "text": "\n\n".join(parts)}],
                    }

            except Exception as e:
                return {
                    "content": [{"type": "text", "text": f"Context read error: {e}"}],
                    "isError": True,
                }

        # Path: file_path → direct file read with security check
        if file_path:
            # Normalize and validate path
            clean_path = file_path.lstrip("/").lstrip("\\")

            if not any(clean_path.startswith(prefix) or clean_path == prefix.rstrip("/")
                       for prefix in _SAFE_READ_PREFIXES):
                return {
                    "content": [{"type": "text", "text": (
                        f"Access denied: '{file_path}' is outside allowed paths. "
                        f"Allowed: {', '.join(_SAFE_READ_PREFIXES)}"
                    )}],
                    "isError": True,
                }

            full_path = os.path.join(self._bot_root, clean_path)

            # Prevent directory traversal
            real_path = os.path.realpath(full_path)
            real_root = os.path.realpath(self._bot_root)
            if not real_path.startswith(real_root):
                return {
                    "content": [{"type": "text", "text": "Access denied: path traversal detected"}],
                    "isError": True,
                }

            if not os.path.exists(full_path):
                return {
                    "content": [{"type": "text", "text": f"File not found: {file_path}"}],
                    "isError": True,
                }

            if os.path.isdir(full_path):
                # List directory contents
                entries = []
                for item in sorted(os.listdir(full_path)):
                    if item.startswith("."):
                        continue
                    item_path = os.path.join(full_path, item)
                    is_dir = os.path.isdir(item_path)
                    size = os.path.getsize(item_path) if not is_dir else 0
                    entries.append({
                        "name": item,
                        "type": "directory" if is_dir else "file",
                        "size": size,
                    })
                return {
                    "content": [{"type": "text", "text": json.dumps({
                        "path": file_path,
                        "entries": entries,
                    }, ensure_ascii=False, indent=2)}],
                }

            try:
                with open(full_path, encoding="utf-8") as f:
                    content = f.read()

                # Truncate extremely large files
                if len(content) > 50000:
                    content = content[:50000] + f"\n\n[TRUNCATED — file is {len(content)} chars total]"

                return {
                    "content": [{"type": "text", "text": content}],
                }
            except Exception as e:
                return {
                    "content": [{"type": "text", "text": f"Read error: {e}"}],
                    "isError": True,
                }

        return {"content": [{"type": "text", "text": "No operation performed"}], "isError": True}

    def _exec_write_context(self, args: dict) -> dict:
        """Write shared context to .swarm/ or data/shared_context/."""
        key = args.get("key", "")
        content = args.get("content", "")
        target = args.get("target", "swarm")

        if not key or not content:
            return {
                "content": [{"type": "text", "text": "Error: 'key' and 'content' are required"}],
                "isError": True,
            }

        # Sanitize key (prevent path traversal)
        safe_key = key.replace("/", "_").replace("\\", "_").replace("..", "").strip("._")
        if not safe_key:
            return {
                "content": [{"type": "text", "text": "Error: invalid key after sanitization"}],
                "isError": True,
            }

        # Determine target directory
        if target == "shared_context":
            target_dir = self._ensure_shared_context_dir()
        else:
            target_dir = self._ensure_swarm_dir()

        # Add .md extension if not present
        filename = safe_key if safe_key.endswith((".md", ".json", ".txt")) else f"{safe_key}.md"
        file_path = os.path.join(target_dir, filename)

        # Write with timestamp header
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        header = f"<!-- Last updated: {now} by MCP client -->\n\n"

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(header + content)

            rel_path = os.path.relpath(file_path, self._bot_root)
            return {
                "content": [{"type": "text", "text": json.dumps({
                    "status": "written",
                    "path": rel_path,
                    "size": len(content),
                    "timestamp": now,
                }, ensure_ascii=False, indent=2)}],
            }
        except Exception as e:
            return {
                "content": [{"type": "text", "text": f"Write error: {e}"}],
                "isError": True,
            }

    # ------------------------------------------------------------------
    #  Conversation rewind (reuses the chat_server ConversationStore on disk)
    # ------------------------------------------------------------------

    def _ensure_conv_store(self):
        """Lazy-build a ConversationStore rooted at BOT100_HOME/data."""
        if self._conv_store is not None:
            return
        sys.path.insert(0, os.path.join(self._bot_root, "src"))
        from bot100.harness.conversation_store import ConversationStore

        data_dir = os.path.join(self._bot_root, "data")
        os.makedirs(data_dir, exist_ok=True)
        self._conv_store = ConversationStore(data_dir)

    def _exec_rewind_conversation(self, args: dict) -> dict:
        """Truncate a conversation to keep_count rows, optionally append edited
        user message. Returns ckpt_id (the pre_rewind checkpoint) + new state.

        Does NOT regenerate via the LLM — MCP is request/response, not
        streaming. Callers wanting a fresh assistant reply should follow up
        with bot100_agent_query or POST the HTTP /chat endpoint.
        """
        conv_id = (args.get("conv_id") or "").strip()
        keep_count = args.get("keep_count")
        edited = args.get("edited_user_content")

        if not conv_id:
            return self._text_error("conv_id is required")
        if not isinstance(keep_count, int) or keep_count < 0:
            return self._text_error("keep_count must be a non-negative integer")

        try:
            self._ensure_conv_store()
        except Exception as e:
            logger.exception("Failed to init ConversationStore for rewind")
            return self._text_error(f"ConversationStore init failed: {e}")

        store = self._conv_store
        meta = store.get_meta(conv_id)
        if meta is None:
            return self._text_error(f"Conversation {conv_id} not found")

        try:
            ckpt_id = store.truncate_messages(conv_id, keep_count)
        except ValueError as e:
            return self._text_error(str(e))
        except Exception as e:
            logger.exception("truncate_messages failed for conv=%s", conv_id)
            return self._text_error(f"Truncate failed: {e}")

        appended = False
        if isinstance(edited, str) and edited:
            try:
                store.append_message(conv_id, {"role": "user", "content": edited})
                appended = True
            except Exception as e:
                logger.exception("Append edited message failed for conv=%s", conv_id)
                return self._text_error(f"Append failed: {e}")

        new_meta = store.get_meta(conv_id)
        return self._text_result({
            "ok": True,
            "conv_id": conv_id,
            "ckpt_id": ckpt_id,
            "kept": keep_count,
            "appended_user_message": appended,
            "message_count": new_meta.message_count if new_meta else keep_count,
        })

    # ------------------------------------------------------------------
    #  Async Task Management Implementations
    # ------------------------------------------------------------------

    def _exec_submit_task(self, args: dict) -> dict:
        """Submit an async task to the background worker queue."""
        if not self._queue:
            return self._text_error("Async task infrastructure not available")

        action = args.get("action", "")
        params = args.get("params", {})
        priority = args.get("priority", 5)

        if not action:
            return self._text_error("'action' is required")

        try:
            task_id = self._queue.enqueue(
                action=action,
                params=params,
                target_bot="MCP",
                priority=min(max(int(priority), 1), 10),
            )
            return self._text_result({
                "task_id": task_id,
                "status": "submitted",
                "action": action,
                "message": (
                    f"Task submitted. Poll with bot100_task_status(task_id='{task_id}') "
                    "to track progress."
                ),
            })
        except Exception as e:
            return self._text_error(f"Submit failed: {e}")

    def _exec_task_status(self, args: dict) -> dict:
        """Check status/progress of a submitted task."""
        if not self._queue:
            return self._text_error("Async task infrastructure not available")

        task_id = args.get("task_id", "")
        if not task_id:
            return self._text_error("'task_id' is required")

        try:
            result = self._queue.get_result(task_id)
            if result is None:
                return self._text_error(f"Task not found: {task_id}")

            # Clean up internal fields for client consumption
            status_info = {
                "task_id": result.get("id"),
                "action": result.get("action"),
                "status": result.get("status"),
                "priority": result.get("priority"),
                "created_at": result.get("created_at"),
                "completed_at": result.get("completed_at"),
                "progress": result.get("progress", {}),
            }

            # Include output only for completed tasks
            if result.get("status") == "done":
                output = result.get("output", {})
                # Truncate large outputs
                output_str = json.dumps(output, ensure_ascii=False)
                if len(output_str) > 5000:
                    status_info["output_preview"] = output_str[:5000] + "...[truncated]"
                    status_info["output_size"] = len(output_str)
                else:
                    status_info["output"] = output
            elif result.get("status") == "failed":
                status_info["error"] = result.get("error", "Unknown error")

            return self._text_result(status_info)
        except Exception as e:
            return self._text_error(f"Status check failed: {e}")

    def _exec_task_cancel(self, args: dict) -> dict:
        """Cancel a pending task."""
        if not self._queue:
            return self._text_error("Async task infrastructure not available")

        task_id = args.get("task_id", "")
        if not task_id:
            return self._text_error("'task_id' is required")

        try:
            cancelled = self._queue.cancel(task_id)
            return self._text_result({
                "task_id": task_id,
                "cancelled": cancelled,
                "message": (
                    f"Task {task_id} cancelled." if cancelled
                    else f"Task {task_id} could not be cancelled (not in 'pending' status)."
                ),
            })
        except Exception as e:
            return self._text_error(f"Cancel failed: {e}")

    def _exec_list_tasks(self, args: dict) -> dict:
        """List MCP-submitted tasks."""
        if not self._queue:
            return self._text_error("Async task infrastructure not available")

        status = args.get("status", "")
        limit = args.get("limit", 20)

        try:
            tasks = self._queue.list_by_status(
                status=status,
                target_bot="MCP",
                limit=min(int(limit), 50),
            )
            summaries = []
            for t in tasks:
                summaries.append({
                    "task_id": t["id"],
                    "action": t["action"],
                    "status": t["status"],
                    "priority": t.get("priority"),
                    "created_at": t.get("created_at"),
                    "completed_at": t.get("completed_at"),
                    "progress": t.get("progress", {}),
                })
            return self._text_result({
                "count": len(summaries),
                "filter": status or "all",
                "tasks": summaries,
            })
        except Exception as e:
            return self._text_error(f"List failed: {e}")

    def _exec_run_recipe(self, args: dict) -> dict:
        """Execute a YAML recipe workflow."""
        if not self._recipe_engine:
            return self._text_error("Recipe engine not available")

        recipe_name = args.get("recipe_name", "")
        variables = args.get("variables", {})

        if not recipe_name:
            return self._text_error("'recipe_name' is required")

        try:
            run_id = self._recipe_engine.execute(
                recipe_name=recipe_name,
                variables=variables,
            )
            return self._text_result({
                "run_id": run_id,
                "recipe": recipe_name,
                "status": "started",
                "message": (
                    f"Recipe '{recipe_name}' started. "
                    f"Poll with bot100_task_status or check run progress."
                ),
            })
        except ValueError as e:
            return self._text_error(str(e))
        except Exception as e:
            return self._text_error(f"Recipe execution failed: {e}")

    def _exec_list_recipes(self, args: dict) -> dict:
        """List available recipe workflows."""
        if not self._recipe_engine:
            return self._text_error("Recipe engine not available")

        try:
            recipes = self._recipe_engine.list_recipes()
            return self._text_result({
                "count": len(recipes),
                "recipes": recipes,
            })
        except Exception as e:
            return self._text_error(f"Recipe list failed: {e}")

    # ------------------------------------------------------------------
    #  MCP Response Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _text_result(data: Any) -> dict:
        """Wrap a result dict as MCP text content."""
        return {
            "content": [{
                "type": "text",
                "text": json.dumps(data, ensure_ascii=False, indent=2),
            }],
        }

    @staticmethod
    def _text_error(message: str) -> dict:
        """Wrap an error message as MCP error content."""
        return {
            "content": [{"type": "text", "text": f"Error: {message}"}],
            "isError": True,
        }

    # ------------------------------------------------------------------
    #  Resources Handlers
    # ------------------------------------------------------------------

    def _handle_resources_list(self, params: dict) -> dict:
        """List available resources (data files, memory, swarm state, telemetry, etc.)."""
        self._ensure_runtime()
        resources = []

        # Expose key data directories as resources
        data_dir = os.path.join(self._bot_root, "data")
        if os.path.exists(data_dir):
            for subdir in ("raw_policies", "parsed", "reports", "sessions", "shared_context"):
                full = os.path.join(data_dir, subdir)
                if os.path.exists(full):
                    count = len([f for f in os.listdir(full) if not f.startswith(".")])
                    resources.append({
                        "uri": f"bot100://data/{subdir}",
                        "name": f"data/{subdir}",
                        "description": f"BOT100 {subdir} directory ({count} files)",
                        "mimeType": "application/json",
                    })

        # Expose memory index
        memory_index = os.path.join(self._bot_root, "memory", "INDEX.md")
        if os.path.exists(memory_index):
            resources.append({
                "uri": "bot100://memory/INDEX.md",
                "name": "memory/INDEX.md",
                "description": "BOT100 MECE memory system index",
                "mimeType": "text/markdown",
            })

        # Expose .swarm/ directory
        swarm_dir = os.path.join(self._bot_root, ".swarm")
        if os.path.exists(swarm_dir):
            swarm_files = [f for f in os.listdir(swarm_dir) if not f.startswith(".")]
            resources.append({
                "uri": "bot100://.swarm",
                "name": ".swarm/",
                "description": f"Cross-system shared state ({len(swarm_files)} files)",
                "mimeType": "text/markdown",
            })
            for sf in swarm_files:
                resources.append({
                    "uri": f"bot100://.swarm/{sf}",
                    "name": f".swarm/{sf}",
                    "description": "Shared state file",
                    "mimeType": "text/markdown",
                })

        # Expose identity files
        for fname in ("IDENTITY.md", "SOUL.md", "TOOLS.md"):
            fpath = os.path.join(self._bot_root, fname)
            if os.path.exists(fpath):
                resources.append({
                    "uri": f"bot100://{fname}",
                    "name": fname,
                    "description": f"BOT100 identity: {fname}",
                    "mimeType": "text/markdown",
                })

        # Expose telemetry resources (v4.1)
        if self._telemetry:
            resources.extend([
                {
                    "uri": "bot100://telemetry/overview",
                    "name": "telemetry/overview",
                    "description": "Full system health snapshot (uptime, queue, providers, disk)",
                    "mimeType": "application/json",
                },
                {
                    "uri": "bot100://telemetry/queue",
                    "name": "telemetry/queue",
                    "description": "Task queue utilization metrics",
                    "mimeType": "application/json",
                },
                {
                    "uri": "bot100://telemetry/providers",
                    "name": "telemetry/providers",
                    "description": "LLM provider health and status",
                    "mimeType": "application/json",
                },
                {
                    "uri": "bot100://telemetry/sessions",
                    "name": "telemetry/sessions",
                    "description": "Recent execution session summaries",
                    "mimeType": "application/json",
                },
            ])

        return {"resources": resources}

    def _handle_resources_read(self, params: dict) -> dict:
        """Read a specific resource by URI."""
        uri = params.get("uri", "")
        if not uri:
            raise ValueError("Missing 'uri' in resources/read params")

        # Handle telemetry resources (v4.1)
        if uri.startswith("bot100://telemetry/"):
            return self._read_telemetry_resource(uri)

        # Parse bot100:// URIs
        if uri.startswith("bot100://"):
            rel_path = uri[len("bot100://"):]
        elif uri.startswith("file://"):
            # Also support file:// for backward compat
            abs_path = uri[len("file://"):]
            real_root = os.path.realpath(self._bot_root)
            if not os.path.realpath(abs_path).startswith(real_root):
                raise ValueError("Access denied: path outside BOT100 root")
            rel_path = os.path.relpath(abs_path, self._bot_root)
        else:
            raise ValueError(f"Unsupported URI scheme: {uri}")

        full_path = os.path.join(self._bot_root, rel_path)

        if not os.path.exists(full_path):
            raise ValueError(f"Resource not found: {uri}")

        if os.path.isdir(full_path):
            entries = [f for f in sorted(os.listdir(full_path)) if not f.startswith(".")]
            return {
                "contents": [{
                    "uri": uri,
                    "mimeType": "text/plain",
                    "text": "\n".join(entries),
                }],
            }

        with open(full_path, encoding="utf-8") as f:
            content = f.read()

        mime = "text/markdown" if full_path.endswith(".md") else "text/plain"
        return {
            "contents": [{
                "uri": uri,
                "mimeType": mime,
                "text": content,
            }],
        }

    def _read_telemetry_resource(self, uri: str) -> dict:
        """
        Read telemetry data for bot100://telemetry/* resources.

        Routes:
            bot100://telemetry/overview  → full system snapshot
            bot100://telemetry/queue     → queue utilization metrics
            bot100://telemetry/providers → LLM provider health
            bot100://telemetry/sessions  → recent execution traces
        """
        if not self._telemetry:
            raise ValueError("Telemetry not available")

        segment = uri.replace("bot100://telemetry/", "")

        _handlers = {
            "overview": self._telemetry.overview,
            "queue": self._telemetry.queue_info,
            "providers": self._telemetry.providers,
            "sessions": self._telemetry.recent_sessions,
        }

        handler = _handlers.get(segment)
        if not handler:
            raise ValueError(f"Unknown telemetry resource: {uri}")

        data = handler()
        return {
            "contents": [{
                "uri": uri,
                "mimeType": "application/json",
                "text": json.dumps(data, ensure_ascii=False, indent=2),
            }],
        }

    def _handle_prompts_list(self, params: dict) -> dict:
        """List available prompts (empty for now)."""
        return {"prompts": []}

    # ------------------------------------------------------------------
    #  Utility
    # ------------------------------------------------------------------

    def _log_handshake(self, event: str):
        """Log MCP handshake events to .swarm/handshake_log.md."""
        try:
            swarm_dir = self._ensure_swarm_dir()
            log_path = os.path.join(swarm_dir, "handshake_log.md")
            now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

            entry = f"- [{now}] MCP {event}\n"

            with open(log_path, "a", encoding="utf-8") as f:
                if os.path.getsize(log_path) == 0 if os.path.exists(log_path) else True:
                    f.write("# MCP Handshake Log\n\n")
                f.write(entry)
        except Exception:
            pass  # Non-critical


# ---------------------------------------------------------------------------
#  Entry point
# ---------------------------------------------------------------------------

def main(bot_root: str = ""):
    """Launch MCP server on stdio."""
    if not bot_root:
        bot_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    # Configure logging to stderr (stdout is for JSON-RPC)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [MCP] %(levelname)s %(message)s",
        stream=sys.stderr,
    )

    server = MCPServer(bot_root=bot_root, graceful_init=True)
    server.run_stdio()


if __name__ == "__main__":
    main()
