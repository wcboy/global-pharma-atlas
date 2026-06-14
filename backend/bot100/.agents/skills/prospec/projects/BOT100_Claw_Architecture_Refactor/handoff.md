# Handoff — BOT100_Claw_Architecture_Refactor
Updated: 2026-04-01

## Status: COMPLETE — All 5 Stages Done

| Stage | Status | Verified |
|-------|--------|----------|
| S1_DESIGN_EXTRACT | done | DESIGN.md + tool_inventory.json |
| S2_CORE_HARNESS | done | runtime + registry + dual executors + session store |
| S3_TOOL_MIGRATION | done | 10 BaseTool subclasses, all integration tests pass |
| S4_INTEGRATION | done | .env + real connectors + ContextRouter wired |
| S5_DAEMON_REPLACEMENT | done | worker_daemon v3.0, backward-compatible output format |

## Verification Evidence
- Telegram token: VALID (@Policy_Expert_Bot, ID 8387587473)
- 10 tools registered: auto=5, notify=3, approve=2
- 10 tool schemas available for LLM injection
- ContextRouter: 16027 chars loaded for prospec_resume
- Session traces: persisting to data/sessions/
- ActionClassifier: run_its_analysis + prospec_resume → reasoning; rest → deterministic
- Daemon v3.0: ticket → ContextRouter → Harness → Tool → Session → backward-compat output

## Architecture Summary
```
worker_daemon.py (v3.0)
└── BOT100Daemon(TicketConsumer)
    ├── TicketConsumer poll loop (/tmp/BOT100_Tasks) — unchanged
    ├── ThreadPoolExecutor for IO-bound actions — unchanged
    └── HarnessRuntime (NEW)
        ├── ContextRouter → injects domain context per-ticket
        ├── ActionClassifier → deterministic or reasoning
        ├── RuleBasedExecutor → direct tool dispatch (zero tokens)
        ├── LLMDrivenExecutor → multi-step tool_use chain (when API set)
        ├── ToolRegistry → 10 tools with permission gating
        └── SessionStore → JSON execution traces in data/sessions/

src/harness/
├── __init__.py, models.py, registry.py, executors.py
├── session_store.py, runtime.py, integration.py
├── DESIGN.md, tool_inventory.json
└── tools/
    ├── base.py, config.py
    ├── scrape_policy.py, scrape_web.py, parse_pdf.py, run_its.py
    ├── broadcast.py, escalate.py, self_check.py
    ├── read_file.py, prospec_status.py, kairos_dream.py
    └── __init__.py
```

## Next Steps (Post-Refactor)
1. Set `LLM_API_KEY` in `.env` to activate LLMDrivenExecutor for reasoning tasks
2. Set `TG_BOT100_CHAT_ID` in `.env` for default Telegram notification target
3. Add new tools by: subclass BaseTool → register in integration.py → add to ActionClassifier
