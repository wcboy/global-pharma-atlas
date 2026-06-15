# BOT100 Harness — Design Principles

Extracted from Claude Code architecture (Rust runtime + Python porting layer), adapted for BOT100's pharmaceutical policy research domain.

## Principle 1: Tool-as-First-Class-Citizen

Every capability is a `BaseTool` with four elements:
- `name` — unique identifier (e.g. `"scrape_policy"`)
- `description` — human-readable purpose
- `input_schema` — dict defining required/optional params and types
- `execute(payload, context) -> ToolExecutionResult`

No capability lives as a method on a God-class. Tools are discovered, registered, permission-gated, and invoked uniformly regardless of whether the caller is a rule-based router or an LLM planner.

**Source**: Claude Code `rust/crates/tools/` — each tool (Bash, Read, Edit, Glob, Grep, Write) is a standalone struct implementing a common `Tool` trait.

## Principle 2: Dual-Executor with Per-Action Granularity

Instead of a global LLM-or-rules switch, each action is classified:

| Classification | Executor | When |
|---------------|----------|------|
| `deterministic` | RuleBasedExecutor | Always — action maps 1:1 to a tool |
| `reasoning` | LLMDrivenExecutor | When API config present; fallback to rule-based otherwise |

```python
class HarnessRuntime:
    def execute(self, action, payload):
        classification = self.classifier.classify(action)
        if classification == "reasoning" and self.llm_executor:
            return self.llm_executor.run(action, payload, self.registry)
        return self.rule_executor.run(action, payload, self.registry)
```

Deterministic tasks (scrape, parse, broadcast) never burn tokens. Complex research tasks (prospec_resume, multi-step analysis) get LLM planning when available.

**Source**: Claude Code's command vs tool routing in `runtime.py::PortRuntime.route_prompt()` — prompt tokens are scored against registered modules. BOT100 simplifies this to an explicit classification table.

## Principle 3: Execution Registry (Discovery ≠ Execution)

Tool discovery (what tools exist?) is separated from tool execution (run this tool now):

- `ToolRegistry.register(tool)` — adds a BaseTool instance
- `ToolRegistry.get(name)` — lookup by name
- `ToolRegistry.list_tools()` — enumerate all registered tools
- `ToolRegistry.get_schema(name)` — return input_schema for validation

The registry is the single source of truth. Executors query it; they don't hold direct references to tools.

**Source**: Claude Code `execution_registry.py::ExecutionRegistry` — separates `MirroredCommand`/`MirroredTool` wrappers from the underlying module definitions.

## Principle 4: Session Persistence & Trace

Every execution produces a trace that is persisted:

- `SessionStore.begin(ticket_id, action)` — start tracking
- `SessionStore.record_step(tool_name, input, output, duration)` — each tool call
- `SessionStore.end(final_status)` — close session
- `SessionStore.load(session_id)` — replay for debugging

Stored as JSON in `data/sessions/`. Enables post-mortem analysis, Evaluator review, and ProSpec harness integration.

**Source**: Claude Code `session_store.py` + `transcript.py` — session persistence with compaction after N turns.

## Principle 5: Permission Gating

Tools are classified by risk level:

| Level | Examples | Behavior |
|-------|----------|----------|
| `auto` | read_file, self_check, prospec_status | Execute immediately |
| `notify` | scrape_policy, parse_pdf | Execute + notify user |
| `approve` | broadcast_findings, circuit_breaker_escalate | Require user approval before external side-effects |

The LLMDrivenExecutor must respect these gates — it cannot auto-approve `approve`-level tools even if the LLM requests them.

**Source**: Claude Code `permissions.py::ToolPermissionContext` — blocks tools by name. Rust `runtime/src/permissions.rs` — per-tool permission levels.

## Principle 6: Context Bootstrap

The LLMDrivenExecutor needs a system prompt assembled from layers:

1. **Core** — BOT100 identity (IDENTITY.md, SOUL.md)
2. **Domain** — task-relevant knowledge (Expert definitions, ProSpec protocol)
3. **Memory** — recent errors, learnings, self-improving patterns
4. **Tools** — available tool schemas (auto-generated from registry)

This is already implemented as `ContextRouter`. The harness integrates it as the prompt builder for LLM executor, while rule-based executor ignores it (no LLM = no prompt needed).

**Source**: Claude Code `context.py::build_port_context()` + `system_init.py::build_system_init_message()`. BOT100's existing `ContextRouter` is already more domain-aware.
