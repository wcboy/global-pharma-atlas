# IEVBP 框架强化升级 v5.0 — "弱模型可复现"

## Background

IEVBP Expert Council v4.1 在实际运行中暴露了一个系统性缺陷：**当前框架对执行 Agent 的模型能力有隐性的高要求**。具体表现为：

1. 关键决策逻辑以自然语言描述，依赖模型"理解"而非代码"执行"
2. Stage 间的 I/O 契约是隐式的，格式错误无法被自动捕获
3. E5 Supervisor 的检查项过多且手段模糊，弱模型无法有效执行
4. 政策类型分类（集采执行 vs 价格规范 vs 接续采购）未固化为代码
5. 框架模板与项目实例数据耦合在同一个 `pipeline.json` 中
6. 各 Stage 的执行步骤分散在 markdown 叙述中，无硬性执行顺序

### 诱因事件

- ERR-021/022: 6 个省份的非 VBP 文件（价格规范/治理类）被 E2 采集并通过 E5 审核
- neimenggu 接续采购文件被错误分类为第一轮集采
- 多次运行中，弱模型（deepseek-v3.2 级别）无法独立跑通 S1→S3

## Goals

- **G1**: 实现"换一个集采品种仍能快速跑通全流程"的通用化
- **G2**: 将弱模型（Flash/DS-v3 级别）的独立执行成功率从 ~30% 提升至 ≥80%
- **G3**: 消除政策类型误判（ERR-021/022 类似事故归零）
- **G4**: E5 的质量审计从"凭感觉检查"升级为"运行脚本 + 解读报告"

## Scope

### In Scope

1. **TF-01**: 标题过滤器 (`policy_title_filter.py`) — 三级分类引擎
2. **TF-02**: 决策下沉 — 将 E2 collector 中的自然语言决策逻辑重构为 Python 函数
3. **TF-03**: 模板/实例分离 — `pipeline_template.json` + `project_config.json`
4. **TF-04**: I/O Schema 契约 — 每个 Stage 的输入/输出定义 JSON Schema
5. **TF-05**: Checklist 遥控器 — `checklist_{stage_id}.json` + E5 独占维护协议
6. **TF-06**: E5 检查脚本化 — K1~K5/M1~M5 各对应一个可执行检查函数

### Out of Scope

- ❌ 运行具体项目的爬虫代码（本任务只做框架优化）
- ❌ UI/可视化（属于 E4 的 TBD 工作）
- ❌ 新增 Expert Council 成员（v6.0 再考虑）
- ❌ Province Worker 的并发参数调优

## Dependencies

- [x] ERR-022 的 6 个非 VBP 文件已删除 (2026-04-09)
- [x] E3 DataArchitect 的建库方法论已验证通过 (2026-04-08)
- [ ] 无外部依赖（纯框架代码重构）

## Resources

- IEVBP Expert Council 架构: `EXPERT.md`, `pipeline.json`, `criteria.json`
- 子专家定义: `council/E{1-5}_*.md`
- 知识库: `knowledge/LEARNINGS.md`, `knowledge/ERRORS.md`
- 参考实现: `projects/ievbp-dental-implant/src/e3_data_architect/`
