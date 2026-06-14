# IEVBP 口腔种植体集中带量采购政策研究

## 项目概述

**项目ID**: `ievbp-dental-implant-v2`  
**Expert**: IEVBP (Expert Council v4.0)  
**研究方法**: 间断时间序列 (ITS) 分段回归  
**研究问题**: 口腔种植体集中带量采购政策在各省份实施后，对种植牙价格、采购量、市场结构等维度的即时效应和趋势变化效应如何？

## 项目状态

### 当前阶段: S1_SCRAPING (政策文件爬取)

**状态**: 待启动  
**负责人**: E2 Collector (真裂变并行执行)

### 已完成阶段
- ✅ **S0_SCOPE_CONFIRMATION**: 政策研判与范围确认

### 待完成阶段
- 🔄 **S1_SCRAPING**: 政策文件爬取 (当前阶段)
- ⏳ **S2_CLEANING**: HTML清洗与文本标准化
- ⏳ **S3_LLM_EXTRACTION**: LLM结构化字段提取

### 已禁用阶段 (用户要求停止在政策清洗环节)
- ⏸️ **S4_DATABASE_CONSTRUCTION**: 数据库构建 (已禁用)
- ⏸️ **S5_ITS_MODELING**: ITS模型构建与估计 (已禁用)
- ⏸️ **S6_VISUALIZATION**: 可视化与图表生成 (已禁用)
- ⏸️ **S7_REPORT**: 研究报告撰写 (已禁用)

**范围说明**: 由于用户未提供集采的真实定量数据，本项目仅执行政策文本处理阶段(S0-S3)，不执行后续的定量数据分析阶段(S4-S7)。

## 快速启动

### 1. 启动 S1_SCRAPING (政策文件爬取)

```bash
# 进入项目目录
cd "$BOT100_HOME/.agents/skills/prospec/projects/ievbp-dental-implant-v2"

# 设置 API 密钥 (如果需要)
export MODELARTS_KEY="your-api-key-here"

# 启动第一批次爬取 (北京、天津、河北、山西、内蒙古、辽宁)
python start_s1_scraping.py --batch 1

# 启动所有批次 (1-6)
python start_s1_scraping.py --all

# 模拟运行 (不实际调用API)
python start_s1_scraping.py --batch 1 --dry-run
```

### 2. 监控进度

```bash
# 查看爬取进度
cat scrape_progress.json

# 查看日志
cat log.md

# 查看当前状态
python -c "import json; print(json.dumps(json.load(open('harness.json'))['stages'][1], indent=2))"
```

### 3. 手动推进阶段

每个阶段完成后，需要手动更新 `harness.json` 中的状态并触发下一个阶段：

```bash
# 完成 S1_SCRAPING 后
python -c "
import json, datetime
with open('harness.json', 'r') as f:
    harness = json.load(f)
for stage in harness['stages']:
    if stage['id'] == 'S1_SCRAPING':
        stage['status'] = 'completed'
        stage['passes'] = True
        stage['completed_at'] = datetime.datetime.now().isoformat()
    elif stage['id'] == 'S2_CLEANING':
        stage['status'] = 'in_progress'
        stage['started_at'] = datetime.datetime.now().isoformat()
with open('harness.json', 'w') as f:
    json.dump(harness, f, indent=2)
print('S1 完成，S2 启动')
"
```

## 项目结构

```
ievbp-dental-implant-v2/
├── spec.md                    # 研究规格书
├── harness.json               # ProSpec harness 配置
├── handoff.md                 # 跨session交接文档
├── log.md                     # 项目日志
├── scope_report.md            # 政策范围确认报告
├── region_list.json           # 32个目标省份/地区列表
├── start_s1_scraping.py       # S1阶段启动脚本
├── README.md                  # 本文件
└── data/                      # 数据目录
    └── raw/                   # 原始政策文件 (S1产出)
        ├── beijing/
        │   └── beijing.md
        ├── tianjin/
        │   └── tianjin.md
        └── ...
```

## Expert Council 架构

| 专家 | 执行机制 | 负责阶段 | 描述 |
|------|----------|----------|------|
| **E1 Strategist** | 角色切换 | S0 | 策略师 - 需求感知与检索策略 |
| **E2 Collector** | 真裂变 | S1-S3 | 采集器 - 省级并行爬取 + 清洗 |
| **E3 DataArchitect** | 角色切换 | S4 | 数据架构师 - 建库与接口 |
| **E4 Analyst** | 角色切换 | S5-S7 | 分析师 - 汇总与报告 |
| **E5 Supervisor** | 真裂变 | 全局 | 监管者 - 知识注入质检 |

## 批次配置

32个省份分6个批次并行处理：

| 批次 | 省份 |
|------|------|
| 1 | 北京、天津、河北、山西、内蒙古、辽宁 |
| 2 | 吉林、黑龙江、上海、江苏、浙江、安徽 |
| 3 | 福建、江西、山东、河南、湖北、湖南 |
| 4 | 广东、广西、海南、重庆、四川、贵州 |
| 5 | 云南、西藏、陕西、甘肃、青海、宁夏 |
| 6 | 新疆、新疆兵团 |

**并行配置**:
- 批次大小: 6个省份
- 最大并发爬取: 5个
- 请求间隔: 3秒
- LLM模式: 批次内串行

## 监督机制

**E5 Supervisor** 介入模式:
- **Pre-brief**: 阶段开始前生成 advisory 建议
- **Mid-check**: 每批次完成后抽检 (batch_complete)
- **Post-review**: 阶段完成后完整评审

**知识注入来源**:
- `knowledge/LEARNINGS.md` - 历史学习经验
- `knowledge/ERRORS.md` - 错误日志
- `knowledge/failure_logs.json` - 失败记录
- `knowledge/cleaning_playbook.md` - 清洗指南

## 熔断机制

**触发条件**: `retry_count >= max_retries` 且 Evaluator FAIL

**处理流程**:
1. 状态置为 `blocked_needs_human`
2. 通过 `OmniNotifier.escalate()` 推送 Telegram + 飞书通知
3. 停止执行，等待人工介入

**各阶段最大重试次数**:
- S0: 2次
- S1: 3次
- S2: 2次
- S3: 3次
- S4: 2次
- S5: 3次
- S6: 2次
- S7: 2次

## 产出物清单

### S1_SCRAPING
- `data/raw/{province}/{province}.md` - 每省政策原文Markdown
- `scrape_progress.json` - 爬取进度追踪器
- `scrape_log.json` - 爬取日志

### S2_CLEANING
- `data/raw/{province}/{province}.md` - 清洗后的Markdown

### S3_LLM_EXTRACTION
- `policy_fields.json` - 结构化提取结果
- `policy_fields.csv` - CSV副本
- `extraction_schema.json` - 提取维度定义
- `extraction_coverage.md` - 覆盖率矩阵
- `policy_fields_completed.json` - 搜索补全后的完整数据集
- `completion_conflicts.json` - 补全冲突隔离
- `completion_report.md` - 搜索补全报告

### S4_DATABASE_CONSTRUCTION
- `analysis_db.sqlite` - 分析用SQLite数据库
- `panel_data.csv` - ITS面板数据
- `schema_design.md` - Schema设计文档
- `data_profile_s4.json` - 脱水检查报告

### S5_ITS_MODELING
- `regression_results.csv` - 回归系数表
- `model_diagnostics.md` - 模型诊断检验

### S6_VISUALIZATION
- `its_plot.png` - ITS主趋势图 (300DPI, 12×6in)
- `effect_decomposition.png` - 政策效应分解图
- `sensitivity.png` - 敏感性分析图

### S7_REPORT
- `final_report.md` - 完整实证研究报告
- `appendix/` - 附录目录

## 故障排除

### 常见问题

1. **API密钥错误**
   ```
   export MODELARTS_KEY="your-api-key"
   ```

2. **网络连接问题**
   - 检查代理设置
   - 增加请求间隔时间

3. **文件权限问题**
   ```
   chmod +x start_s1_scraping.py
   ```

4. **Python依赖缺失**
   ```
   pip install -r requirements.txt
   ```

### 调试模式

```bash
# 详细日志
python start_s1_scraping.py --batch 1 --dry-run

# 查看中间文件
ls -la data/raw/beijing/
cat data/raw/beijing/beijing.md
```

## 联系与支持

如有问题，请参考:
- `handoff.md` - 最新交接状态
- `log.md` - 详细执行日志
- `knowledge/ERRORS.md` - 历史错误记录

**项目创建时间**: 2026-04-08  
**最后更新**: 2026-04-08  
**状态**: S1_SCRAPING 待启动