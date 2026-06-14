# Memory Index — MECE Dispatcher (BOT100)

> **用途**: BOT100 顶级记忆导航索引，Agent 每次 session 启动时加载。
> 本文件与各子目录的 `INDEX.md` **不重复** — 子目录索引管理本层文件，本文件负责跨分类调度。
>
> 仿照 OpenClaw 主系统 MECE 5-category 记忆体架构规划。

**Created**: 2026-04-01  
**Architecture**: MECE 5-category + daily logs + learnings + archive
**Last updated**: 2026-05-13

---

## 📊 Quick Stats

| Category | Files | Description | Last Updated |
|----------|-------|-------------|--------------|
| `0_daily_logs/` | (运行时生成) | 会话日志、调试记录、每日发现 | — |
| `1_core_knowledge/` | 2 + INDEX | 领域基础知识：科技政策体系、ITS 方法论、药物经济学 | 2026-05-13 |
| `2_projects/` | (运行时生成) | 活跃项目：各数据源爬取进度、分析任务沉淀 | — |
| `3_methods_tools/` | 7 + INDEX | API 服务、爬虫工具链、Skills 路由、标准流程 | 2026-05-13 |
| `4_entities/` | 1 + INDEX | 跟踪的目标政策机构、数据源网站 | 2026-05-13 |
| `5_preferences/` | 5 + INDEX | 用户画像、模型策略、工作原则、纠错追踪、记忆治理 | 2026-05-13 |
| `learnings/` | 2 | LEARNINGS.md + ERRORS.md 自迭代记忆 | 2026-04-01 |
| `archive/` | 0 | 归档的旧日志、阶段报告 | — |

---

## 0 — Daily Logs (`0_daily_logs/`)

原始会话日志、调试记录、每日发现。

> 该目录在 BOT100 首次执行任务时自动生成（格式 `YYYY-MM-DD-HHMM.md`），模板中不预置。

---

## 1 — Core Knowledge (`1_core_knowledge/`)

领域基础知识沉淀 — 科技政策体系知识、ITS 统计方法论、政策分析框架。

→ **Sub-index**: [1_core_knowledge/INDEX.md](1_core_knowledge/INDEX.md)

> **扩展方向**: 可新增 `policy_analysis_framework.md` (政策分析理论)、`its_methodology.md` (ITS 方法论速查)

---

## 2 — Projects (`2_projects/`)

活跃项目文档 — 各爬取目标的进度追踪、数据质量记录、分析产出经验。

> 该目录在 BOT100 开展具体研究项目时按需生成，模板中不预置。

---

## 3 — Methods & Tools (`3_methods_tools/`)

API 服务、爬虫工具链、Skills 路由、标准操作流程。

→ **Sub-index**: [3_methods_tools/INDEX.md](3_methods_tools/INDEX.md)

> **预期内容**: `scraping_patterns.md` (反爬策略库)、`its_statsmodels_recipes.md` (ITS 代码食谱)、`channel_api_services.md` (Telegram/飞书/小红书 API 端点)

---

## 4 — Entities (`4_entities/`)

跟踪的目标政策发布机构与数据源站点。

→ **Sub-index**: [4_entities/INDEX.md](4_entities/INDEX.md)

> **预期内容**: `policy_sources.md` (政策数据源及更新频率)、`government_agencies.md` (相关政府机构)

---

## 5 — Preferences (`5_preferences/`)

用户画像、模型路由偏好、工作原则、纠错追踪与自我迭代。

→ **Sub-index**: [5_preferences/INDEX.md](5_preferences/INDEX.md)

| File | Description |
|------|-------------|
| `user_profile.md` | 服务对象画像（科研者/论文作者） |
| `work_principles.md` | 输出标准：科研严谨性、数据驱动 |
| `corrections.md` | 纠错日志 (Date / What I Got Wrong / Correct Answer / Status) |
| `self_improving.md` | Self-Improving Memory HOT Tier (Preferences / Patterns / Rules) |

---

## 📦 Learnings (`learnings/`)

自迭代记忆系统 — 运行时积累的经验教训与错误修复记录。

| File | Description |
|------|-------------|
| `LEARNINGS.md` | 最佳实践、知识盲区修补、模式沉淀 (`[LRN-YYYYMMDD-NNN]` 格式) |
| `ERRORS.md` | 错误追踪与复盘 (`[ERR-YYYYMMDD-NNN]` 格式) |

---

## 📦 Archive (`archive/`)

已归档的旧日志、阶段报告、历史快照。

> 暂空。日志积累超过 30 天后按周归档。

---

## 🔗 Cross-References

| From | To | Relationship |
|------|----|--------------|
| `IDENTITY.md` | **本文件** | Agent 启动时加载记忆索引 |
| `SOUL.md` | `5_preferences/work_principles.md` | 行为准则 → 输出标准 |
| `TOOLS.md` | `3_methods_tools/` / `config/tool_catalog.json` | 工具声明 → 使用细节 → 机器可读治理 |
| `learnings/LEARNINGS.md` | `5_preferences/self_improving.md` | 运行时经验 → 热提升 |

---

## 📝 Maintenance Notes

- **2026-04-01**: 初始架构创建 — 仿照 OpenClaw 主系统 MECE 5-category 规划协议
- **2026-05-13**: 补齐工具层级治理、药价/Policy Graph 上下文和记忆写入边界。
