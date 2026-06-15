"""
BOT100 Harness — Dual Executors

RuleBasedExecutor: action → tool 1:1 dispatch. No LLM, no tokens.
LLMDrivenExecutor: LLM plans multi-step tool_use chains. Requires API config.

Per-action granularity is handled by ActionClassifier + HarnessRuntime,
not inside the executors themselves.
"""
from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Generator
from typing import TYPE_CHECKING, Any

from .models import (
    ActionClassification,
    ToolExecutionResult,
    TurnContext,
)
from .registry import ToolRegistry

if TYPE_CHECKING:
    from .llm_provider import LLMProviderRegistry

logger = logging.getLogger("BOT100_Executors")


# ---------------------------------------------------------------------------
#  Base Executor Interface
# ---------------------------------------------------------------------------

class BaseExecutor(ABC):
    """Common interface for both execution strategies."""

    @abstractmethod
    def run(
        self,
        turn: TurnContext,
        registry: ToolRegistry,
    ) -> list[ToolExecutionResult]:
        """
        Execute the action described in `turn` using tools from `registry`.
        Returns a list of ToolExecutionResult (one per tool invocation).
        """
        ...


# ---------------------------------------------------------------------------
#  Rule-Based Executor
# ---------------------------------------------------------------------------

class RuleBasedExecutor(BaseExecutor):
    """
    Direct action → tool dispatch. The action name IS the tool name.
    No LLM reasoning, no token cost. Fast and deterministic.
    """

    def run(
        self,
        turn: TurnContext,
        registry: ToolRegistry,
    ) -> list[ToolExecutionResult]:
        tool = registry.get(turn.action)
        if tool is None:
            return [ToolExecutionResult(
                tool_name=turn.action,
                status="failed",
                error=f"No tool registered for action: {turn.action}",
            )]

        context = {
            "ticket_id": turn.ticket_id,
            "injected_context": turn.injected_context,
            "context_trace": turn.context_trace,
        }

        start = time.monotonic()
        try:
            result = tool.execute(turn.payload, context)
            elapsed = int((time.monotonic() - start) * 1000)
            result.duration_ms = elapsed
            return [result]
        except Exception as e:
            elapsed = int((time.monotonic() - start) * 1000)
            logger.error(f"RuleBasedExecutor: tool '{turn.action}' raised: {e}", exc_info=True)
            return [ToolExecutionResult(
                tool_name=turn.action,
                status="failed",
                error=str(e),
                duration_ms=elapsed,
            )]


# ---------------------------------------------------------------------------
#  LLM-Driven Executor (Multi-Provider)
# ---------------------------------------------------------------------------

class LLMDrivenExecutor(BaseExecutor):
    """
    Multi-step executor powered by an LLM with automatic provider fallback.

    Operates in two modes:
    1. Registry mode (preferred): Uses LLMProviderRegistry for calls with
       automatic fallback across providers.
    2. Legacy mode: Uses a flat api_config dict for backward compatibility.

    The LLM receives tool schemas + task description, proposes tool_use calls,
    which the executor runs and feeds back, until stop or max_turns.
    """

    def __init__(
        self,
        api_config: dict[str, Any],
        provider_registry: LLMProviderRegistry | None = None,
    ):
        self.api_key = api_config["api_key"]
        self.model = api_config.get("model", "claude-sonnet-4-20250514")
        self.base_url = api_config.get("base_url")
        # "anthropic" (default) or "openai" (SiliconFlow, DeepSeek, etc.)
        self.api_type = api_config.get("api_type", "anthropic")

        # Multi-provider registry (optional — enables fallback + streaming)
        self._registry = provider_registry

        # Prefer max_turns from registry config (llm_config.json), fallback to api_config
        self.max_turns = (
            provider_registry.max_turns
            if provider_registry and hasattr(provider_registry, "max_turns")
            else api_config.get("max_turns", 5)
        )

    @property
    def provider_info(self) -> str:
        """Human-readable provider status."""
        if self._registry and self._registry.has_providers:
            p = self._registry.primary
            return f"{p.tag}/{p.model}" if p else "no-primary"
        return f"{self.api_type}/{self.model}"

    def _build_tool_context(self, turn: TurnContext) -> dict[str, Any]:
        """Build context dict for tool execution (mirrors RuleBasedExecutor)."""
        return {
            "ticket_id": turn.ticket_id,
            "injected_context": turn.injected_context,
            "context_trace": turn.context_trace,
        }

    def run(
        self,
        turn: TurnContext,
        registry: ToolRegistry,
    ) -> list[ToolExecutionResult]:
        """
        Agentic loop:
        1. Build messages with system prompt + tool schemas
        2. Call LLM API (with provider fallback)
        3. If LLM requests tool_use → execute tool → append result → loop
        4. If LLM emits end_turn / stop → return collected results
        """
        results: list[ToolExecutionResult] = []
        tool_context = self._build_tool_context(turn)

        # Build tool definitions for the API
        tool_defs = self._build_tool_definitions(registry)
        messages = self._build_initial_messages(turn)

        for turn_idx in range(self.max_turns):
            logger.info(f"LLMDrivenExecutor turn {turn_idx + 1}/{self.max_turns}")

            api_response, provider_used = self._call_api(
                messages, tool_defs, turn.injected_context
            )

            if api_response is None:
                results.append(ToolExecutionResult(
                    tool_name="_llm_api",
                    status="failed",
                    error="All LLM providers failed or no provider configured",
                ))
                break

            if provider_used:
                logger.debug(f"LLM response from provider: {provider_used}")

            # Parse response for tool_use blocks
            tool_calls = self._extract_tool_calls(api_response)

            if not tool_calls:
                # LLM finished reasoning without requesting more tools
                logger.info("LLM completed without further tool calls")
                break

            # Execute each requested tool
            tool_results_for_messages = []

            for tc in tool_calls:
                tool_name = tc["name"]
                tool_input = tc["input"]

                tool = registry.get(tool_name)
                if tool is None:
                    tool_result = ToolExecutionResult(
                        tool_name=tool_name,
                        status="failed",
                        error=f"LLM requested unknown tool: {tool_name}",
                    )
                else:
                    # Check permission gate
                    perm = registry.get_permission(tool_name)
                    if perm.level == "approve":
                        tool_result = ToolExecutionResult(
                            tool_name=tool_name,
                            status="skipped",
                            error=(
                                f"Tool '{tool_name}' requires 'approve' permission and cannot "
                                "run automatically. Use a different tool or inform the user "
                                "that manual approval is needed for this action."
                            ),
                        )
                    else:
                        start = time.monotonic()
                        try:
                            tool_result = tool.execute(tool_input, tool_context)
                            tool_result.duration_ms = int((time.monotonic() - start) * 1000)
                        except Exception as e:
                            tool_result = ToolExecutionResult(
                                tool_name=tool_name,
                                status="failed",
                                error=str(e),
                                duration_ms=int((time.monotonic() - start) * 1000),
                            )

                results.append(tool_result)
                tool_results_for_messages.append((tc, tool_result))

            # Feed results back to LLM
            # Response is always normalized to Anthropic format by llm_provider,
            # so we use a unified feedback format here.
            assistant_content = api_response.get("content", [])

            # Append assistant message with tool_use blocks
            messages.append({
                "role": "assistant",
                "content": assistant_content,
            })

            # Append tool results as user messages (Anthropic tool_result format)
            tool_result_blocks = []
            for tc, tr in tool_results_for_messages:
                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": tc.get("id", ""),
                    "content": (
                        json.dumps(tr.output, ensure_ascii=False)
                        if tr.status == "success"
                        else f"Error: {tr.error}"
                    ),
                })

            if tool_result_blocks:
                messages.append({
                    "role": "user",
                    "content": tool_result_blocks,
                })

        return results

    def run_stream(
        self,
        turn: TurnContext,
        registry: ToolRegistry,
    ) -> Generator[dict[str, Any], None, list[ToolExecutionResult]]:
        """
        Stream progressive events back to caller, evaluating tools inline.
        Yields chunks, then finally yields a 'final_results' dict.
        """
        results: list[ToolExecutionResult] = []

        if not self._registry or not self._registry.has_providers:
            results.append(ToolExecutionResult(
                tool_name="_llm_api", status="failed", error="No LLM providers configured"
            ))
            yield {"type": "final_results", "results": results}
            return

        tool_context = self._build_tool_context(turn)
        tool_defs = self._build_tool_definitions(registry)
        messages = self._build_initial_messages(turn)

        for turn_idx in range(self.max_turns):
            logger.info(f"LLMDrivenExecutor(Stream) turn {turn_idx + 1}/{self.max_turns}")

            stream_gen = self._registry.call_stream(
                messages, tool_defs, turn.injected_context
            )
            if not stream_gen:
                results.append(ToolExecutionResult(
                    tool_name="_llm_api", status="failed", error="All providers failed or non-streaming"
                ))
                break

            tool_calls = []
            assistant_text = ""
            assistant_thinking = ""

            # Consume the raw stream
            for chunk in stream_gen:
                chunk_type = chunk.get("type", "")
                if chunk_type == "text_delta":
                    assistant_text += chunk.get("text", "")
                    yield chunk
                elif chunk_type == "thinking_delta":
                    assistant_thinking += chunk.get("text", "")
                    yield chunk
                elif chunk_type == "tool_call":
                    tool_calls.append(chunk)
                elif chunk_type == "done":
                    # Stream turn ended
                    pass

            # Build assistant message for the history
            assistant_content = []
            if assistant_text:
                assistant_content.append({"type": "text", "text": assistant_text})
            for tc in tool_calls:
                assistant_content.append({
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc["name"],
                    "input": tc["input"],
                })

            if assistant_content:
                messages.append({"role": "assistant", "content": assistant_content})

            if not tool_calls:
                logger.info("LLM completed without further tool calls")
                break

            # Execute tools sequentially
            tool_results_for_messages = []
            for tc in tool_calls:
                tool_name = tc["name"]
                tool_input = tc["input"]

                # Notify UI that tool is running
                yield {"type": "tool_execution_start", "name": tool_name, "input": tool_input}

                tool = registry.get(tool_name)
                if tool is None:
                    tool_result = ToolExecutionResult(
                        tool_name=tool_name, status="failed", error=f"Unknown tool: {tool_name}"
                    )
                else:
                    perm = registry.get_permission(tool_name)
                    if perm.level == "approve":
                        tool_result = ToolExecutionResult(
                            tool_name=tool_name, status="skipped",
                            error=(
                                f"Tool '{tool_name}' requires 'approve' permission and cannot "
                                "run automatically. Use a different tool or inform the user "
                                "that manual approval is needed for this action."
                            ),
                        )
                    else:
                        start = time.monotonic()
                        try:
                            tool_result = tool.execute(tool_input, tool_context)
                            tool_result.duration_ms = int((time.monotonic() - start) * 1000)
                        except Exception as e:
                            tool_result = ToolExecutionResult(
                                tool_name=tool_name, status="failed", error=str(e),
                                duration_ms=int((time.monotonic() - start) * 1000)
                            )

                results.append(tool_result)
                tool_results_for_messages.append((tc, tool_result))

                # Notify UI of result
                yield {"type": "tool_execution_end", "result": tool_result}

            # Feed results back to LLM context
            tool_result_blocks = []
            for tc, tr in tool_results_for_messages:
                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": tc["id"],
                    "content": json.dumps(tr.output, ensure_ascii=False) if tr.status == "success" else f"Error: {tr.error}",
                })

            if tool_result_blocks:
                messages.append({"role": "user", "content": tool_result_blocks})

        yield {"type": "final_results", "results": results}
        return results

    @staticmethod
    def _normalize_schema(raw_schema: dict) -> dict:
        """
        Normalize a tool's flat input_schema into valid JSON Schema.

        Tools define schemas like:
            {"url": {"type": "string", "required": True}, ...}

        This converts to standard JSON Schema:
            {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}
        """
        properties = {}
        required = []
        for prop_name, prop_def in raw_schema.items():
            clean = {k: v for k, v in prop_def.items() if k not in ("required", "default")}
            properties[prop_name] = clean
            if prop_def.get("required"):
                required.append(prop_name)

        schema: dict[str, Any] = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        return schema

    def _build_tool_definitions(self, registry: ToolRegistry) -> list[dict]:
        """Convert registry schemas to Anthropic tool_use format."""
        return [
            {
                "name": schema["name"],
                "description": schema["description"],
                "input_schema": self._normalize_schema(schema.get("input_schema", {})),
            }
            for schema in registry.get_all_schemas()
        ]

    def _build_initial_messages(self, turn: TurnContext) -> list[dict]:
        """Build the initial message list for the LLM."""
        if turn.action == "chat_query" and "messages" in turn.payload:
            return turn.payload["messages"]

        task_desc = (
            f"Execute the following task:\n"
            f"Action: {turn.action}\n"
            f"Parameters: {json.dumps(turn.payload, ensure_ascii=False)}\n"
        )
        return [{"role": "user", "content": task_desc}]

    def _call_api(
        self,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str = "",
    ) -> tuple[dict | None, str]:
        """
        Call LLM API with provider fallback.

        Returns (response_dict, provider_tag) or (None, "") on failure.
        Response is always in normalized Anthropic format.
        """
        # Preferred path: use provider registry with fallback
        if self._registry and self._registry.has_providers:
            return self._registry.call(messages, tools, system_prompt)

        # Legacy fallback: direct single-provider call
        import importlib.util

        if importlib.util.find_spec("httpx") is None:
            logger.error("httpx not installed — LLM executor requires 'pip install httpx'")
            return None, ""

        if self.api_type == "openai":
            result = self._legacy_call_openai(messages, tools, system_prompt)
        else:
            result = self._legacy_call_anthropic(messages, tools, system_prompt)

        return result, "LEGACY"

    # ------------------------------------------------------------------
    #  Legacy single-provider calls (backward compat, will be removed)
    # ------------------------------------------------------------------

    def _legacy_call_anthropic(
        self,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str = "",
    ) -> dict | None:
        """[LEGACY] Call Anthropic Messages API directly."""
        import httpx

        url = (self.base_url or "https://api.anthropic.com") + "/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": messages,
        }
        if tools:
            body["tools"] = tools
        if system_prompt:
            body["system"] = system_prompt

        try:
            with httpx.Client(timeout=120) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                return resp.json()
        except Exception as e:
            logger.error(f"[LEGACY] Anthropic API call failed: {e}", exc_info=True)
            return None

    def _legacy_call_openai(
        self,
        messages: list[dict],
        tools: list[dict],
        system_prompt: str = "",
    ) -> dict | None:
        """[LEGACY] Call OpenAI-compatible API directly."""
        import httpx

        url = (self.base_url or "https://api.openai.com") + "/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "content-type": "application/json",
        }
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": [],
        }
        if system_prompt:
            body["messages"].append({"role": "system", "content": system_prompt})
        body["messages"].extend(messages)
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

        try:
            with httpx.Client(timeout=120) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = resp.json()

            # Normalize to Anthropic format
            choices = data.get("choices", [])
            if not choices:
                return None
            msg = choices[0].get("message", {})

            normalized_content = []
            raw_content = msg.get("content", "")
            if raw_content:
                normalized_content.append({"type": "text", "text": raw_content})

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

            return {"content": normalized_content}

        except Exception as e:
            logger.error(f"[LEGACY] OpenAI-compat API call failed: {e}", exc_info=True)
            return None

    def _extract_tool_calls(self, response: dict) -> list[dict]:
        """Extract tool_use blocks from a (normalized) API response."""
        content = response.get("content", [])
        calls = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                calls.append({
                    "id": block.get("id", ""),
                    "name": block.get("name", ""),
                    "input": block.get("input", {}),
                })
        return calls


# ---------------------------------------------------------------------------
#  Action Classifier
# ---------------------------------------------------------------------------

# Default classification table — matches tool_inventory.json
_DEFAULT_CLASSIFICATIONS: dict[str, ActionClassification] = {
    "scrape_policy":            ActionClassification("scrape_policy",            "deterministic", "scrape_policy"),
    "scrape_web":               ActionClassification("scrape_web",               "deterministic", "scrape_web"),
    "parse_pdf":                ActionClassification("parse_pdf",                "deterministic", "parse_pdf"),
    "read_file":                ActionClassification("read_file",                "deterministic", "read_file"),
    "self_check":               ActionClassification("self_check",               "deterministic", "self_check"),
    "broadcast_findings":       ActionClassification("broadcast_findings",       "deterministic", "broadcast_findings"),
    "prospec_status":           ActionClassification("prospec_status",           "deterministic", "prospec_status"),
    "prospec_create":           ActionClassification("prospec_create",           "deterministic", "prospec_create"),
    "prospec_resume":           ActionClassification("prospec_resume",           "deterministic", "prospec_resume"),
    "circuit_breaker_escalate": ActionClassification("circuit_breaker_escalate", "deterministic", "circuit_breaker_escalate"),
    "trigger_kairos_dream":     ActionClassification("trigger_kairos_dream",     "deterministic", "trigger_kairos_dream"),
    "run_its_analysis":         ActionClassification("run_its_analysis",         "reasoning",     "run_its_analysis"),
    "agent_query":              ActionClassification("agent_query",              "reasoning",     "agent_query"),
    "chat_query":               ActionClassification("chat_query",               "reasoning",     "chat_query"),
}


class ActionClassifier:
    """
    Classifies an action as 'deterministic' or 'reasoning'.
    Uses a static table with fallback to 'deterministic' for unknown actions.
    """

    def __init__(self, overrides: dict[str, ActionClassification] | None = None):
        self._table = dict(_DEFAULT_CLASSIFICATIONS)
        if overrides:
            self._table.update(overrides)

    def classify(self, action: str) -> ActionClassification:
        if action in self._table:
            return self._table[action]
        # Unknown actions default to deterministic (safe fallback)
        logger.warning(f"Unknown action '{action}' — defaulting to deterministic")
        return ActionClassification(action, "deterministic", action)

    def is_reasoning(self, action: str) -> bool:
        return self.classify(action).executor_type == "reasoning"

    def register(self, action: str, classification: ActionClassification) -> None:
        """Dynamically register a new action classification."""
        self._table[action] = classification
