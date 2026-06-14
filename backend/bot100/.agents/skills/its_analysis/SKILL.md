---
name: its_analysis
description: "间断时间序列分析 (Interrupted Time Series, ITS) 统计建模与可视化。接受干预节点和时序 CSV 数据，输出回归报告（P-value, CI, R²）和 matplotlib 图表。"
trigger: "on-demand | User says 'run ITS', '运行时间序列分析', 'ITS回归' | worker_daemon action='run_its_analysis'"
entry_point: "python3 src/its_engine.py --csv <file.csv> --intervention <YYYY-MM> [--output data/reports/]"
outputs: "data/reports/{analysis_name}_regression.csv | data/reports/{analysis_name}_plot.png"
dependencies: ["statsmodels", "pmdarima", "pandas", "numpy", "matplotlib", "seaborn"]
---

# ITS Analysis Skill

## 概述
对政策干预效应进行间断时间序列分析（ITS），量化政策实施前后指标变化的统计显著性。

## 模型规范

### 经典 ITS 分段线性回归 (Segmented Regression)
```python
Y_t = β₀ + β₁·T + β₂·X_t + β₃·(T·X_t) + ε_t

# β₀: 干预前基线水平
# β₁: 干预前时间趋势（斜率）
# β₂: 干预后水平即时变化（level change）
# β₃: 干预后趋势变化（slope change）
# T:  时间序列 (1, 2, 3, ...)
# X:  干预指示变量 (0=干预前, 1=干预后)
```

### 输入要求
| 字段 | 类型 | 说明 |
|------|------|------|
| `date` | str (YYYY-MM) | 时间列 |
| `outcome` | float | 结果变量（如价格指数、政策覆盖率） |
| `intervention` | int (0/1) | 干预指示变量 |

### 输出规范
1. **回归报告 CSV**: 含系数 (β₀-β₃)、标准误、t值、P-value、95% CI
2. **可视化图表 PNG**: 
   - 散点图 + 分段拟合线
   - 干预点垂直虚线标注
   - 轴标签 + 图例 + 数据来源脚注
   - 300 DPI, 图幅 12×6 inches
3. **统计摘要**: R², AIC, Durbin-Watson 自相关检验

## 使用方法
```bash
source venv/bin/activate
python3 src/its_engine.py \
  --csv data/parsed/drug_prices_2015_2025.csv \
  --intervention 2020-01 \
  --outcome price_index \
  --output data/reports/
```

## 集成点
- 接收 `pdf_extraction` → CSV 汇总后的数据
- 可视化结果通过 `omni_channel` 分发到 Telegram/飞书/小红书
- 分析参数和结果记录到对应的 nano-spec `doc.md`
