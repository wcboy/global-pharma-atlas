# Spec: BOT100 Architecture Refactor — Dual-Executor Harness

## Background
BOT100 currently operates as a queue consumer (`TicketConsumer` → `worker_daemon.py`) with rigid action→handler routing. The goal is to refactor toward a Claude Code-inspired **Agent Harness** architecture while preserving all existing capabilities.

## Key Design Decision (2026-04-01 审阅后确认)

**claw-code 定位**: 仅作参考阅读，提取 session management 和 execution registry 的设计模式，不做直接 port。claw-code Python 层本质是 Rust runtime 的审计框架（PortingModule stubs），不含可执行逻辑。

**Dual-Executor 架构**: 按 action 粒度 fallback，而非全局二选一。

```
HarnessRuntime
├── ToolRegistry          # 统一注册所有 BaseTool 实例
├── ActionClassifier      # 按 action 决定走哪个 executor
│   ├── "deterministic"   → RuleBasedExecutor (省 token)
│   └── "reasoning"       → LLMDrivenExecutor (需 API)
├── RuleBasedExecutor     # action → tool 直接映射执行
├── LLMDrivenExecutor     # LLM 规划多步 tool_use 链
├── SessionStore          # 执行 trace 持久化
└── ContextRouter         # 已有，为 LLM executor 供给上下文
```

### Action 分类表

| Action | Executor | 理由 |
|--------|----------|------|
| scrape_policy | rule-based | 单步确定性 |
| scrape_web | rule-based | 单步确定性 |
| parse_pdf | rule-based | 单步确定性 |
| read_file | rule-based | 单步确定性 |
| self_check | rule-based | 健康检查，无需推理 |
| broadcast_findings | rule-based | 通道分发，确定性 |
| prospec_status | rule-based | 读 JSON 返回 |
| circuit_breaker_escalate | rule-based | 紧急通知，不能等 LLM |
| trigger_kairos_dream | rule-based | 单步触发 |
| run_its_analysis | **llm-preferred** | 可能需多步数据验证 |
| prospec_resume | **llm-preferred** | 多步研究推进链 |
| complex_research | **llm-preferred** | 自由形式研究任务 |

`llm-preferred` 含义: 有 API 配置时走 LLM，否则 fallback 到 rule-based。

## Goals
1. 所有 BOT100 action handler 统一为 BaseTool 接口
2. 先 rule-based 跑通验证 Tool 层正确性
3. 再叠加 LLM executor，风险最小
4. 提取 claw-code 的 session/registry 模式，不直接 port 代码

## Scope

### In Scope
- 构建 `src/harness/` 核心组件 (runtime, registry, executors, session)
- 转换 10 个 _action_* 方法为 BaseTool 子类
- ContextRouter + OmniNotifier 接入 Harness
- worker_daemon.py 改用 HarnessRuntime

### Out of Scope
- ITS 统计模型本身的修改
- 新增爬虫逻辑（复用现有）
- claw-code 的 Rust 层直接 port
