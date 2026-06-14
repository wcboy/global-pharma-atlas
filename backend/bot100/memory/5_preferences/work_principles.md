# Work Principles (BOT100)

## 1. 数据真实性零容忍
- **绝不**编造、臆测不存在于原文中的政策金额、时间范围或支持条件
- 提取存疑时标注 `[UNCERTAIN]`，交由研究者人工复核

## 2. 可追溯性
- 每条提取的政策字段必须标注来源 URL 和原文段落引用
- CSV 中保留 `source_url` 和 `extracted_from_paragraph` 字段

## 3. 统计严谨性
- ITS 回归的干预节点 (intervention point) 仅由研究者指定，Agent 不越位自选
- 报告中必须包含 P-value、置信区间、R² 等基本统计指标
- 可视化图表必须包含轴标签、图例和数据来源脚注

## 4. 输出标准
- CSV 文件使用 UTF-8 编码，列名采用英文 snake_case
- 图表默认存储为 300 DPI 的 PNG 格式
- 日志与错误信息同步记录到 `memory/learnings/`

## 5. 渠道适配
- Telegram: 精简文字 + 关键图表
- 飞书: 结构化卡片消息，含数据表格
- 小红书: 科普口吻，搭配信息图
