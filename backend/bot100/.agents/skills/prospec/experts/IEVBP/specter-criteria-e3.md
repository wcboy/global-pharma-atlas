# Specter Criteria — E3 Data Architect

> E3 专用验证规则，由 nano_specter 在 S4_DATABASE_CONSTRUCTION 阶段执行
> 版本: 1.0 | 更新时间: 2026-04-11

---

## 概述

本文档定义了 E3 数据架构师在 S4_DATABASE_CONSTRUCTION 阶段的质量验证规则。规则分为三类：

1. **里程碑检查 (S4-M1 ~ S4-M10)**: 阶段完成度验证
2. **数据质量规则 (DQ-001 ~ DQ-004)**: 数据内容验证
3. **代码质量规则 (CQ-001 ~ CQ-003)**: 代码实现验证

---

## 里程碑检查

### S4-M1: 数据源文件存在

| 属性 | 值 |
|------|-----|
| 检查方法 | `test -f` for each `config.data_sources` |
| 阈值 | 100% 存在 |
| 失败动作 | BLOCK (suspicion +10) |
| 检查脚本 | `e3_quality_checks.py::_check_data_sources()` |

**通过条件**: 配置中定义的所有数据源文件都存在。

**失败示例**:
```
Missing data source files: ['guangdong', 'zhejiang']
```

---

### S4-M2: 数据库文件创建

| 属性 | 值 |
|------|-----|
| 检查方法 | `test -f procurement.db` |
| 阈值 | 文件存在 |
| 失败动作 | BLOCK (suspicion +10) |
| 检查脚本 | `e3_quality_checks.py::_check_db_exists()` |

**通过条件**: `procurement.db` 文件已创建且大小 > 0。

---

### S4-M3: 记录数验证

| 属性 | 值 |
|------|-----|
| 检查方法 | `SELECT COUNT(*) FROM procurement` |
| 阈值 | ≥ 1000 (WARN if < 1000) |
| 失败动作 | WARN (suspicion +2) |
| 检查脚本 | `e3_quality_checks.py::_check_record_count()` |

**通过条件**: 数据库包含足够的记录进行分析。

**注意**: 记录数 < 1000 时仅警告，不阻塞。

---

### S4-M4: NULL 率检查

| 属性 | 值 |
|------|-----|
| 检查方法 | `profile.null_report` |
| 阈值 | max NULL 率 ≤ 10% |
| 失败动作 | WARN (suspicion +3) |
| 检查脚本 | `e3_quality_checks.py::_check_null_rate()` |

**通过条件**: 所有字段的 NULL 率不超过 10%。

**高 NULL 率字段示例**:
```
inst_district: 45.2%
inst_city: 12.8%
```

---

### S4-M5: 全行重复检查

| 属性 | 值 |
|------|-----|
| 检查方法 | `profile.duplicate_check.full_row_duplicates` |
| 阈值 | = 0 |
| 失败动作 | WARN (suspicion +3) |
| 检查脚本 | `e3_quality_checks.py::_check_duplicates()` |

**通过条件**: 数据库中无完全重复的行。

---

### S4-M6: 时间范围检查

| 属性 | 值 |
|------|-----|
| 检查方法 | `SELECT MIN/MAX(采购日期)` |
| 阈值 | 干预前 ≥ 100 条记录 |
| 失败动作 | WARN (suspicion +2) |
| 检查脚本 | `e3_quality_checks.py::_check_time_range()` |

**通过条件**: 干预日期前有足够的数据用于 ITS 建模。

**干预日期**: 由 `config.intervention_date` 定义 (默认: 2023-04-20)

---

### S4-M7: 富化覆盖率

| 属性 | 值 |
|------|-----|
| 检查方法 | `enrichment_cache.json` 统计 |
| 阈值 | inst_level 已知率 ≥ 80% |
| 失败动作 | WARN (suspicion +2) |
| 检查脚本 | `e3_quality_checks.py::_check_enrichment_coverage()` |

**通过条件**: 医院级别等富化字段的覆盖率达标。

**覆盖率示例**:
```
inst_level: 85.3%
inst_ownership: 72.1%
inst_type: 68.5%
```

---

### S4-M8: 使用说明生成

| 属性 | 值 |
|------|-----|
| 检查方法 | `test -f database_usage_guide.md` |
| 阈值 | 文件存在 |
| 失败动作 | WARN (suspicion +1) |
| 检查脚本 | `e3_quality_checks.py::_check_usage_guide()` |

**通过条件**: 已生成供 E4 审阅的数据库使用说明文档。

---

### S4-M9: 前端同步完成

| 属性 | 值 |
|------|-----|
| 检查方法 | `test -f viz/data/sync_timestamp.json` |
| 阈值 | 文件存在 |
| 失败动作 | WARN (suspicion +1) |
| 检查脚本 | `e3_quality_checks.py::_check_frontend_sync()` |

**通过条件**: 已同步数据库到前端透视项目。

---

### S4-M10: Schema 一致性

| 属性 | 值 |
|------|-----|
| 检查方法 | `PRAGMA table_info` vs `config.column_mapping` |
| 阈值 | 列数匹配 (允许 ±5 误差) |
| 失败动作 | BLOCK (suspicion +5) |
| 检查脚本 | `e3_quality_checks.py::_check_schema_consistency()` |

**通过条件**: 数据库 Schema 与配置定义一致。

---

## 数据质量规则

### DQ-001: 金额非负

| 属性 | 值 |
|------|-----|
| 检查方法 | `SELECT COUNT(*) WHERE amount_col < 0` |
| 阈值 | 0 条负值记录 |
| 失败动作 | BLOCK (suspicion +5) |
| 检查脚本 | `e3_quality_checks.py::_check_amount_non_negative()` |

**检查字段**:
- 采购价（元）
- 采购金额（万元）
- 配送金额（万元）
- 收货金额（万元）
- 结算金额（万元）

---

### DQ-002: 日期有效

| 属性 | 值 |
|------|-----|
| 检查方法 | `SELECT COUNT(*) WHERE 采购日期 IS NULL OR ''` |
| 阈值 | 无效日期率 ≤ 5% |
| 失败动作 | WARN (suspicion +2) |
| 检查脚本 | `e3_quality_checks.py::_check_date_validity()` |

**通过条件**: 大部分记录有有效的采购日期。

---

### DQ-003: 省份一致

| 属性 | 值 |
|------|-----|
| 检查方法 | `DISTINCT 数据来源省份` vs `config.data_sources.keys()` |
| 阈值 | 完全匹配 |
| 失败动作 | BLOCK (suspicion +5) |
| 检查脚本 | `e3_quality_checks.py::_check_province_consistency()` |

**通过条件**: 数据库中的省份与配置定义一致。

---

### DQ-004: 单位验证

| 属性 | 值 |
|------|-----|
| 检查方法 | `采购价 × 订单数量 ≈ 采购金额` |
| 阈值 | 不匹配率 ≤ 10% |
| 失败动作 | WARN (suspicion +3) |
| 检查脚本 | `e3_quality_checks.py::_check_unit_verification()` |

**通过条件**: 金额计算逻辑正确，验证表头标注的"万元"实际为"元"。

---

## 代码质量规则

### CQ-001: Config 完整

| 属性 | 值 |
|------|-----|
| 检查方法 | 检查 `config.py` 必需键 |
| 阈值 | 所有必需键存在 |
| 失败动作 | BLOCK (suspicion +5) |
| 检查脚本 | `e3_quality_checks.py::_check_config_complete()` |

**必需键**:
- `data_sources`
- `db_path`
- `column_mapping`
- `float_columns`
- `integer_columns`
- `percentage_columns`

---

### CQ-002: 类型转换安全

| 属性 | 值 |
|------|-----|
| 检查方法 | 使用 pandas `Int64` nullable integer |
| 阈值 | 无 `IntCastingNaNError` |
| 失败动作 | BLOCK (suspicion +5) |
| 检查脚本 | `e3_quality_checks.py::_check_type_safety()` |

**通过条件**: 整数列使用 `Int64` 类型，可正确处理 NaN 值。

**参考**: [LRN-025] pandas Int64 Nullable Integer

---

### CQ-003: 索引创建成功

| 属性 | 值 |
|------|-----|
| 检查方法 | `PRAGMA index_list(procurement)` |
| 阈值 | ≥ 5 个索引 |
| 失败动作 | WARN (suspicion +2) |
| 检查脚本 | `e3_quality_checks.py::_check_indexes()` |

**通过条件**: 已创建足够的索引以支持常用查询。

**预期索引**:
- `idx_region`
- `idx_project`
- `idx_institution`
- `idx_date`
- `idx_province_project_date` (复合索引)

---

## Interrupt Rules

| Suspicion Level | Action | Description |
|-----------------|--------|-------------|
| 0-5 | CONTINUE | 继续执行，记录警告 |
| 6-9 | PAUSE | 暂停批次，请求 E5 审查 |
| 10-14 | SOFT_INTERRUPT | 软中断，阻塞当前阶段 |
| 15 | HARD_INTERRUPT | 硬中断，升级到人工处理 |

---

## Knowledge References

本节列出与 E3 质量检查相关的知识库条目，供 nano_specter 在生成 advisory 时引用。

### Learnings (LRN-*)

| ID | Summary | Relevance |
|----|---------|-----------|
| LRN-021 | Config-Driven ETL 优于硬编码 | CQ-001 |
| LRN-022 | 金额单位必须交叉验证 | DQ-004 |
| LRN-025 | pandas Int64 Nullable Integer | CQ-002 |
| LRN-011 | sysexec 绕过 Electron Sandbox | CQ-004 (外部) |

### Errors (ERR-*)

| ID | Summary | Relevance |
|----|---------|-----------|
| ERR-008 | Electron Sandbox 外置盘写入 | CQ-004 (外部) |
| ERR-018 | IntCastingNaNError | CQ-002 |

---

## 检查脚本调用

```bash
# 运行完整质量检查
sysexec "cd /path && PYTHONPATH=./src python3.14 -m e3_data_architect check"

# 输出报告
# data/analysis/quality_report.json
```

---

## 与 E5 的协作

### Pre-brief

E5 在 S4 开始前可能提供以下预警：
- 数据源格式注意事项
- 时间列的日期格式问题
- 金额单位验证建议

### Post-review

E5 在 S4 完成后执行：
1. 读取 `quality_report.json`
2. 验证 `suspicion_total` 是否在可接受范围
3. 检查是否有 BLOCK 级别的失败
4. 更新 `harness.json` 的 `passes` 字段

---

*本文档由 E3 DataArchitect 维护，如有问题请联系 E3 维护者。*
