# IEVBP Cleaning Playbook (Learning Mode Outputs)

> 本文件由 ProSpec Learning Mode 自动维护，包含成功沉淀的清洗规则和算法碎片。

## 1. HTML 清洗规则 (v3.0 实战版)

### 1.1 HTML Table 转 Markdown Pipe-Table

**规则**: 绝不直接删除 `<table>` 标签。必须先解析表格结构，转换为 Markdown pipe-table 格式。

**失败教训**: 口腔种植体项目中山东/重庆的政策文件含大量 HTML 表格（价格分级表、品种汇总表），初版清洗脚本直接 strip 了 `<table>` 导致**关键价格数据丟失**。

**实现**: Python `re.sub` + `html.parser.HTMLParser` 解析表格行列，重建为 `| col1 | col2 |` 格式。

### 1.2 噪声标签清理

以下 HTML 标签可安全删除（不含有效政策信息）:
```
<div>, <span>, <nav>, <header>, <footer>,
<script>, <style>, <iframe>, <noscript>,
<aside>, <figure>, <figcaption> (保留 <img> src 信息)
```

### 1.3 网页噪声模式

常见的导航/广告/Cookie 文本模式（可用于 regex 过滤）:
```
政府信息公开|首页|English|无障碍|
关注微信|点击下载|下载PDF|
备案号|版权所有|技术支持|
```

### 1.4 段落标准化

- 多个连续空行 → 单个空行
- `&nbsp;` → 空格
- `\r\n` → `\n`
- 保留 `#` 标题层级

## 2. LLM 提取架构 (实战经验)

### 2.1 Prompt Template 最佳实践

**占位符**: 使用 `__PLACEHOLDER__` 而非 `{variableName}`，避免 Python `str.format()` 与 JSON 花括号冲突。

**易混淆字段分离**:
- `issue_date` (发文日期) vs `effective_date` (执行/生效日期)
- `doc_number` (本省文号，如"粤医保发〔2023〕13号") vs 引用的国家文号 (如"医保发〔2022〕27号")
- `target_price` (单颗种植全流程调控价) vs 种植体中选价格/牙冠价格

**输出格式强制**:
```
请严格按以下 JSON 格式输出... 如果文件中未提及某字段，使用空字符串 ""，不要猜测。
```

### 2.2 API Provider 选择 (实测结果)

| Provider | Model | 结果 | 原因 |
|----------|-------|------|------|
| google-generativeai SDK | Gemini Flash | ❌ 失败 | API key 为空且 SDK 依赖复杂 |
| OpenRouter | deepseek-v3 | ❌ 失败 | `403: This model is not available in your region` |
| **ModelArts MaaS (华为云)** | **deepseek-v3.2** | ✅ 成功 | 稳定可用，需 `ssl.CERT_NONE` |

**ModelArts MaaS 接入要点**:
- 使用 `urllib.request` (标准库，零外部依赖)
- SSL Context: `ssl.create_default_context()` + `ctx.check_hostname = False` + `ctx.verify_mode = ssl.CERT_NONE`
- Timeout: 建议 120s（长文档解析耗时）
- API Key 位置: `api_services.md` → MODELARTS_KEY

### 2.3 上下文窗口与截断策略 (v2 实战更新 2026-04-07)

> ⚠️ **教训**: 首轮提取时截断阈值设为 12000 chars，导致 3 个大省（宁夏 14.4k、重庆 12.7k、湖南合并 15.9k）被截断，可能丢失尾部条款。

**正确做法**:
1. **先勘测文件大小分布**: `for d in */; do wc -c "$d"*.md; done | sort -rn`
2. **设截断阈值 = max_size × 1.3**: 如最大 14.4k → 阈值 ≥ 18.7k → 取整 20000
3. **考虑合并文件**: 部分省有补充目录（如湖南 11.8k + followup 4.1k = 15.9k），阈值须覆盖合并后大小
4. **max_tokens 配套提升**: 用户要求"完整提取原文"时，2000 tokens 不够输出长段，应设 4096
5. **留足余量**: deepseek-v3.2 支持 32k context。20k input + 1k system prompt + 4k output = 25k，仍有 7k 余量

**参数对照**:
| 参数 | v1 (失败) | v2 (成功) | 原因 |
|------|-----------|-----------|------|
| 截断阈值 | 12000 chars | 20000 chars | 覆盖最大文件 + 合并 |
| max_tokens | 2000 | 4096 | 容纳 verbatim 政策原文 |
| temperature | 0.05 | 0.05 | 保持不变, 低温防幻觉 |

### 2.4 覆盖率特征 (口腔种植体集采 32 省)

**v2 提取结果 (2026-04-07, deepseek-v3.2, 32/32 成功, 0 错误)**:

#### L1 元数据覆盖率

| 字段 | v1 覆盖率 | v2 覆盖率 | 说明 |
|------|-----------|-----------|------|
| title | — | 93% (30/32) | |
| issuing_authority | 84% | 96% (31/32) | 提升显著 |
| policy_type | 96% | 100% (32/32) | |
| issue_date | — | 96% (31/32) | |
| effective_date | 65% | 87% (28/32) | 提升显著 |
| doc_number | 34% | 59% (19/32) | 仍受限于源文档类型 |
| source_url | — | 6% (2/32) | 多数文件不含原文链接 |

#### L2 政策要点覆盖率

| 维度 | 覆盖率 | 分类 |
|------|--------|------|
| supervision (监督检查) | 87% (28/32) | 🟢 高覆盖 |
| procurement_cycle (采购周期) | 81% (26/32) | 🟢 高覆盖 |
| priority_use (优先使用) | 75% (24/32) | 🟢 高覆盖 |
| bundled_procurement (组套采购) | 65% (21/32) | 🟡 中覆盖 |
| tripartite_agreement (三方协议) | 56% (18/32) | 🟡 中覆盖 |
| settlement (货款结算) | 56% (18/32) | 🟡 中覆盖 |
| non_selected_listing (非中选挂网) | 50% (16/32) | 🟡 中覆盖 |
| price_control (调控价格) | 46% (15/32) | 🔴 低覆盖 (部分省份不在本文设定) |
| prepayment (医保预付) | 15% (5/32) | 🔴 低覆盖 (多数省无此条款) |
| surplus_retention (结余留用) | 9% (3/32) | 🔴 低覆盖 (极少数省创新条款) |
| reimbursement (医保报销) | 6% (2/32) | 🔴 低覆盖 (未纳入报销范围) |

**结论**:
1. `doc_number` 和 `source_url` 低覆盖是**结构性的**（源文档类型决定），不是提取质量问题
2. L2 低覆盖维度（prepayment/surplus/reimbursement）同样反映**政策事实**——种植体集采多数省份确实未设定预付/结余/报销条款
3. 覆盖率统计需区分 **source_gap**（file_size <2KB 的转发/公告类文件）和 **extraction_failure**（LLM 漏提）

### 2.5 防幻觉有效策略

| 策略 | 验证 |
|------|------|
| `temperature: 0.05` | ✅ 辽宁/四川等空文件正确返回全空 JSON，未填充虚假内容 |
| System prompt 含 "不要猜测, 用空字符串" | ✅ 0/32 省出现完全杜撰的内容 |
| 但: 新疆兵团 `issuing_authority` 仍幻觉为"内蒙古" | ⚠️ 需后处理交叉校验 province ↔ authority |

**结论**: 低温 + 显式空值指令对**整体字段**有效，但对**省份归属**类字段仍可能跨省混淆，需后处理校验。

## 3. 爬取策略 (实战版)

### 3.1 MinerU API 使用

- Token 有效期: 需定期刷新 (JWT，约 90 天)
- 对空白/极短返回 (<100 bytes) 需要自动触发替代 URL 重试
- 附件下载: MinerU 会解析文中的附件链接，但不保证下载成功

### 3.2 常见失败模式与修复

| 失败模式 | 出现省份 | 修复方法 |
|----------|---------|---------|
| URL 返回空白 | 浙江 | 切换到省医保局直达链接 |
| HTTP 404 | 山东 | 切换到下辖地级市转发版本 |
| JS 动态渲染平台 | (尚未触发) | Playwright + CDP fallback |
| 图片格式政策 | (尚未触发) | OCR / Vision-LLM |

### 3.3 URL 质量评分

优先级: 省级医保局官网 > 国家医保局 > 省政府采购平台 > 地市级转发 > 新闻媒体

## 4. 脱水插补算法 (Imputation Algorithms)

### 4.1 Search Fallback 补全

当 LLM 提取返回空值时的自动补全路径:
```
LLM 返回 "" → web_search("{省份} 口腔种植 集采 通知 文号") → 
取 top 3 结果摘要 → 拼接原文 → 二次 LLM 调用
```

二次仍失败则标记 `needs_manual_review`，不进行猜测。

## 5. 已知陷阱 (Known Pitfalls)

1. **新疆兵团 hallucination**: deepseek-v3.2 偶尔将兵团政策的 `issuing_authority` 幻觉为"内蒙古自治区医疗保障局"。需对 `province` 和 `issuing_authority` 做一致性校验。
2. **Python str.format + JSON**: 绝不使用 f-string 或 `.format()` 构造含 JSON 输出要求的 prompt，会导致 `KeyError`。
3. **CSV Excel 兼容**: 中文 CSV 必须加 UTF-8 BOM (`\xef\xbb\xbf`)，否则 Excel 乱码。

## 6. 搜索增强补全 (Search-Augmented Completion) — v1.0

> 新增于 2026-04-08，对应 pipeline S3.5 阶段。

### 6.1 适用场景

LLM 从源文档提取后，仍有字段为空。原因分三类：

| 分类 | 判定条件 | 处理路径 |
|------|---------|---------|
| **source_gap** | `file_size < 2KB` | 搜索省级原文→source upgrade |
| **extraction_gap** | 文档含信息但 LLM 漏提 | 调参重提→人工标注 |
| **search_candidate** | `file_size ≥ 2KB` 且字段确实缺失 | Search Completer 补全 |

**关键**: `source_gap` 的搜索补全是**数据源升级**，不是**字段填充**。新旧数据源必须保留各自的溯源信息。

### 6.2 Lemon API 联网搜索模型

**Provider**: Lemon API (OpenAI-compatible)
**Endpoint**: `https://new.lemonapi.site/v1`
**Model**: `gemini-2.5-flash-preview-04-17` (带 Search Grounding)
**API Key**: 从 `api_services.md` → LEMON_SEARCH_KEY 读取

**为何选 Lemon 而非 Google 官方 Gemini SDK**:
- Google `google-generativeai` SDK 需手动开启 `tools=[{"google_search_retrieval": {}}]`，依赖复杂
- Lemon 代理的 `-search` 模型内置联网搜索，OpenAI 格式即可调用
- 参见 F016

**调用模板**:
```python
import urllib.request, json, ssl

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

payload = {
    "model": "gemini-2.5-flash-preview-04-17",
    "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg}
    ],
    "temperature": 0.1,
    "max_tokens": 2048
}

req = urllib.request.Request(
    "https://new.lemonapi.site/v1/chat/completions",
    data=json.dumps(payload).encode(),
    headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
)
resp = urllib.request.urlopen(req, context=ctx, timeout=120)
```

### 6.3 双验证范式 (Dual Validation)

搜索补全结果**绝不**直接合入最终数据。必须经过:

1. **Golden Master 交叉验证**: 与 `policy_extract_v2.json` 已有值对比
   - `match` → `confidence: high`
   - `no_existing_value` → `confidence: low` (仅搜索结果，无锚点)
   - `mismatch` → `confidence: conflict` (隔离至 `completion_conflicts.json`)

2. **Authority 一致性检查**: 同 E5-M1，验证 `province ↔ issuing_authority` 不跨省

**自动合入规则**:
- `high` → 直接合入
- `low` → 合入但标记 `source_type: search_grounded`
- `conflict` → **禁止合入**，隔离至 `completion_conflicts.json` 待人工审阅

参见 F017, LRN-013, criteria.json E5-K5。

### 6.4 Prompt 设计要点

```
你是中国医疗保障政策研究专家。
请搜索 {province} 省关于口腔种植体集中带量采购的实施细则或通知，
并从中提取以下字段: {field_list}。

要求:
1. 只从省级医保局或省卫健委官方网站提取
2. 如搜索不到省级文件，返回空字符串
3. 输出严格 JSON 格式
4. 引用来源 URL
```

**注意**: 使用 `__PLACEHOLDER__` 而非 `{field_name}` 构造 prompt（参见 LRN-007）。

### 6.5 产出物

| 文件 | 内容 |
|------|------|
| `completion_report.md` | 补全摘要：各省×字段的补全结果和 confidence 标签 |
| `completion_conflicts.json` | conflict 条目的详细对比 (搜索值 vs Golden Master 值) |
| `policy_fields_completed.json` | 合入 high+low 后的最终数据集 |

