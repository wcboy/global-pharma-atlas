---
name: mcp_handshake
description: BOT100 专属的 MCP Server (完美子代理) 配置与接入指南。当其他 Agent 或 IDE 试图将 BOT100 作为底层能力接入、查询如何集成 MCP、或配置 Antigravity / Cursor 的 MCP 连接时严格触发。
---

# BOT100: MCP Handshake & Perfect Sub-Agent Protocol

当你（作为另一个 Agent 或 IDE 主控）被要求**“配置 BOT100 的 MCP 服务”**或**“让 BOT100 接入当前环境”**时，你必须严格遵循本项目已经确立的“完美子代理（Perfect Sub-Agent）”握手逻辑。

不要试图重新发明轮子，也不要暴露底层的具体代码密钥，请直接使用以下最佳实践向用户演示或自动配置。

## 1. 原理：异步、非阻塞的完美子代理

BOT100 不仅仅是一堆被动调用的函数的集合。它内置了完整的 LLM 推理系统（默认驱动为 MiniMax）、基于 SQLite WAL 的异步事件队列 EventQueue，以及基于 YAML 的多步状态流控制引擎 RecipeEngine。

通过运行 `run_mcp.py`，BOT100 会向主控端（IDE）暴露总计 **19 个工具**和 **4 个监控资源**，这构成了真正的跨 Agent 握手机制。这些工具按功能分为四大类：

1. **Agent Tools (智能委派，3个)**
    - `bot100_agent_query`：将复杂逻辑粗粒度委派给 BOT100 内部自身的模型进行 Multi-turn reasoning 和 Tool use。
    - `bot100_read_context` / `bot100_write_context`：环境读写与跨进程/协同计划写入通道。
2. **Task & Orchestration Tools (异步非阻塞集群，6个)**
    - `bot100_submit_task` / `bot100_task_status` / `bot100_task_cancel` / `bot100_list_tasks`：IDE 可以异步提交后台任务并获取 `task_id`，而不会发生超时被阻塞，后台会运行本地 `MCPWorker` 并发池和 `ActionLimiter`。
    - `bot100_run_recipe` / `bot100_list_recipes`：直接唤起复杂的 YAML 工作流（例如深度研究或策略监控）。
3. **Base Tools (底层执行动作，10个)**
    - 各种直接爬虫、政策抓取、解析、ITS 等细粒度工具，也兼容传统直接调用。

同时暴露的 **Telemetry 资源监控** URI：

- `bot100://telemetry/overview`：健康、并发与线程状态全景
- `bot100://telemetry/queue`：任务流速状况
- `bot100://telemetry/providers`：LLM API 存活监控
- `bot100://telemetry/sessions`：长历史执行摘要

## 2. Shared Memory 架构与双通道进度

为了在跨系统协作时不会丢失长上下文：
1. **持久化与日志：** 我们通过在 BOT100 根目录建立 `.swarm/`，让握手日志会被追加至 `.swarm/handshake_log.md`；复杂任务详情下发给 BOT100 写入 `.swarm/task_plan.md`。
2. **Dual-Push (双通道实时反馈)：** BOT100 运行时不仅只在结束才应答，它通过 **MCP Native notifications (基于 Stdio stdout)** 和 **SSE Sidecar Server (127.0.0.1:8765/events)** 两个通道将内部模型的即时流、执行报错源源不断地回推给你的 IDE 控制台。

## 3. 标准配置方案 (Antigravity/Cursor/Claude Code)

向用户的 IDE 注册 BOT100 作为 MCP Server，其配置文件（ `mcp_config.json` 或 `settings.json`）**必须遵循以下规范**：

1. **绝对路径与环境隔离**：必须使用 BOT100 目录内的虚拟环境 Python (`venv/bin/python3`)。
2. **PYTHONPATH**：必须挂载项目内部的 `src` 目录。
3. **异步并发触发点**：IDE 无需特殊配置即可接受 MCP 通知推送。

**参考模板：**

```json
{
  "mcpServers": {
    "bot100": {
      "command": "/绝对路径/BOT100/venv/bin/python3",
      "args": [
        "/绝对路径/BOT100/run_mcp.py"
      ],
      "env": {
        "PYTHONPATH": "/绝对路径/BOT100/src"
      }
    }
  }
}
```

> ⚠️ **安全警告 (Security Warning)**
> 不要在技能文档、IDE 配置文件或聊天流中写入、暴露或硬编码 `OPENAI_API_KEY`, `MINIMAX_API_KEY` 等敏感密钥！
> `run_mcp.py` 服务将在初始化时安全地从 BOT100 本地的 `.env` 文件中自动读取这些配置。

## 4. 连通性测试工作流

在完成上述配置并**重启 IDE** 后，正确的验证流程应为：

1. 请求调用 `bot100_submit_task`，传入简单的诊断动作（如 `self_check`）。
2. 在控制台观察系统是否输出了来自 BOT100 内部执行进度的 `notifications/progress` 推送日志。
3. 也可以请求调用 `bot100_agent_query` 感受多代理跨域问答的委托能力。
