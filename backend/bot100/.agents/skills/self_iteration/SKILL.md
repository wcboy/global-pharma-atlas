---
name: self_iteration
description: "数据管道异常检测与自修复。当爬取失败、解析出错、CSV 输出异常时自动检测问题类型并尝试修复。所有异常记录到 memory/learnings/。"
trigger: "auto (on scrape/parse failure) | on-demand | User says '自检', 'self check', '检查数据管道'"
entry_point: "python3 src/self_check.py [--target scraping|parsing|its] [--fix]"
outputs: "data/iteration_log.json | memory/learnings/ERRORS.md (append)"
dependencies: ["chardet", "difflib"]
---

# Self-Iteration Skill

## 概述
当数据获取或处理管道出现问题时（爬取被封、PDF 解析失败、CSV 输出异常），本技能提供**自动检测、修复、恢复**能力，并将经验沉淀到记忆系统。

## 触发条件
1. **爬取失败** — HTTP 403/404/超时、Cloudflare 拦截
2. **解析异常** — PDF 提取字段为空、JSON schema 不匹配
3. **输出异常** — CSV 行数为 0、列数不匹配预期
4. **用户指令** — "帮我检查一下数据管道"

## 检测能力矩阵

| 检测类型 | 标识符 | 自动修复 |
|---------|--------|---------|
| 爬取被拦截 (403) | `scrape_blocked` | ⚠️ 切换 UA/代理，建议等待 |
| 目标站点结构变更 | `dom_structure_changed` | ❌ 记录差异，人工介入 |
| PDF 提取字段为空 | `extraction_empty` | ⚠️ 切换 Track B (本地解析) |
| CSV 列数不匹配 | `column_count_mismatch` | ⚠️ 模糊匹配列名 |
| 编码错误 | `encoding_error` | ✅ chardet 自动探测 |
| 数据源不可达 | `source_unavail` | ⚠️ 搜索替代 URL |

## 异常记录格式
所有异常记录到 `data/iteration_log.json`:
```json
{
  "timestamp": "2026-04-01T10:00:00",
  "skill": "policy_scraping",
  "type": "scrape_blocked",
  "severity": "warning",
  "details": {"url": "...", "status_code": 403},
  "action_taken": "Switched UA, retrying in 60s"
}
```

同时追加到 `memory/learnings/ERRORS.md`（遵循 `[ERR-YYYYMMDD-NNN]` 编号）。

## 集成点
- 被所有技能在失败时自动调用
- 高频错误模式提升到 `memory/5_preferences/self_improving.md`
