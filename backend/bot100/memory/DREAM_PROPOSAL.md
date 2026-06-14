# Kairos autoDream Proposal
Generated: 2026-04-01 16:36:01

> **Agent Instruction**: Please review the following raw memories. Extract Entities, Rules, and Methods. Append them to the appropriate `1_core_knowledge`, `3_methods_tools`, `4_entities`, or `5_preferences` files. When done, update `memory/INDEX.md` if new files were created.


## Source: 20260401_test.md
```markdown
# 每日调试发现
- 【实体】发现了一个新的卫生健康委员会数据源URL: `http://www.nhc.gov.cn/cms`。
- 【规则】如果遇到 HTTP 403 Forbidden，应当改用 Selenium/Playwright 或者在 headers 里补充特定的 User-Agent，不要反复用 requests。

```

## Source: LEARNINGS.md
```markdown
# 经验与教训 (Learnings)
[LRN-20260401-001]
统计模型中的 ITS 需要去除节假日效应，否则 p-value 会虚高。建议在 `its_statsmodels_recipes.md` 中增加去季节性变量。

```

## Source: ERRORS.md
```markdown
# ERRORS
> Last consolidated: 20260401_163237

```