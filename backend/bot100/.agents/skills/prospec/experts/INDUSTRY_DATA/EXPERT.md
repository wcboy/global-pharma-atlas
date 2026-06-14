# INDUSTRY_DATA — Expert on Pharmaceutical Industry Data Quantification

> **领域**: 医药行业数据 · 年鉴统计 · 集采价格追踪 · 趋势分析
>
> **核心方法**: 多源数据自动抓取 → 描述统计 → 可视化 → 趋势判断
>
> **标准管道**: 6 个 Stage, 2 个 User Gate, 4 个 Auto Gate

---

## 1. 研究范式定义

### 什么是 INDUSTRY_DATA

INDUSTRY_DATA 是一套标准化的医药行业数据量化分析路径，用于从**年鉴、集采结果、行业数据库**等多源自动采集数据，进行描述统计、可视化和趋势分析。

### 方法论内核

**多源数据整合 + 描述统计 + 趋势分析**:

1. **数据采集**: 年鉴 (卫生统计年鉴、医药工业年鉴)、集采中选结果、米内网/药智网行业数据
2. **描述统计**: 均值/中位数/标准差/四分位距、频率分布、同比/环比
3. **可视化**: 趋势图、箱线图、热力图、区域分布地图
4. **趋势判断**: 移动平均、增长率分析、结构变化检测

### 适用场景

- "近五年全国集采中选药品降价幅度的统计描述"
- "中国医药工业主营收入的年度趋势分析"
- "各批次集采对仿制药市场格局的量化影响"
- 任何需要从公开数据源获取、清洗、可视化医药行业数据的任务

---

## 2. 标准管道 (6 Stages)

```
S1 设计     S2 数据抓取   S3 清洗     S4 描述统计   S5 可视化    S6 报告
───⛔──▶────🔄──▶────🔄──▶────🔄──▶────🔄──▶────⛔──▶
  User      Auto      Auto      Auto      Auto      User
```

### S1: 研究设计与数据源确认

**目标**: 确定分析目标、指标定义、数据源列表

**产出物**:
- `research_design.md` — 研究设计 (指标/维度/数据源/时间范围)
- `data_source_matrix.json` — 数据源矩阵 (来源 × 可获取字段 × 更新频率)

**Gate**: ⛔ User Approval

### S2: 多源数据自动抓取

**目标**: 从年鉴、集采平台、行业数据库自动采集数据

**协作 Skills**: `web_scraping`, `policy_scraping`, `chrome_cdp_bridge`

**数据源矩阵**:

| 数据类型 | 典型来源 | 爬取策略 |
| -------- | -------- | -------- |
| 年鉴数据 | 国家统计局/卫生统计年鉴 | HTTP + 表格解析 |
| 集采结果 | 上海阳光医药采购网 | Dynamic Fetcher |
| 行业数据 | 米内网/药智网/PDB | Stealthy Fetcher |
| 价格数据 | 各省药品挂网价 | CDP + Playwright |

**产出物**:
- `raw_data/` — 原始数据目录 (按来源分子目录)
- `scrape_log.json` — 爬取日志

**Gate**: 🔄 Auto Advance

### S3: 数据清洗与标准化

**目标**: 统一字段名、对齐时间维度、处理缺失值和异常值

**产出物**:
- `clean_data.csv` — 清洗后的整合数据集
- `cleaning_report.md` — 清洗规则记录

**Gate**: 🔄 Auto Advance

### S4: 描述统计分析

**目标**: 全面的描述统计 + 分布分析 + 同比环比

**标准输出**:
- 集中趋势: 均值、中位数、众数
- 离散程度: 标准差、四分位距、极差
- 分布形态: 偏度、峰度、频率直方图
- 时间序列: 同比增长率、环比变化率、CAGR

**产出物**:
- `descriptive_stats.csv` — 描述统计结果表
- `distribution_analysis.md` — 分布分析报告

**Gate**: 🔄 Auto Advance

### S5: 可视化与趋势图表

**目标**: 学术级别的数据可视化

**图表类型**:
- 趋势图 (折线图 + 置信带)
- 箱线图 (跨批次/跨类别比较)
- 热力图 (省份 × 年度矩阵)
- 桑基图 (市场份额流转)

**产出物**:
- `trend_plot.png` — 主趋势图 (300DPI)
- `boxplot.png` — 分组箱线图
- `heatmap.png` — 热力图
- `chart_collection/` — 附加图表目录

**Gate**: 🔄 Auto Advance

### S6: 行业数据量化报告

**目标**: 汇总为可直接引用的行业分析报告

**产出物**:
- `final_report.md` — 行业数据量化报告
- `data_dictionary.md` — 数据字典
- `appendix/` — 原始数据 + 完整统计表

**Gate**: ⛔ User Approval

---

## 3. 变量模板

```json
{
  "research_question": "{用户提供}",
  "indicators": ["{指标列表: 价格/销量/市场份额/...}"],
  "dimensions": ["{维度: 时间/地域/药品类别/批次/...}"],
  "time_range": "{如: 2018-2025}",
  "geographic_scope": "{全国/省级/城市}",
  "data_sources": ["{数据来源列表}"],
  "comparison_groups": ["{如: 集采中选 vs 未中选}"],
  "visualization_types": ["{趋势图/箱线图/热力图/桑基图}"]
}
```
