# BOT050 — 安全与鲁棒性审查执行报告

承接 [`docs/security-review-checklist.md`](./security-review-checklist.md) 的逐项排查结果。本文记录哪些项目是「已修复」、哪些是「审计后判定无需改动」。

> 日期: 2026-04-28（批 A 完成时锚定）

---

## 一、本轮已修复（5 个 commit）

| Commit | 改动范围 | 触达清单条目 |
|---|---|---|
| `72baf92` | UX-1: `recorded_at` UTC 序列化 + 历史面板自动同步 | — (UX 修复，与安全无直接关联，但同期附带) |
| `1298b01` | Agent-1: solutions 新增 `source_doc_ids` + 提示词 | — (功能性增强) |
| `a2d905e` | **Sec-1**: env 驱动 CORS + 可选 OpenAPI | CORS / OpenAPI |
| `c7dc3a5` | **Sec-2**: 上传体上限统一 50MB + DocumentRead 隐藏 `file_path` | 上传体大小 / 路径泄露 |
| `6348af8` | **Sec-3**: 可选 Bearer 鉴权中间件 + 前端 `VITE_BOT050_API_TOKEN` | 鉴权 / 暴露面 |

### 可调环境变量（部署生产时按需设置）

```bash
# 鉴权（默认关）
BOT050_API_TOKEN=long-random-secret

# CORS（默认本机 vite 端口）
BOT050_CORS_ORIGINS=https://app.example.com,https://staging.example.com

# OpenAPI 暴露（默认开，供本地开发；生产建议关）
BOT050_ENABLE_OPENAPI=false

# 上传体上限（默认 50MiB）
BOT050_MAX_UPLOAD_BYTES=104857600
```

前端构建时设：

```bash
VITE_BOT050_API_TOKEN=long-random-secret
```

---

## 二、审计判定：无需改动

| 清单条目 | 文件 | 判定 |
|---|---|---|
| 监听地址默认 `127.0.0.1` | `backend/src/bot050/config.py` | ✅ 已经是默认值 |
| 前端预留鉴权头钩子 | `frontend/src/api/client.ts` | ✅ `defaultHeaders` 字段已就绪；本轮接通到 `VITE_BOT050_API_TOKEN` |
| Agent 客户端与 Key | `backend/src/bot050/api/routes/agent.py`、`agents/glm_client.py` | ✅ Key 走 env (`BOT050_LLM_API_KEY`)，不写日志，不入数据库 |
| LLM 错误 → HTTP 体 | `backend/src/bot050/api/errors.py`、`llm/errors.py` | ✅ 已有 502/503/504 映射，traceback 不外泄 |
| 附件下载路径拼接 | `backend/src/bot050/api/routes/attachments.py` | ✅ 仅按 `attachment_id` 走 repo，再用 `attachments_root + storage_path`，无 user-supplied path 组装 |
| `groups` 动态 `UPDATE` 列名 | `backend/src/bot050/persistence/repositories/groups.py` | ✅ 列名为代码内固定字面量，参数仍走 `?` 占位符 |
| 其它 repo `execute` | `backend/src/bot050/persistence/repositories/*.py` | ✅ 全部参数化，未发现拼接 SQL |
| 每请求 cursor | `backend/src/bot050/api/dependencies.py` | ✅ 已是 `conn.cursor()` per request |
| 应用生命周期建连 | `backend/src/bot050/api/main.py` (`lifespan`) | ✅ 单连接 + 启动时迁移，符合 DuckDB 单文件模式 |
| 统一错误体与 500 兜底 | `backend/src/bot050/api/main.py`、`api/errors.py` | ✅ 三类 handler 齐全 (`BOT050Error` / `RequestValidationError` / `Exception`) |
| Request ID 中间件 | `backend/src/bot050/api/middleware.py` | ✅ 纯 ASGI 实现，500-class 也能盖戳 |
| Markdown 无 raw HTML | `frontend/src/chat/MarkdownRenderer.tsx` | ✅ 未启用 `rehype-raw`、未使用 `dangerouslySetInnerHTML`，依赖 `react-markdown` 默认转义 |
| `GET /api/config` 暴露面 | `backend/src/bot050/api/routes/config.py` | ✅ 仅返回枚举 + `llm_provider` 字符串名（无 URL/Key） |

---

## 三、已知遗留 / 后续可关注项

下面是清单未覆盖、但本次审查同期发现的偏弱点，**不阻塞当前部署**，但建议后续单独切片处理：

1. **附件 sha256 不去重**: 上传同一份文件会得到两条 attachment 行。`attachments.py` 注释里已说明是有意为之（保持「我看到一个新文件」的 Agent 提示）；如果生产数据量增长可加可选去重。
2. **静态文件下载未带 `Cache-Control: private`**: 附件 / 文档下载走 `FileResponse`，目前未显式声明缓存策略；若放在 CDN/反代前要补。
3. **Agent SSE 长连接未限速**: 单 session 内多次问答可能被恶意客户端用作驻留连接；如启用鉴权（Sec-3）后影响有限，但仍可加超时上限。
4. **所有 datetime 字段统一 `UtcDatetime`**: 本轮只把 `RevisionRead.recorded_at` 与 `DocumentRead.uploaded_at` 切到 `UtcDatetime`；其它 `created_at` / `updated_at` 暂时保留 naive ISO，未在前端造成观测问题，可在 Cite 系列收尾时一并替换。

---

## 四、回归基线

- 后端测试: 535 → 545（+10）
- 前端测试: 145 → 147（+2）
- 全部绿。
