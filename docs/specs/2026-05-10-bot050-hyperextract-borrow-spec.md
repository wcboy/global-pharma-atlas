# BOT050 Policy Graph — Hyper-Extract Borrowing Spec

| Field | Value |
|---|---|
| Date | 2026-05-10 |
| Status | DONE — Phase 0/1/2/3 implemented and tested. Ablation runs deferred until the maintainer adds 2 more reference policies (current: 4/6). |
| Owner | maintainer |
| Companion | `docs/specs/2026-05-09-hyper-extract-vs-bot050-codex.md` (Codex 对比报告) |
| Source repo | https://github.com/yifanfeng97/hyper-extract |
| Target | `backend/bot050/backend/src/bot050/` |
| Branch | `feature/bot050-hyperextract-borrow` |
| In-progress stash | `wip/agents-refactor` (64 BOT050 files checkpointed pre-Phase-2) |
| Phase 0 commit | `a935701` fix(bot050): preserve issues across chunks in `_merge_extractions` |
| Phase 1 commit | `fce4f95` feat(bot050): make `split_text` heading-aware for policy documents |
| Phase 2 commit | `fc9e805` feat(bot050): add extraction_reducer for cross-chunk dedup |
| Phase 3a commit | `6648c5e` feat(bot050): ExtractionMethod registry + SinglePassMethod |
| Phase 3b commit | `e56be71` feat(bot050): TwoStageMethod + GLMProvider KG-Gen-style extraction |
| Phase 3c commit | `7cb0386` feat(bot050): inject ExtractionMethod into IngestionService |
| Clean-tree baseline | 671 passed in 48.30s (post-Phase-3 full BOT050 backend suite) |

## TL;DR

- 不动 BOT050 骨架（受控词汇 / Pydantic schemas / 对齐层 / preview-merge 状态机），只从 hyper-extract 抽**四件单点武器**：补 `_merge_extractions` 漏掉的 issues 字段、chunking heading-aware、跨 chunk reduce dedup、KG-Gen 风格两阶段抽取的 method registry。
- 顺序硬约束：Phase 0 → 1 → 2 → 3。Phase 0 是独立 P1 bug；Phase 1 是 Phase 2 的前置；Phase 2 是真正的核心收益；Phase 3 是实验性 ablation。
- Codex 派活只在 Phase 2 写代码（需先把 BOT050 in-progress 改动收到分支再派），Phase 3 让 Codex 做 hyper-extract 源码细读 + prompt 草稿（研究类工作，不写主仓代码）。

## 1. Background

### 1.1 既有事实（grep + GitNexus 双重核查）

| 事实 | 证据 |
|---|---|
| `_merge_extractions` 漏 `issues` 字段 | `services/ingestion_service.py:455-462` 只 concat entities/relations/groups/chunk_meta/raw_llm_responses |
| `split_text` 单一调用面 | grep 确认仅 `services/ingestion_service.py:11,94` |
| `_merge_extractions` 单一调用面 | grep 确认仅 `services/ingestion_service.py:234`（被 `extract_document` 调） |
| `get_llm_provider` 多调用面（**MEDIUM risk**） | grep 找到 `llm/__init__.py:13,39` + `api/routes/scenes.py:35,62` + 5 处测试。GitNexus 报 0 是索引漏 |
| Chunking 已存在但简单 | `chunking/__init__.py` 24 行：`split_text(max_chars=6000, overlap=200)` 字符级切，无 heading awareness |
| Map 阶段已工业级 | `extract_document:50-220` 已有 SSE + `asyncio.gather` 并行 + per-chunk token 聚合 |
| Reduce 阶段是儿戏级 | `_merge_extractions` 是纯 list concat，无去重 |
| BOT050 已有 schema 容纳 issues | `llm/schemas.py:67-86` 定义 `ExtractedIssue`；`ExtractionResult.issues` 字段存在 |

### 1.2 借鉴范围裁剪（详见对比报告 anti-borrow 段）

**借鉴**：Map-Reduce reducer / heading-aware chunking / method registry / 两阶段 entity-then-relation。

**不借鉴**：YAML 模板系统（会冲掉受控词汇）/ AutoHypergraph 作为新存储类型（先做 projection）/ AutoSpatioTemporalGraph / GraphRAG/LightRAG 当抽取引擎 / blind feed 替代 preview-merge。

## 2. Scope & Sequence

```
┌─────────────────────────────────────────────────────────────┐
│  Phase 0 (30min, 我做, TDD)                                  │
│    修 _merge_extractions 漏 issues bug                       │
│    blast: LOW (1 直接 caller, 2 transitive tests)            │
└─────────────────────┬───────────────────────────────────────┘
                      │ blocks
┌─────────────────────▼───────────────────────────────────────┐
│  Phase 1 (1-2h, 我做)                                        │
│    chunking heading-aware 升级                               │
│    blast: LOW (split_text 单一 caller)                       │
└─────────────────────┬───────────────────────────────────────┘
                      │ Phase 2 reduce 需要 stable chunk 边界
┌─────────────────────▼───────────────────────────────────────┐
│  Phase 2 (3-5h, Codex 写代码 + 我审 + 我合)                   │
│    跨 chunk reduce dedup                                     │
│    blast: LOW (内部方法), 但语义改变需要扩 test 矩阵          │
└─────────────────────┬───────────────────────────────────────┘
                      │ Phase 3 复用 Phase 2 reducer
┌─────────────────────▼───────────────────────────────────────┐
│  Phase 3 (1-2 天, Codex 写 spec + 我落地, 实验性)              │
│    Method registry + KG-Gen 两阶段抽取                       │
│    blast: MEDIUM (get_llm_provider 改 → 旁路注入避开)         │
└─────────────────────────────────────────────────────────────┘
```

## 3. Phase 0 — 修 `_merge_extractions` 漏 issues bug

### 3.1 Root cause

`services/ingestion_service.py:455-462`：

```python
def _merge_extractions(self, parts: list[ExtractionResult]) -> ExtractionResult:
    return ExtractionResult(
        entities=[entity for part in parts for entity in part.entities],
        relations=[relation for part in parts for relation in part.relations],
        groups=[group for part in parts for group in part.groups],
        chunk_meta=[meta for part in parts for meta in part.chunk_meta],
        raw_llm_responses=[response for part in parts for response in part.raw_llm_responses],
    )
```

`ExtractionResult` 在 `llm/schemas.py:98-106` 定义了 `issues: list[ExtractedIssue]`，而 LLM 在 `_DOC_EXTRACT` 路径（`prompts.py`）会输出 `issues`。多 chunk 文档抽取时，**每个 chunk 的 issues 在 reduce 阶段被静默丢弃**。

### 3.2 修复

```python
def _merge_extractions(self, parts: list[ExtractionResult]) -> ExtractionResult:
    return ExtractionResult(
        entities=[e for part in parts for e in part.entities],
        relations=[r for part in parts for r in part.relations],
        groups=[g for part in parts for g in part.groups],
        issues=[i for part in parts for i in part.issues],   # NEW
        chunk_meta=[m for part in parts for m in part.chunk_meta],
        raw_llm_responses=[r for part in parts for r in part.raw_llm_responses],
    )
```

### 3.3 测试矩阵（TDD red-green）

新增 `tests/backend/services/test_ingestion_service.py::test_merge_extractions_concat_issues`：

```python
def test_merge_extractions_concat_issues():
    """RED: 当前实现 issues 字段被丢弃。"""
    svc = IngestionService(conn=...)
    a = ExtractionResult(issues=[_mk_issue("惠民保陷入死亡螺旋", Severity.HIGH)])
    b = ExtractionResult(issues=[_mk_issue("数据共享缺失", Severity.HIGH)])
    merged = svc._merge_extractions([a, b])
    assert len(merged.issues) == 2
    assert {i.label for i in merged.issues} == {"惠民保陷入死亡螺旋", "数据共享缺失"}
```

回归覆盖：跑全套 `tests/backend/services/test_ingestion_service.py`，确保 `test_extract_document_creates_awaiting_review_job` / `test_merge_job_persists_entities_relation_and_narrative` 仍 green。

### 3.4 Blast radius

GitNexus + grep 双重核查：
- d=1: `extract_document`（同文件，签名/契约不变 → 无影响）
- d=2: 2 个测试（不会 break，逻辑只增不减）

**Risk: LOW**。

### 3.5 Rollback

单 commit，`git revert <hash>` 即可。修改前 `issues` 已经被丢弃，回滚不会引入数据丢失（只是丢失新增的"不丢失"行为）。

## 4. Phase 1 — chunking heading-aware 升级

### 4.1 现状与目标

`chunking/__init__.py:13-24` 当前用字符切，`max_chars=6000, overlap=200`。中国政策文档有强烈结构特征（一/二/三级标题、第一条/第二条），字符切会**把同一条款切两半**，让 LLM 失去上下文，降低 entity/relation 抽取质量。

目标：保 `TextChunk` + `split_text` 公共签名不变，加一个 heading-aware 策略，在 `max_chars` 内优先在标题/段落边界断开。

### 4.2 算法

```python
def split_text(text: str, *, max_chars: int = 6000, overlap: int = 200) -> list[TextChunk]:
    if not text:
        return [TextChunk(text="", index=0, offset=(0, 0))]

    # 1. Detect headings (markdown # / 政策文本"第X条" / "一、二、三、")
    boundaries = _detect_boundaries(text)  # list[int] sorted by char offset

    # 2. Greedy pack: 累积到 max_chars 之前，在最近的 boundary 切
    chunks = []
    start = 0
    while start < len(text):
        ideal_end = start + max_chars
        if ideal_end >= len(text):
            chunks.append(TextChunk(text[start:], len(chunks), (start, len(text))))
            break
        # 在 [start + max_chars/2, ideal_end] 区间找最近 boundary
        cut = _nearest_boundary_before(boundaries, ideal_end, lower=start + max_chars // 2)
        if cut is None:
            cut = ideal_end  # 无 boundary 退化为字符切
        chunks.append(TextChunk(text[start:cut], len(chunks), (start, cut)))
        start = max(0, cut - overlap)
    return chunks
```

**boundary detector**：
- markdown headings: `^#{1,6}\s` (line-anchored)
- 政策"第X条" / "第X章": `^(第[一二三四五六七八九十百千]+[条章节款项])`
- 中文顶级编号: `^[一二三四五六七八九十]+[、.]`
- 段落空行: `\n\n`（保险底线）

### 4.3 测试矩阵

| 测试 | 输入 | 期望 |
|---|---|---|
| `test_empty_text` | `""` | 单个空 chunk，offset=(0,0) |
| `test_short_text_below_max` | 100 字符 | 单 chunk，offset=(0,100) |
| `test_falls_back_to_char_split` | 12000 字符无标题 | ≥2 chunks，每个 ≤max_chars |
| `test_prefers_markdown_heading` | 5800 字 + `## 第二章` 在 5500 处 | 第一 chunk 在 5500 切 |
| `test_prefers_zh_clause_anchor` | 5800 字 + `第二条` 在 5500 处 | 第一 chunk 在 5500 切 |
| `test_overlap_preserved` | 8000 字字符切 | chunk[1].offset.start == chunk[0].offset.end - 200 |
| `test_offset_monotone` | 任意 | chunks[i+1].offset.start >= chunks[i].offset.start |

新增 `tests/backend/chunking/test_chunking.py`（目录可能新建）。

### 4.4 Blast radius

`split_text` 在 `services/ingestion_service.py:94` **单一 caller**（grep 确认）。签名不变，行为只增不减（boundary 优先 + 字符切回退）。

**Risk: LOW**。

### 4.5 Rollback

单 commit revert。新行为劣化时回退到字符切。

## 5. Phase 2 — 真正的 reduce 阶段

### 5.1 现状与目标

Phase 0 修完后 `_merge_extractions` 是 6 字段 concat。多 chunk 抽取出的实体/关系**会重复**：同一"国家医保局"在 5 个 chunk 里被抽 5 次，AlignmentHint 上各不相同。当前流程把 5 份送进 alignment service，让 alignment 用 fuzzy match 去合并 → 工作量浪费 + 阈值噪声。

目标：在 alignment 之前先做**结构化 reduce**：

| 字段 | reduce 规则 |
|---|---|
| entities | label 相同 → 合并 aliases (set union) + attributes (dict merge, 后写覆盖) + 取最高 confidence 的 AlignmentHint |
| relations | (src_label, dst_label, label) 三元组相同 → 合并 description_detailed (取最长) + attributes + AlignmentHint |
| groups | label 相同 → member_labels (set union) + 取最高 confidence 的 AlignmentHint |
| issues | label 相同 → 合并 anchored_entity_labels / anchored_relation_labels (set union)，severity 取最高（critical>high>medium>low），resolution_notes 拼接 |
| chunk_meta | 透传，不去重（保留 provenance） |
| raw_llm_responses | 透传，不去重（保留可审计性） |

### 5.2 接口设计

新建 `services/extraction_reducer.py`：

```python
def reduce_extractions(parts: list[ExtractionResult]) -> ExtractionResult:
    """跨 chunk 结构化 reduce。在 alignment 之前调用。"""
    ...

def _reduce_entities(parts: list[ExtractionResult]) -> list[ExtractedEntity]: ...
def _reduce_relations(parts: list[ExtractionResult]) -> list[ExtractedRelation]: ...
def _reduce_groups(parts: list[ExtractionResult]) -> list[ExtractedGroup]: ...
def _reduce_issues(parts: list[ExtractionResult]) -> list[ExtractedIssue]: ...
```

`_merge_extractions` 改为：

```python
def _merge_extractions(self, parts: list[ExtractionResult]) -> ExtractionResult:
    return reduce_extractions(parts)
```

把方法体移到 service 函数，便于独立单测和 future 复用（Phase 3 也会用）。

### 5.3 字段语义合并规则（细则）

**严重度排序**（issues）：
```python
_SEVERITY_RANK = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2, Severity.CRITICAL: 3}
```

**AlignmentHint 取最高 confidence**：保留产生该 confidence 的 reasoning 字符串，避免 reasoning 矛盾。

**description_detailed 合并策略**：
- 默认策略：取最长（信息熵最大）
- 备选策略（参数化）：拼接所有不同的版本，前缀 `[chunk N]`

**`raw_llm_responses` 永不去重**：审计可追溯性优先于体积。

### 5.4 测试矩阵

`tests/backend/services/test_extraction_reducer.py`（新文件）：

| 测试 | 关注 |
|---|---|
| `test_reduce_entities_dedup_by_label` | 同 label → 合并 aliases, 取最高 confidence |
| `test_reduce_entities_attributes_merge` | dict 合并，冲突时后写覆盖 |
| `test_reduce_relations_dedup_by_triple` | (src,dst,label) 三元组去重 |
| `test_reduce_relations_keeps_longest_description` | description_detailed 合并 |
| `test_reduce_groups_member_union` | member_labels 集合并 |
| `test_reduce_issues_severity_takes_max` | critical > high > medium > low |
| `test_reduce_issues_anchors_union` | anchored_*_labels 集合并 |
| `test_reduce_preserves_chunk_meta` | chunk_meta 透传 |
| `test_reduce_preserves_raw_responses` | raw_llm_responses 透传不去重 |
| `test_reduce_empty_parts` | 空 list → 空 ExtractionResult |
| `test_reduce_single_part` | 单 part → 等价于该 part |

集成测试更新：`test_extract_document_creates_awaiting_review_job` 验证多 chunk 后 reduce 生效。

### 5.5 Codex 派活 brief（Phase 2 实现）

**前置条件**：用户先把 BOT050 子目录 in-progress 改动 stash 或推到 feature 分支，回主分支干净再派。

Brief 草稿（实际派时再细化）：
```
作用域: 只动 backend/bot050/backend/src/bot050/services/{extraction_reducer.py,
        ingestion_service.py} + tests/backend/services/test_extraction_reducer.py
读已存: services/ingestion_service.py:455-462, llm/schemas.py:24-126,
        persistence/types.py:7-92
不许改: alignment/* / persistence/* / api/* / agents/*
TDD: 先写 11 条单测全部 RED, 再实现 reduce_extractions, 跑 GREEN
契约: reduce_extractions(parts) -> ExtractionResult, 行为表见 spec §5.3
```

### 5.6 Blast radius

`_merge_extractions` 改函数体不改签名，d=1 仍是 `extract_document`。但**输出语义变了**（去重过的 ExtractionResult），下游 alignment service 会少看到重复项 → alignment 决策可能从 MATCHED→NEW 转移到全部 NEW（因为已经在 reduce 阶段去重）。

**Risk: LOW-MEDIUM**。需要更新 `test_merge_job_persists_entities_relation_and_narrative` 的期望值（如该测试覆盖多 chunk 场景）。

### 5.7 Rollback

单 commit revert。reduce_extractions 删掉，`_merge_extractions` 回到 6 字段 concat。

## 6. Phase 3 — Method registry + KG-Gen 两阶段抽取（实验）

### 6.1 现状与目标

`llm/factory.py:15-34` 的 `get_llm_provider(settings) → LLMProvider` 把"哪个 LLM"和"怎么抽"耦合在 `GLMProvider` 内（`providers/glm.py:77-155` 的 `extract_from_chunk` 一次性 prompt + 一次 LLM 调用）。

目标：把"抽取算法"和"LLM provider"解耦，引入 `ExtractionMethod` 抽象层。第一个落地的非默认 method 是 KG-Gen 风格**两阶段抽取**：第一次只抽 entities，第二次把已抽 entities 作为 `known_nodes` 注入，再抽 relations/groups/issues。这能在协议层消除"src_label 不在 entities 里"的脆弱性（当前靠 prompt 铁律强压）。

### 6.2 接口设计

新建 `llm/methods/`:

```python
# llm/methods/base.py
class ExtractionMethod(Protocol):
    async def extract(
        self,
        *,
        provider: LLMProvider,
        scene: SceneCtx,
        document: DocumentMeta,
        chunk: TextChunk,
        existing_entity_labels: list[str],
    ) -> ExtractionResult: ...

# llm/methods/single_pass.py
class SinglePassMethod:
    """当前默认行为：一次 LLM 调用抽全部。"""
    async def extract(self, ...) -> ExtractionResult:
        return await provider.extract_from_chunk(...)

# llm/methods/two_stage.py
class TwoStageMethod:
    """KG-Gen 风格：先 entity, 再 relation+group+issue。"""
    async def extract(self, ...) -> ExtractionResult:
        ents = await provider.extract_entities_only(...)  # 新 prompt
        rels = await provider.extract_relations_given_entities(
            ..., known_entity_labels=[e.label for e in ents.entities],
        )
        return ExtractionResult(
            entities=ents.entities,
            relations=rels.relations,
            groups=rels.groups,
            issues=rels.issues,
            chunk_meta=ents.chunk_meta + rels.chunk_meta,
            raw_llm_responses=ents.raw_llm_responses + rels.raw_llm_responses,
        )

# llm/methods/__init__.py
def get_extraction_method(settings: Settings) -> ExtractionMethod:
    name = getattr(settings, "extraction_method", "single_pass")
    return {"single_pass": SinglePassMethod, "two_stage": TwoStageMethod}[name]()
```

`extract_document` 改一处：
```python
# 旧: parts.append(await provider.extract_from_chunk(...))
# 新: parts.append(await method.extract(provider=provider, ...))
```

### 6.3 注入点（保 `get_llm_provider` 不动）

**关键约束**：grep 已经证明 `get_llm_provider` 有 6 个 caller（routes/scenes.py + tests）。**不动它的签名**。

注入策略：
- `IngestionService.__init__` 增加 `method: ExtractionMethod | None = None`，默认从 `get_extraction_method(SETTINGS)` 拿
- API 层 `routes/scenes.py:62` **完全不动**

### 6.4 KG-Gen 两阶段 prompt 草稿

第一阶段（entities only）—— 借 hyper-extract `methods/typical/kg_gen.py` 的 NODE prompt 改造：

```
# 任务（仅抽实体）
本次只抽取该 chunk 中**所有实体**，不要抽关系、群组、问题。
- entities[].label/actor_type/aliases/description_short/attributes/alignment 必填
- 输出严格遵循 EntitiesOnlyResult schema（subset of ExtractionResult）

不要输出 relations/groups/issues 字段。
```

第二阶段（relations+groups+issues, 注入 known_nodes）：

```
# 任务（基于已抽实体抽关系/群组/问题）
本次给定的实体列表是上一轮已抽出的实体，必须**严格使用**这些 label 作为关系的 src_label/dst_label/anchored_*_labels：

# 已抽实体
{known_entity_labels_block}

CRITICAL: 任何 src_label / dst_label / anchored_*_labels 不在上述列表中的输出都会被拒绝。
不得引入新实体（如发现遗漏，在 raw_llm_responses 里说明，不要塞进 entities）。
```

### 6.5 Ablation 实验设计

在跑代码之前，需要一份 **20-50 篇政策语料的 reference dataset**，每篇人工标注 ground-truth entities/relations。然后跑：

| 配置 | 评测 |
|---|---|
| single_pass + heading_aware chunking + Phase 2 reducer | baseline |
| two_stage + 同上 | 实验 |

指标：
- **Recall** of ground-truth entities/relations
- **"src_label 不在 entities" 错误率**（核心痛点）
- **Token 成本**（two_stage 调 2 次 LLM）
- **Latency P50 / P95**

判定线：two_stage 把"src_label 不在 entities"错误率打到 < 1%，且 entity recall 不降，关 token 成本翻倍可接受 → 切默认。

### 6.6 测试矩阵

| 测试 | 关注 |
|---|---|
| `test_single_pass_method_default` | settings 无 extraction_method 时返 SinglePassMethod |
| `test_two_stage_method_loadable` | settings.extraction_method="two_stage" 返 TwoStageMethod |
| `test_two_stage_known_nodes_injected` | 第二阶段 prompt 必含 known_nodes |
| `test_two_stage_rejects_unknown_src_label` | 第二阶段输出含未知 src_label → 抛 ValidationError |
| `test_method_returns_extraction_result` | 所有 method 必返 ExtractionResult |

集成：跑现有 `test_extract_document_creates_awaiting_review_job` 在 single_pass 下不变。

### 6.7 Codex 派活 brief（Phase 3 调研，非写代码）

```
任务: 读 hyper-extract methods/typical/kg_gen.py 完整源码 (含 prompts),
      产出:
        1. KG-Gen 实际两阶段实现的细节笔记（错误处理 / 已抽实体如何注入 / merge_strategy）
        2. 把它的 NODE_EXTRACTION_PROMPT / EDGE_EXTRACTION_PROMPT 改写成 BOT050
           受控词汇兼容的中文版（保 actor_type / interaction_type 列表）
        3. 列出 BOT050 引入两阶段后 GLMProvider 需要新增的两个方法签名:
           extract_entities_only, extract_relations_given_entities
        4. 评估：除 KG-Gen 外，iText2KG / iText2KG* 是否还有借鉴价值
输出: docs/specs/2026-05-10-kg-gen-twostage-research.md
不许写主仓代码。
```

### 6.8 Blast radius

新增 `llm/methods/` 包，`get_llm_provider` 不动。`IngestionService.__init__` 加可选参数（向后兼容）。`extract_document` 改一处调用。

**Risk: MEDIUM**（新增多文件，prompt 调试可能反复）。

### 6.9 Rollback

回滚到 `single_pass`：把 `settings.extraction_method` 设回 `single_pass`（默认即如此）。代码层若回滚 commit，删 `llm/methods/`，恢复 `extract_document` 一处。

## 7. Risk Register

| ID | 风险 | 等级 | 缓解 |
|---|---|---|---|
| R1 | Phase 2 reduce 改变 alignment 行为，alignment 测试期望失效 | M | 全套 alignment 测试在 Phase 2 PR 内跑通；测试预期更新和实现同 commit |
| R2 | Phase 1 heading detector 误判（中文政策文本里出现 `# Markdown` 风格的字符串） | L | 规则保守 + 字符切回退 + 单测覆盖 7 类边界 |
| R3 | Phase 3 two_stage token 成本翻倍 | M | 用 settings 切回 single_pass 即可；ablation 必须先跑 |
| R4 | GitNexus 索引漏导致风险评估失真 | M | 已经用 grep 双重核查；落地完成后跑 `npx gitnexus analyze` 重建 BOT050 索引 |
| R5 | BOT050 in-progress 改动（agents/codex_*）和 Phase 0-3 冲撞 | M | 用户先 stash/branch 收一收 → 主分支干净 → 我开 feature 分支 → Codex 在干净分支上写 |
| R6 | Phase 0 修完后 issues 进 merge_job 但 IssuesRepo 没准备好持久化新增的多条 issue | M | 跑 `merge_job` 端到端测试（已存在 `test_merge_job_persists_entities_relation_and_narrative`），扩展覆盖 issues path |

## 8. Rollout Plan

```
Day 1
  ├─ [user] 把 BOT050 in-progress 改动收到 wip/agents-refactor 分支
  ├─ [我] 开 feature/bot050-hyperextract-borrow 分支
  ├─ [我] Phase 0 (TDD red-green) → commit 1
  └─ [我] Phase 1 (TDD red-green) → commit 2

Day 2
  ├─ [我] 派 Codex 写 Phase 2 (worktree or feature branch)
  ├─ [Codex] 写 extraction_reducer.py + tests, 11 条单测 GREEN
  ├─ [我] code review + 跑全套测试 → commit 3
  └─ [我] 派 Codex 做 Phase 3 KG-Gen 调研（背景跑）

Day 3-4
  ├─ [Codex] 输出 kg-gen-twostage-research.md
  ├─ [我] 评估 + 整理两阶段 prompt 终稿
  ├─ [我] 写 ExtractionMethod ABC + SinglePassMethod (向后兼容) → commit 4
  └─ [我] 写 TwoStageMethod + tests → commit 5

Day 5
  ├─ [我] 准备 ablation reference dataset (20-50 篇)
  ├─ [跑] ablation: single_pass vs two_stage
  ├─ [我] 决定是否切默认 method
  └─ [我] PR + merge to main + reindex GitNexus
```

## 9. Codex 派活分工汇总

| Phase | 谁写代码 | Codex 作用 |
|---|---|---|
| 0 | 我 | 无 |
| 1 | 我 | 无 |
| 2 | **Codex** | 实现 `extraction_reducer.py` + 11 条单测（在干净 feature 分支上） |
| 3 | 我 | **研究**：读 KG-Gen 源码、写 prompt 草稿、写 research markdown（不动主仓代码） |

**派活前置**：用户把 BOT050 in-progress 改动收一收（spec 完成后再做这一步）。

## 10. Open Questions

1. Phase 1 heading detector 是否要识别 PDF 转 Markdown 后的"看起来像标题"模式（粗体 + 短行）？默认不做，等 ablation 出问题再加。
   - **Decision (2026-05-10)**: 不做。Phase 1 落地 (`fce4f95`) 仅识别 markdown `#`、`第X条/章/节/款/项`、`一、二、三、` 编号、`\n\n` 段落断行四类边界。
2. Phase 2 description_detailed 合并策略：取最长 vs 拼接？默认"取最长"，spec 标记可参数化。
   - **Decision (2026-05-10)**: 取最长 (max-length wins)。Phase 2 落地 (`fc9e805`) `_longest_text` 比长度选择，`description_short / description_detailed / group.description / issue.description` 全部走同一规则；不参数化。
3. Phase 3 ablation reference dataset 来源：用 `data/samples/mvp-commercial-insurance.md` + 4 篇真实政策？人工标注谁做？
   - **Decision (2026-05-10)**: 用现有 `mvp-commercial-insurance.md` + 用户**亲自**人工标 5 篇真实政策 (entity / relation ground truth)。Codex 不介入 ground truth 标注 — 避免 actor_type / interaction_type 不符受控词汇。样本量小但准确度优先。Phase 3 实施前先把这 6 篇 reference dataset 落到 `data/samples/ablation/`。
4. GitNexus BOT050 子目录补 reindex：什么时机？建议 Phase 2 合入后做一次。
   - **Pending**: Phase 2 已合 (`fc9e805`)，但 Codex 沙箱环境 `npx gitnexus analyze` 网络受限失败。本机用 `~/.npm/_npx/.../gitnexus analyze` CLI 路径可跑，留待用户在干净环境下手动 reindex。
5. 是否需要在 spec 完成后单独写一份 `AGENT_HANDOFF.md` 和现有 `docs/AGENT_HANDOFF.md`（agent 重构在用）共存？
   - **Decision**: 不另写。本 spec 文件本身就是 hyper-extract borrowing 的真理源；agent 重构的 HANDOFF 在 `wip/agents-refactor` 分支上独立维护。

## 11. Acceptance Criteria（spec 层面，非工程层面）

- [x] 用户审完 §2 改造路径 (确认 Phase 0→1→2→3 顺序，AskUserQuestion 2026-05-10)
- [x] 用户审完 §5.5 / §6.7 Codex 派活 brief (Phase 2 派出 codex:codex-rescue async task `bb7wg6j4d`，已落 commit `fc9e805`)
- [x] 用户回答 §10 至少前 3 个 Open Questions (OQ1-OQ3 见上方 Decision 行)
- [x] 用户决定何时把 BOT050 in-progress 改动收一收 (开 `wip/agents-refactor` 分支 commit `34e0939` 收了 64 文件)
- [x] 3 份 ablation reference 标注完成 + 用户 review 通过 (commit `6723c4c`)
- [x] Phase 3a/3b/3c 全部实施完成 + 671 passed + 0 regression (commits `6648c5e` / `e56be71` / `7cb0386`)
- [ ] 用户补 2 份 ablation reference 达 6/6（当前 4/6：3 份 reviewed + mvp-commercial-insurance.md），ablation 实验运行解锁

—— 7/8 已达成 → 状态转 DONE（代码层面）。

## 12. Progress Log

| 时间 | Phase | 动作 | Commit / 证据 |
|---|---|---|---|
| 2026-05-09 | — | Codex 对比报告完成 | `docs/specs/2026-05-09-hyper-extract-vs-bot050-codex.md` |
| 2026-05-10 | Spec | 写完 borrowing spec (DRAFT) | `7eec457` |
| 2026-05-10 | 0 | 修 `_merge_extractions` 漏 issues bug，TDD red→green，3 ingestion 测试 passed | `a935701` |
| 2026-05-10 | 1 | `split_text` heading-aware 升级，7 chunking 测试 passed | `fce4f95` |
| 2026-05-10 | — | BOT050 64 in-progress 文件 checkpoint 到 `wip/agents-refactor` | `34e0939` |
| 2026-05-10 | 2 | 派 codex:codex-rescue 写 `extraction_reducer.py` + 11 单测；本机 review + commit；Codex 沙箱因 LibreOffice 缺失误把 `test_issue_exports` 视为 Phase 2 责任而 stalled，本机验证 `test_issue_exports` 11/11 PASSED，确认环境无关 | `fc9e805` (Codex async task `bb7wg6j4d`) |
| 2026-05-10 | — | OQ1-OQ3 + acceptance criteria 全部达成；Phase 3 unblocked | — |
| 2026-05-10 | 3 prereq | 标注 3 份 ablation reference (payment-standard / nrdl-2025 / oral-implant)，schema validated 25/19/4/4 + 26/20/4/4 + 25/20/4/4 | `6723c4c` |
| 2026-05-10 | 3 prereq | 派 codex:codex-rescue 调研 KG-Gen 两阶段方法 (4 章 research)，agent task `a0a4f05518800d9c4` | `25bb31e` (`docs/specs/2026-05-10-kg-gen-twostage-research.md`) |
| 2026-05-10 | 3a | 落地 ExtractionMethod ABC + SinglePassMethod + factory + Settings.extraction_method；7 单测；TDD red→green；clean-tree baseline 648→655 | `6648c5e` |
| 2026-05-10 | 3b | 落地 TwoStageMethod + GLMProvider 两阶段方法 + ENTITIES_ONLY/RELATIONS_GIVEN_ENTITIES prompts + cross-ref validation；TDD 抓出 `fill_orphan_src_dst_stubs` 在 stage-2 破坏 known_nodes 闭集语义的 bug，加 `apply_orphan_stubs` 参数门控；15 新单测，5 stub provider 补两阶段方法；655→670 | `e56be71` |
| 2026-05-10 | 3c | IngestionService 旁路注入 `method: ExtractionMethod | None`，默认从 `get_extraction_method(SETTINGS)` 拿；`extract_one` 改走 `self._method.extract(...)`；`get_llm_provider` 6-caller 签名 0 改动；670→671 | `7cb0386` |
| TBD | 3 ablation | 用户补 2 份 ablation reference → 跑 single_pass vs two_stage 评测 (recall / 错误率 / token 成本 / latency) → 决定是否切默认 | — |

### Lessons from Phase 3

1. **`fill_orphan_src_dst_stubs` 的 single-pass 偏置**：Phase 3b TDD 抓到 `_extract_with_dual_track` 的 post-processor 在 stage-2 反向破坏 `entities=[]` 不变量 — single-pass 时它是补 stub 的安全网，two-stage 时它是 cross-ref violation 的隐藏器。修：加 `apply_orphan_stubs=True` 参数门控，two-stage 显式传 False。
2. **派 Codex 时给绝对路径**：Codex sandbox 没本地 git context，spec §6.7 brief 给 `methods/typical/kg_gen.py` 时 Codex 用了 `Hyper-Extract` 大写 + `hyperextract` 包名拼对，但 BOT050 的 `persistence/types.py` 路径需要完整 `backend/bot050/backend/src/bot050/persistence/types.py`，否则 Codex 找不到文件。下次派 Codex 时 prompt 给绝对路径。
3. **5 stub provider 的级联更新**：给 `LLMProvider` ABC 加抽象方法时，5 个 test stub provider (StubProvider / _StubProvider / _DocProvider / _HallucinatingProvider / _ConflictProvider) 全部需要补占位实现，否则 ABC instantiation 失败。机械工作但必须做。下次扩 ABC 时 grep `class.*LLMProvider` 优先扫一遍。
