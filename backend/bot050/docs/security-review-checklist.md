# BOT050 — 安全与鲁棒性审查清单（路径索引）

仓库根目录：`BOT050/`（本文件：`docs/security-review-checklist.md`）。

用途：对照代码做加固或发布前检查；路径均为相对仓库根的路径。

---

## 认证与暴露面

- [ ] 全站无认证（若暴露非本机需补齐）：`backend/src/bot050/api/main.py`、各 `backend/src/bot050/api/routes/*.py`
- [ ] 前端预留鉴权头：`frontend/src/api/client.ts`
- [ ] 监听地址与端口：`backend/src/bot050/config.py`（`http_host`、`http_port`）

## CORS

- [ ] 固定开发白名单（生产建议 env 驱动）：`backend/src/bot050/api/main.py`（`CORSMiddleware`）

## OpenAPI / 文档面

- [ ] 默认 `/docs`、`/openapi.json`（公网部署需关闭或保护）：`backend/src/bot050/api/main.py`（`create_app`）

## 机密与配置

- [ ] 环境变量与 `.env`：`backend/src/bot050/config.py`
- [ ] 配置说明：`README.md`

## LLM 与 Agent

- [ ] Agent 客户端与 Key：`backend/src/bot050/api/routes/agent.py`
- [ ] GLM 请求与流：`backend/src/bot050/agents/glm_client.py`
- [ ] Agent 抽象：`backend/src/bot050/agents/client.py`
- [ ] LLM 错误 → HTTP：`backend/src/bot050/api/errors.py`、`backend/src/bot050/llm/errors.py`

## 上传体大小与一致性

- [ ] 附件 50MB 上限（对齐参考）：`backend/src/bot050/api/routes/attachments.py`
- [ ] 文档上传（需与附件策略统一上限/流式）：`backend/src/bot050/api/routes/documents.py`
- [ ] 场景 ingest 读整文件：`backend/src/bot050/api/routes/scenes.py`（`ingest_into_scene`、`ingest_into_scene_stream`）

## 路径与信息泄露

- [ ] `DocumentRead` 含 `file_path`（对外 API 是否应隐藏）：`backend/src/bot050/api/schemas/documents.py`
- [ ] 文档上传与返回：`backend/src/bot050/api/routes/documents.py`
- [ ] 附件下载路径拼接：`backend/src/bot050/api/routes/attachments.py`
- [ ] 附件模型与仓储：`backend/src/bot050/persistence/models.py`、`backend/src/bot050/persistence/repositories/attachments.py`
- [ ] 附件表迁移：`backend/src/bot050/persistence/migrations/0016_attachments.sql`

## SQL / 动态片段

- [ ] `groups` 动态 `UPDATE` 列（确认为固定列名）：`backend/src/bot050/persistence/repositories/groups.py`
- [ ] 其它 `execute`：`backend/src/bot050/persistence/repositories/*.py`、`backend/src/bot050/api/routes/documents.py`、`backend/src/bot050/api/routes/narratives.py`、`backend/src/bot050/api/routes/ingestion.py`
- [ ] 基类中带表名查询：`backend/src/bot050/persistence/repositories/base.py`

## 并发与 DuckDB

- [ ] 每请求 cursor：`backend/src/bot050/api/dependencies.py`
- [ ] 应用生命周期建连：`backend/src/bot050/api/main.py`（`lifespan`）
- [ ] 连接实现：`backend/src/bot050/persistence/db.py`

## 错误与请求追踪

- [ ] 统一错误体与 500 兜底：`backend/src/bot050/api/main.py`、`backend/src/bot050/api/errors.py`
- [ ] Request ID 中间件：`backend/src/bot050/api/middleware.py`

## 前端 XSS（维持策略）

- [ ] Chat Markdown（无 `dangerouslySetInnerHTML` / 无 `rehype-raw`）：`frontend/src/chat/MarkdownRenderer.tsx`

## 公开配置接口

- [ ] `GET /api/config`：`backend/src/bot050/api/routes/config.py`

## 产品边界与架构说明

- [ ] 约束与接口：`BOT_MANIFEST.json`
- [ ] 交接与设计（按需对照）：`docs/AGENT_HANDOFF.md`、`docs/superpowers/specs/2026-04-25-bot050-policy-graph-design.md`

---

## 修订记录

| 日期 | 说明 |
|------|------|
| 2026-04-28 | 初版：安全与鲁棒性审查路径索引 |
