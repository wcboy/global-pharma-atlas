---
name: openrouter_sdk
description: OpenRouter 统一 API 集成参考。通过单个 API Key 直连 300+ AI 模型（OpenAI, Anthropic, Google, Meta, Qwen 等），用于 BOT100 LLM Provider Chain 的扩展兜底与模型热切换。触发词：'OpenRouter', '模型切换', '多模型路由', 'model routing', 'openrouter api'。
version: 1.0.0
---

# OpenRouter SDK — BOT100 Python 集成参考

OpenRouter 是一个统一 AI 模型代理，提供 300+ 模型的标准 OpenAI-compatible REST API。
BOT100 通过 `LLMProviderRegistry` 中的 `OPENROUTER` provider 接入，无需额外 SDK 依赖。

---

## 快速入门

### 1. 配置

**`.env`:**
```bash
OPENROUTER_API_KEY=sk-or-v1-your-key-here
```

**`llm_config.json`:**
```json
{
  "tag": "OPENROUTER",
  "api_key": "$env:OPENROUTER_API_KEY",
  "base_url": "https://openrouter.ai/api/v1",
  "model": "qwen/qwen3.6-plus:free",
  "api_type": "openai",
  "stream": true,
  "max_tokens": 8192
}
```

### 2. 使用

BOT100 的 `LLMProviderRegistry` 自动加载 OPENROUTER provider。调用方式与其他 provider 完全一致：

```python
from harness.llm_provider import LLMProviderRegistry

registry = LLMProviderRegistry.from_config()

# Non-streaming call
response, tag = registry.call(
    messages=[{"role": "user", "content": "你好"}],
    system_prompt="你是政策研究助手",
    provider_tag="OPENROUTER",  # Optional: force this provider
)

# Streaming call
for chunk in registry.call_stream(
    messages=[{"role": "user", "content": "分析这份政策"}],
    system_prompt="你是政策研究助手",
    provider_tag="OPENROUTER",
):
    if chunk["type"] == "text_delta":
        print(chunk["text"], end="")
```

### 3. 设为主 Provider

如果想把 OpenRouter 设为首选（而非兜底），在 `.env` 中：
```bash
ACTIVE_LLM_PROVIDER=OPENROUTER
```

---

## 模型选择

OpenRouter 的模型使用 `vendor/model-name` 格式的 slug。在 `llm_config.json` 的 `model` 字段中切换即可，**无需更换 API Key**。

### 常用免费模型

| Model Slug | 说明 |
|------------|------|
| `qwen/qwen3.6-plus:free` | 通义千问 3.6 Plus 免费版（当前默认） |
| `meta-llama/llama-4-scout:free` | Meta Llama 4 Scout 免费版 |
| `google/gemma-3-27b-it:free` | Google Gemma 3 27B |
| `mistralai/mistral-small-3.2-24b-instruct:free` | Mistral Small 免费版 |

### 常用付费模型

| Model Slug | 说明 |
|------------|------|
| `openai/gpt-4o` | OpenAI GPT-4o |
| `anthropic/claude-sonnet-4-20250514` | Claude Sonnet 4 |
| `google/gemini-2.5-flash` | Gemini 2.5 Flash |
| `deepseek/deepseek-chat-v3-0324` | DeepSeek V3 |
| `qwen/qwen-turbo` | 通义千问 Turbo |

> 完整模型列表: https://openrouter.ai/models

### 动态切换模型

在代码中临时切换模型（不修改配置文件）：

```python
# Get the OpenRouter provider and change model on the fly
provider = registry.get_provider("OPENROUTER")
if provider:
    provider.model = "anthropic/claude-sonnet-4-20250514"
    response, tag = registry.call(
        messages=[...],
        provider_tag="OPENROUTER",
    )
    provider.model = "qwen/qwen3.6-plus:free"  # Reset back
```

---

## API 调用协议

### 请求格式

OpenRouter 使用标准 OpenAI Chat Completions API：

```
POST https://openrouter.ai/api/v1/chat/completions
```

**必需 Headers:**
```
Authorization: Bearer sk-or-v1-...
Content-Type: application/json
```

**推荐 Headers (BOT100 已自动注入):**
```
HTTP-Referer: https://github.com/BOT100
X-Title: BOT100 Policy Research Agent
```

### 请求 Body

```json
{
  "model": "qwen/qwen3.6-plus:free",
  "messages": [
    {"role": "system", "content": "你是政策研究助手"},
    {"role": "user", "content": "分析集采政策影响"}
  ],
  "max_tokens": 8192,
  "temperature": 0.7,
  "stream": true
}
```

### Tool/Function Calling

OpenRouter 转发底层模型的 Tool Calling 能力。BOT100 的 `_build_openai_body` 自动将 Anthropic 格式的 tool schema 转换为 OpenAI functions 格式：

```json
{
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "scrape_policy",
        "description": "Scrape policy documents from URL",
        "parameters": {
          "type": "object",
          "properties": {
            "url": {"type": "string", "description": "Target URL"}
          },
          "required": ["url"]
        }
      }
    }
  ]
}
```

> **注意**: 免费模型（`:free` 后缀）通常不支持 Tool Calling。如需 function calling，切换到付费模型。

---

## Streaming

BOT100 的 `_stream_openai()` 方法完全兼容 OpenRouter 的 SSE 流：

```
data: {"choices":[{"delta":{"content":"你"}}]}
data: {"choices":[{"delta":{"content":"好"}}]}
data: [DONE]
```

BOT100 将 SSE 事件归一化为内部 chunk 格式：
```python
{"type": "text_delta", "text": "你"}
{"type": "text_delta", "text": "好"}
{"type": "done", "full_text": "你好", "provider": "OPENROUTER"}
```

---

## 错误处理

| HTTP Code | 含义 | BOT100 行为 |
|-----------|------|-------------|
| 400 | Bad Request (参数错误) | `record_failure()` + fallback to next provider |
| 401 | Unauthorized (API Key 无效) | `record_failure()` + fallback |
| 402 | 余额不足 | `record_failure()` + fallback |
| 429 | Rate Limit (QPS 超限) | `record_failure()` + 60s cooldown + fallback |
| 503 | 模型暂不可用 | `record_failure()` + fallback |

BOT100 的 fallback chain 会在 3 次连续失败后将 provider 标记为 unhealthy，60 秒后自动恢复。

---

## 成本控制

### 免费模型策略

使用 `:free` 后缀的模型，费用为零。适合日常对话和非关键任务：
```json
"model": "qwen/qwen3.6-plus:free"
```

### 预算监控

在 OpenRouter Dashboard 设置 Credit Limit：
https://openrouter.ai/settings/credits

### API 查询余额

```python
import httpx

resp = httpx.get(
    "https://openrouter.ai/api/v1/credits",
    headers={"Authorization": f"Bearer {api_key}"}
)
print(resp.json())
# {"data": {"total_credits": 10.0, "total_usage": 0.05}}
```

---

## BOT100 集成架构

```
┌──────────────────────────────────────────────────────────────────────────┐
│  BOT100 LLM Provider Chain (priority order)                              │
│                                                                          │
│  MINIMAX → SILICONFLOW → DEEPSEEK → OPENAI → ANTHROPIC → GEMINI        │
│       ↓ (all fail)                                                       │
│  ZHIPU → OPENROUTER (universal fallback, 300+ models)                   │
│                                                                          │
│  ACTIVE_LLM_PROVIDER=OPENROUTER  →  promotes to #1                      │
└──────────────────────────────────────────────────────────────────────────┘
```

OpenRouter 在 fallback chain 末位，当所有直连 provider 都不可用时，提供万能兜底。
通过 `ACTIVE_LLM_PROVIDER=OPENROUTER` 可随时将其提升为首选。

---

## 与 OpenClaw TypeScript SDK 的对应关系

| OpenClaw SDK (TypeScript) | BOT100 实现 (Python) |
|--------------------------|---------------------|
| `new OpenRouter({ apiKey })` | `LLMProviderRegistry.from_config()` |
| `client.callModel()` | `registry.call()` |
| `result.getTextStream()` | `registry.call_stream()` |
| `tool({ name, inputSchema })` | `tool_inventory.json` + `ToolConfig` |
| `stopWhen: [stepCountIs(10)]` | `max_turns: 5` in `llm_config.json` |
| `fromChatMessages()` / `toChatMessage()` | `_normalize_openai_response()` |
| Dynamic Parameters (`ctx => model`) | `provider.model = "..."` runtime swap |

---

## 参考资源

- **API Keys**: https://openrouter.ai/settings/keys
- **模型列表**: https://openrouter.ai/models
- **API 文档**: https://openrouter.ai/docs/api-reference
- **用量统计**: https://openrouter.ai/activity
