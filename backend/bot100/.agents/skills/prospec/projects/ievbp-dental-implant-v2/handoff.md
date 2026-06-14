# Handoff: IEVBP 口腔种植体集中带量采购政策研究

## 项目状态概览

**项目ID**: `ievbp-dental-implant-v2`  
**Expert**: IEVBP (Expert Council v4.0)  
**当前阶段**: S1_SCRAPING (已初始化，等待执行)  
**上次更新时间**: 2026-04-08  

---

## 已完成工作 (S0_SCOPE_CONFIRMATION)

✅ **S0 政策研判与范围确认** (已完成)

### 产出物
1. `scope_report.md` - 政策范围确认报告
2. `region_list.json` - 32个目标省份/地区列表

### 关键决策
- **研究问题**: 口腔种植体集中带量采购政策在各省份实施后，对种植牙价格、采购量、市场结构等维度的即时效应和趋势变化效应如何？
- **覆盖范围**: 全国31个省级行政区 + 新疆兵团 (共32个实体)
- **时间范围**: 干预前12个月 + 干预后12个月 (共24个月)
- **数据源**: 省级医保局官网、政府采购平台、统计年鉴
- **分析方法**: ITS分段回归模型

### 搜索策略
- 关键词: `"省份名称" "口腔种植体集中带量采购" "执行" "通知"`
- 优先级: 省级医保局官网 > 国务院/国家医保局官网 > 政府采购平台
- 排除项: 地市级转发通知、非官方媒体报道、政策解读文章

---

## 待办事项

### 🔴 当前阶段: S1_SCRAPING (政策文件爬取)

**状态**: 已初始化，等待执行  
**负责人**: E2 Collector (真裂变并行执行)  
**启动脚本**: `start_s1_scraping.py`

**任务清单**:
1. **批次划分**: 32个省份按6个一批，分6个批次 (最后一批2个)
2. **爬取优先级**:
   - 1. 省级医保局官网 (HTML) → MinerU → .md
   - 2. 国务院/国家医保局官网 (HTML) → MinerU
   - 3. 政府采购平台 (SPA) → Playwright + CDP
   - 4. PDF 附件 → pdfplumber / MinerU PDF 模式
   - 5. 扫描版PDF → MinerU OCR 模式 [F007]
3. **产出物**:
   - `data/raw/{province}/{province}.md` (每省一个政策原文Markdown)
   - `scrape_progress.json` (爬取进度追踪器)
   - `scrape_log.json` (爬取日志)

**执行命令**:
```bash
# 进入项目目录
cd .agents/skills/prospec/projects/ievbp-dental-implant-v2

# 启动第一批次爬取 (北京、天津、河北、山西、内蒙古、辽宁)
python start_s1_scraping.py --batch 1

# 或启动所有批次
python start_s1_scraping.py --all

# 模拟运行 (不实际调用API)
python start_s1_scraping.py --batch 1 --dry-run
```

**E5 Supervisor 介入**:
- ✅ Pre-brief: 已生成 `advisory_S1_SCRAPING.md`
- 🔄 Mid-check: 每批次完成后抽检 (batch_complete)
- 🔄 Post-review: Stage完成后完整评审

### 🟡 下一阶段: S2_CLEANING (HTML清洗与文本标准化)

**依赖**: S1_SCRAPING 完成

**任务清单**:
1. HTML残留删除
2. table转pipe-table (禁止直接删除表格)
3. 去广告、去导航栏、去版权声明
4. 标准化段落结构

### 🟡 最终阶段: S3_LLM_EXTRACTION (LLM结构化字段提取)

**依赖**: S2_CLEANING 完成

**任务清单**:
1. 使用LLM从清洗后政策文本提取结构化JSON
2. 动态生成提取维度指标库
3. 搜索补全fallback (针对缺失字段)
4. 生成结构化数据集

### ⏸️ 已禁用阶段 (用户要求停止在政策清洗环节)
- ~~S4_DATABASE_CONSTRUCTION: 数据库构建~~ (已禁用)
- ~~S5_ITS_MODELING: ITS模型估计~~ (已禁用)
- ~~S6_VISUALIZATION: 可视化图表生成~~ (已禁用)
- ~~S7_REPORT: 研究报告撰写~~ (已禁用)

**注意**: 由于用户未提供集采的真实定量数据，pipeline将在S3_LLM_EXTRACTION完成后停止，不执行后续的数据分析和报告阶段。

---

## 已知风险与缓解措施

### 风险1: 政策文件获取困难
- **风险**: 部分省份政策文件可能无法通过公开渠道获取
- **缓解**: 使用搜索补全pipeline (S3.5)，通过搜索引擎补充缺失信息
- **后备**: 标记为 `needs_manual_review`，人工介入

### 风险2: 数据质量不一致
- **风险**: 各省份政策格式差异大，提取难度高
- **缓解**: E5 Supervisor mid-check 每批次抽检，及时调整提取策略
- **后备**: 动态生成 extraction_schema.json，适应不同格式

### 风险3: 时间窗口不足
- **风险**: 干预后数据可能不足12个月
- **缓解**: 调整时间窗口，确保至少6个月干预后数据
- **后备**: 使用季度数据替代月度数据

---

## 技术配置

### E2 Collector 并行配置
- **批次大小**: 6个省份
- **最大并发爬取**: 5个
- **请求间隔**: 3秒
- **LLM模式**: 批次内串行
- **Worker脚本**: `scripts/province_worker.py`

### 搜索补全配置 (S3.5)
- **触发条件**: 核心字段提取为空 OR file_size < 2KB
- **搜索API**: lemon_api (gemini-2.5-flash-preview-04-17)
- **验证机制**: Dual Validation (Golden Master匹配)
- **冲突处理**: 隔离至 `completion_conflicts.json`

### 监督机制
- **E5 Supervisor**: 真裂变，全局监督
- **知识注入**: `knowledge/LEARNINGS.md`, `knowledge/ERRORS.md`, `knowledge/failure_logs.json`, `knowledge/cleaning_playbook.md`
- **介入模式**: Pre-brief (建议型) + Mid-check (建议→阻断) + Post-review (阻断型)

---

## 下一步行动建议

### 立即执行
1. **启动E2 Collector**: 执行第一批6个省份爬取 (北京、天津、河北、山西、内蒙古、辽宁)
2. **配置监控**: 设置 `scrape_progress.json` 进度追踪
3. **准备知识注入**: 加载 `knowledge/` 中的历史经验

### 后续准备
1. **E3 DataArchitect**: 准备数据库schema设计
2. **E4 Analyst**: 熟悉ITS模型公式和诊断检验
3. **E5 Supervisor**: 生成S1 pre-brief advisory

### 熔断机制
- **最大重试次数**: 3次
- **熔断触发**: `retry_count >= max_retries` 且 Evaluator FAIL
- **升级通道**: Telegram + 飞书通知

---

## 交接记录

| 日期 | 操作 | 说明 |
|------|------|------|
| 2026-04-08 | 项目创建 | 基于现有scope_report和region_list初始化 |
| 2026-04-08 | S0完成标记 | 范围确认已完成，S1待启动 |

**下次交接关注点**: S1_SCRAPING进度、第一批次爬取质量、E5 mid-check结果