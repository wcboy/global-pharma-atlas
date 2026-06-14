# KG-Gen 两阶段抽取调研 — BOT050 Phase 3 准备

| Field | Value |
|---|---|
| Date | 2026-05-10 |
| Status | RESEARCH |
| Author | Codex (codex:codex-rescue) |
| Companion | docs/specs/2026-05-10-bot050-hyperextract-borrow-spec.md (Phase 3 §6) |
| Source | hyper-extract methods/typical/kg_gen.py |

读取限制说明：

- 无法通过 `git clone https://github.com/yifanfeng97/hyper-extract /tmp/hyper-extract-2026` 读取源码：本机 `HTTP_PROXY/HTTPS_PROXY=http://127.0.0.1:7897`，代理端口拒绝连接；直连模式无法解析 `github.com`。
- 无法通过 `curl -L https://raw.githubusercontent.com/yifanfeng97/hyper-extract/main/methods/typical/kg_gen.py` 读取源码：同一代理失败。
- 用户给定的 raw 路径少了一层包目录；实际可读源码位于 `https://raw.githubusercontent.com/yifanfeng97/Hyper-Extract/main/hyperextract/methods/typical/kg_gen.py`。以下 KG-Gen 代码判断均基于该 raw 文件。
- 无法读取用户给定的 `backend/bot050/persistence/types.py`：该路径不存在。实际枚举文件为 `backend/bot050/backend/src/bot050/persistence/types.py`，以下枚举判断基于该文件。

## 1. KG-Gen 两阶段实现细节

### 1.1 源码入口与函数签名

`kg_gen.py` 不是一个完整 pipeline 实现，而是一个继承 `AutoGraph` 的专用 wrapper。核心签名如下：

```python
# kg_gen.py:7
class KG_Gen(AutoGraph[NodeSchema, EdgeSchema])

# kg_gen.py:8-9
def __init__(self, llm_client: BaseChatModel, embedder: Embeddings, chunk_size: int = 2048, chunk_overlap: int = 256, max_workers: int = 10, verbose: bool = False)
```

第一阶段和第二阶段的实际 LLM 调用由父类 `AutoGraph` 执行；`KG_Gen.__init__` 只是向父类注入 schema、key extractor、edge consistency extractor、两阶段模式、prompt 和 merge strategy（`kg_gen.py:10-12`）。

### 1.2 第一次 LLM 调用：entities only

第一次调用使用 `KG_Gen_NODE_EXTRACTION_PROMPT`，目标是从 `source_text` 中抽实体。源码中的 `NodeSchema` 只有 `name: str` 字段，字段说明要求实体名准确且来自源文本（`kg_gen.py:2-3`）。该 prompt 的约束可以归纳为：

- 抽取 source text 中关键实体，实体可作为 KG 的 subject 或 object。
- 实体类型覆盖 people / organizations / locations / concepts / events。
- 要求 thorough / comprehensive，避免遗漏重要实体。
- 实体名应尽量是源文本中的 exact match。
- 每个实体应为单个名称或简短标识。

参数层面，`kg_gen.py` 自身没有设置 `temperature`、`max_tokens` 或模型名；这些由传入的 `llm_client: BaseChatModel` 决定。源码 docstring 示例使用 `ChatOpenAI(model="gpt-4o-mini", temperature=0)`，但这只是示例，不是 `KG_Gen` 内部默认参数（`kg_gen.py:8-9`）。`KG_Gen.__init__` 自身可控的执行参数是 `chunk_size=2048`、`chunk_overlap=256`、`max_workers=10`、`verbose=False`（`kg_gen.py:8-9`）。

### 1.3 第二次 LLM 调用：relations given known nodes

第二次调用使用 `KG_Gen_EDGE_EXTRACTION_PROMPT`，目标是从同一 `source_text` 中抽 subject-predicate-object triples。源码中的 `EdgeSchema` 字段为：

- `subject: str`
- `predicate: str`
- `object: str`

其中 `subject` / `object` 字段说明都要求必须精确匹配已抽实体列表（`kg_gen.py:3-4`）。edge prompt 进一步约束：

- subject 和 object 必须来自 provided entities list。
- 不在 provided list 的实体不得用于边。
- predicate 应简洁、描述性。
- triple 必须忠实于源文本。
- 尽量抽出文本中所有关系。

### 1.4 known_nodes 注入方式

`kg_gen.py` 中可验证的 known_nodes 注入方式是：第二阶段 prompt 在 `# Provided Entities` 标题下放置 `{known_nodes}` 占位符，并且该块位于 `### Source Text: {source_text}` 之前（`kg_gen.py:5-7`）。

该文件本身没有展示 `AutoGraph` 如何把第一阶段 nodes 序列化成 `{known_nodes}`，因此无法从 `kg_gen.py` 证明它最终是 JSON、Python repr、换行字符串还是 bullet list。可确定的事实只有：

- 占位符名是 `known_nodes`。
- 位置在 source text 之前。
- 第二阶段 prompt 把该块称为 provided entities list。
- edge schema 和 edge prompt 都要求 subject/object 与该 list 精确匹配。

### 1.5 错误处理：src/dst 不在已抽 entities 时

`kg_gen.py` 没有显式写出 “未知 subject/object 时 filter / fallback / raise” 的分支。它通过三层机制把问题交给 `AutoGraph`：

- schema 字段说明约束 `subject` / `object` 必须来自实体列表（`kg_gen.py:3-4`）。
- edge prompt 约束不在 provided list 的实体不得用于边（`kg_gen.py:5-7`）。
- `nodes_in_edge_fn = lambda x: (x.subject, x.object)` 告诉 `AutoGraph` 一条边连接哪些 node（`kg_gen.py:10-12`）。

因此，KG-Gen wrapper 的可证结论是：它在 prompt/schema/extractor 层声明一致性约束，但本文件没有给出未知节点关系的具体处理策略。若 BOT050 借鉴，应在本地显式实现交叉引用校验：第二阶段输出中任何 `src_label` / `dst_label` / `member_labels` / `anchored_entity_labels` 不在 `known_nodes` 中时，先重试，仍失败则拒绝该次抽取，而不是依赖 prompt 自律。

### 1.6 merge_strategy 与最终 KG 合并

KG-Gen 的合并策略在 `super().__init__` 调用中传入：

- `node_key_extractor`: 以 node `name` 去重。
- `edge_key_extractor`: 以 `subject|predicate|object` 三元组去重。
- `nodes_in_edge_extractor`: 以 `(subject, object)` 声明边连接的节点。
- `node_strategy_or_merger=MergeStrategy.KEEP_EXISTING`。
- `edge_strategy_or_merger=MergeStrategy.KEEP_EXISTING`。

这些均位于 `KG_Gen.__init__` 的父类初始化配置中（`kg_gen.py:10-12`）。也就是说，两阶段输出不是在 `kg_gen.py` 里手写 concat，而是交给 `AutoGraph` / OMem：先收 nodes，再收 edges，按 key extractor 和 `KEEP_EXISTING` 合并。

`kg_gen.py` 还提供后置 SemHash 去重：

```python
# kg_gen.py:11-12
def _deduplicate_graph(self, graph_data: AutoGraphSchema[NodeSchema, EdgeSchema], threshold: float = 0.9) -> AutoGraphSchema[NodeSchema, EdgeSchema]

# kg_gen.py:15-18
def deduplicate(self, threshold: float = 0.9) -> "KG_Gen"
def self_deduplicate(self, threshold: float = 0.9) -> "KG_Gen"
```

该 helper 先对 node names 做 embedding，再用 SemHash 找重复项，最后把 duplicate node name 映射到保留名，并同步 remap edge.subject / edge.object（`kg_gen.py:13-20`）。这属于显式后处理，不是两阶段 prompt 本身的一部分。

## 2. BOT050 兼容版两阶段 prompt 草案（中文）

设计原则：

- 沿用 BOT050 `DOC_EXTRACT_PROMPT` 的 tone：中文医疗卫生政策研究助手、严格 JSON schema、严禁自然语言回复、严禁 PBM（`prompts.py:78-178`, `prompts.py:383-408`）。
- 沿用 `ExtractionResult` 顶层字段，避免引入新 schema；第一阶段只允许 `entities` 非空，第二阶段只允许 `relations` / `groups` / `issues` 非空（`schemas.py:98-106`）。
- `ActorType` 以实际 `types.py` 为准：`government / payer / provider / supplier / patient / intermediary / platform / association / charity / instrument / media / other`（`types.py:37-57`）。其中 `platform` / `instrument` 是 legacy 兼容值，新实体优先用 actor-only 分类，非 actor 迁移到 NodeKind 的问题留给 Phase 3 实施时决定（`types.py:17-34`, `types.py:60-76`）。

### 2.1 第一阶段 — entities only prompt

```text
你是中国医疗卫生政策研究的知识图谱抽取助手。

# 任务
给定一个政策场景、一份文档片段，本轮只抽取该片段中出现或强相关的政策主体/工具/平台实体。
不要抽取关系、群组、问题；这些将在第二阶段基于已抽实体完成。

# 场景上下文
- 场景名称: {scene_name}
- 场景描述: {scene_description}

# 文档上下文
- 文档标题: {document_title}
- chunk_index: {chunk_index}
- chunk_offset: {chunk_offset}

# 已有实体（existing entities，可在 alignment.suggested_match_id 中引用）
{existing_entity_labels}

# 文档片段
{chunk_text}

# 受控词汇
ActorType 枚举值只能是：
government / payer / provider / supplier / patient / intermediary / platform / association / charity / instrument / media / other

Severity 枚举值只能是：
critical / high / medium / low

中国语境中第三方管理使用 TPA，严禁输出 PBM；若原文出现 PBM，也必须规范化为 TPA。

# 实体抽取规则
1. 只抽 entities。不要新增 relations / groups / issues 的内容。
2. entity.label 使用规范中文名称；英文名、简称、历史叫法放入 aliases。
3. actor_type 必须使用上方 ActorType 枚举值，不得输出 type/name/category 等替代字段。
4. description_short 用一句话说明该实体在本 chunk 中的角色。
5. alignment 必须完整给出 suggested_match_id、confidence、reasoning。
6. 严禁猜测文本没有支持的政策细节。

# JSON Schema 字段铁律
顶层必须是 ExtractionResult 形状：
- entities: list[ExtractedEntity]，本阶段唯一可非空字段
- relations: 必须是 []
- groups: 必须是 []
- issues: 必须是 []
- chunk_meta: 若无法确定可为 []
- raw_llm_responses: 若无法确定可为 []

ExtractedEntity 字段必须是：
- label: str
- actor_type: ActorType
- description_short: str
- aliases: list[str]
- attributes: dict[str, object]
- alignment: AlignmentHint

AlignmentHint 字段必须是：
- suggested_match_id: str | null
- confidence: 0.0 到 1.0 的数字
- reasoning: str

# 输出协议
严禁自然语言解释。必须调用 submit_extraction 工具，input 必须是合法 ExtractionResult JSON。
输出前自检：是否只填了 entities；是否所有 actor_type 均在枚举内；是否没有 PBM。
```

### 2.2 第二阶段 — relations/groups/issues given known entities prompt

建议的 `known_nodes` 注入格式为 JSON array，保留 label、actor_type、aliases，方便模型做实体归一，同时让程序可按 `label` 做严格校验：

```json
[
  {"label": "国家医保局", "actor_type": "government", "aliases": ["医保局", "NHSA"]},
  {"label": "商业保险公司", "actor_type": "payer", "aliases": ["商保公司"]}
]
```

完整 prompt：

````text
你是中国医疗卫生政策研究的知识图谱抽取助手。

# 任务
给定一个政策场景、一份文档片段，以及第一阶段已经抽出的 known_nodes。
本轮只基于 known_nodes 抽取 relations、groups、issues。
不要新增实体，不要改写 known_nodes 的 label。

# 场景上下文
- 场景名称: {scene_name}
- 场景描述: {scene_description}

# 文档上下文
- 文档标题: {document_title}
- chunk_index: {chunk_index}
- chunk_offset: {chunk_offset}

# known_nodes（唯一允许引用的实体）
```json
{known_nodes_json}
```

# 文档片段
{chunk_text}

# 受控词汇
EdgeType / interaction_type 枚举值只能是：
money_flow / information_flow / service_flow / policy_flow / contractual / other

GroupSemanticType 枚举值只能是：
process / institutional / geographic / informal

IssueStatus 枚举值只能是：
open / in_progress / resolved

Severity 枚举值只能是：
critical / high / medium / low

中国语境中第三方管理使用 TPA，严禁输出 PBM；若原文出现 PBM，也必须规范化为 TPA。

# 严格引用规则
1. relation.src_label 和 relation.dst_label 必须逐字等于 known_nodes 中某个 label。
2. group.member_labels 的每一项必须逐字等于 known_nodes 中某个 label。
3. issue.anchored_entity_labels 的每一项必须逐字等于 known_nodes 中某个 label。
4. issue.anchored_relation_labels 必须引用本轮输出的 relation.label；如 relation.label 存在歧义，可用 "src_label → dst_label | rel_label" 形式。
5. 如果文本中出现一个重要主体但不在 known_nodes 中，不要创建实体，也不要把它塞进 src_label/dst_label；可在 raw_llm_responses 中记录 "missing_entity:<名称>" 供后续审查。

# JSON Schema 字段铁律
顶层必须是 ExtractionResult 形状：
- entities: 必须是 []
- relations: list[ExtractedRelation]
- groups: list[ExtractedGroup]
- issues: list[ExtractedIssue]
- chunk_meta: 若无法确定可为 []
- raw_llm_responses: 若无法确定可为 []

ExtractedRelation 字段必须是：
- src_label: str
- dst_label: str
- label: str
- interaction_type: EdgeType
- direction: "directed" 或 "undirected"，默认 directed
- description_short: str，少于 30 字
- description_detailed: str，50-200 字，必须引用片段中的具体叙述
- attributes: dict[str, object]
- alignment: AlignmentHint

ExtractedGroup 字段必须是：
- label: str
- semantic_type: GroupSemanticType
- member_labels: list[str]
- description: str
- alignment: AlignmentHint

ExtractedIssue 字段必须是：
- label: str，少于 30 字
- severity: critical / high / medium / low
- status: open / in_progress / resolved，默认 open
- description: str，50-200 字
- anchored_entity_labels: list[str]
- anchored_relation_labels: list[str]
- resolution_notes: str | null

AlignmentHint 字段必须是：
- suggested_match_id: str | null
- confidence: 0.0 到 1.0 的数字
- reasoning: str

# 输出协议
严禁自然语言解释。必须调用 submit_extraction 工具，input 必须是合法 ExtractionResult JSON。
输出前自检：是否 entities=[]；是否所有 src_label/dst_label/member_labels/anchored_entity_labels 都来自 known_nodes；是否 interaction_type、semantic_type、status、severity 均在枚举内；是否没有 PBM。
````

## 3. GLMProvider 新增方法签名

### 3.1 extract_entities_only

```python
async def extract_entities_only(
    self,
    *,
    chunk_text: str,
    chunk_index: int,
    chunk_offset: tuple[int, int],
    existing_entities: list[Entity],
    scene: Scene,
    document_meta: DocumentMeta,
    progress_cb: ProgressCallback | None = None,
) -> ExtractionResult:
    """Extract only entities from one document chunk.

    This is the first stage of BOT050's KG-Gen-style two-stage extraction.
    The implementation should render an entities-only document prompt, call the
    same GLM dual-track tool-use / JSON fallback machinery used by
    `extract_from_chunk`, and validate the result with BOT050's existing
    `ExtractionResult` Pydantic schema.

    Return semantics:
        The returned `ExtractionResult.entities` contains the extracted
        `ExtractedEntity` objects for this chunk. `relations`, `groups`, and
        `issues` must be empty lists. `chunk_meta` and `raw_llm_responses` may
        follow the same doc-extract convention as `extract_from_chunk`.

    Error handling expectation:
        The method should preserve GLMProvider's existing retry behavior:
        malformed JSON, tool-use protocol violations, and Pydantic validation
        errors receive correction hints up to the configured attempt limit, then
        surface as `LLMOutputError` / provider errors in the same style as
        `_extract_with_dual_track`. It must also keep the existing
        post-processing guarantees such as PBM -> TPA rewriting and enum
        normalization before validation.

    Difference from single-pass extraction:
        Unlike `extract_from_chunk`, this method intentionally does not ask the
        model to infer relations, groups, or issues. Its output is the closed
        entity vocabulary that stage two must use as `known_nodes`.
    """
```

### 3.2 extract_relations_given_entities

```python
async def extract_relations_given_entities(
    self,
    *,
    chunk_text: str,
    chunk_index: int,
    chunk_offset: tuple[int, int],
    existing_entities: list[Entity],
    known_entities: list[ExtractedEntity],
    scene: Scene,
    document_meta: DocumentMeta,
    progress_cb: ProgressCallback | None = None,
) -> ExtractionResult:
    """Extract relations, groups, and issues using a closed entity set.

    This is the second stage of BOT050's KG-Gen-style two-stage extraction.
    `known_entities` is the entity vocabulary produced by
    `extract_entities_only`; the implementation should inject it into the
    prompt as a machine-readable `known_nodes` block and instruct the model not
    to create new entities.

    Return semantics:
        The returned `ExtractionResult.entities` must be an empty list.
        `relations`, `groups`, and `issues` contain only structures whose
        labels cross-reference the supplied `known_entities` by exact
        `ExtractedEntity.label`. `chunk_meta` and `raw_llm_responses` may follow
        the same doc-extract convention as `extract_from_chunk`.

    Cross-reference validation:
        After Pydantic validation, the implementation is expected to perform
        BOT050-specific reference checks that the schema cannot express:
        every `ExtractedRelation.src_label`, `ExtractedRelation.dst_label`,
        every `ExtractedGroup.member_labels` item, and every
        `ExtractedIssue.anchored_entity_labels` item must be present in
        `{entity.label for entity in known_entities}`. Unknown labels should
        trigger the existing retry/correction path; after retries are exhausted,
        the extraction should fail rather than silently creating orphan edges.

    Difference from single-pass extraction:
        `extract_from_chunk` relies on a prompt rule requiring relations to
        point at entities in the same model output. This method turns that into
        a two-call protocol: the first call fixes the entity set, and the second
        call can only use that set. The expected benefit is lower orphan
        `src_label` / `dst_label` rate at the cost of roughly doubling LLM calls
        per chunk.
    """
```

Required imports if implemented later:

```python
from bot050.llm.provider import DocumentMeta, ProgressCallback
from bot050.llm.schemas import ExtractedEntity, ExtractionResult
from bot050.persistence.models import Entity, Scene
```

## 4. iText2KG / iText2KG* 借鉴评估

### 4.1 可验证材料边界

本轮成功确认 hyper-extract 仓库中存在 `itext2kg.py` 与 `itext2kg_star.py`，它们与 `kg_gen.py` 同在 `hyperextract/methods/typical/` 目录（GitHub tree lines `typical`: `itext2kg.py`, `itext2kg_star.py`, `kg_gen.py`）。但 raw/HTML blob 均因缓存或网络限制未能读取其完整源码。因此，本节不对 iText2KG / iText2KG* 的具体 prompt、函数签名或错误处理作代码级断言。

公开文档层面，Hyper-Extract 把 Methods 作为 Auto-Types 上的一层，并把 KG-Gen、iText2KG、iText2KG* 归入 typical extraction methods；Pypi / README 文档也只说明这类方法是可切换 engine，并未给出 BOT050 所需的 schema-level 行为细节。

### 4.2 KG-Gen vs iText2KG 借鉴差异表

| 能力维度 | KG-Gen（本轮已读源码） | iText2KG / iText2KG*（本轮未读源码） | BOT050 决策 |
|---|---|---|---|
| 两阶段实体→关系协议 | 明确通过 `extraction_mode="two_stage"` 注入父类，第二阶段 prompt 有 `{known_nodes}`（`kg_gen.py:5-7`, `kg_gen.py:10-12`） | 未能验证是否采用同样两阶段，不能据名称推断 | borrow KG-Gen；iText2KG 暂不 borrow |
| known_nodes 位置 | 位于第二阶段 source text 之前，作为 provided entities list（`kg_gen.py:5-7`） | 未能验证 | borrow 位置思想，但 BOT050 明确采用 JSON array |
| schema 极简度 | `NodeSchema.name` + `EdgeSchema.subject/predicate/object`，适合 triple KG（`kg_gen.py:2-4`） | 未能验证 | 不直接 borrow schema；BOT050 保留 `ExtractionResult` |
| orphan edge 防御 | prompt/schema/extractor 三层声明，但本文件未展示 filter/raise 行为（`kg_gen.py:3-4`, `kg_gen.py:10-12`） | 未能验证 | borrow 思路，不 borrow 隐式行为；BOT050 显式校验 unknown label |
| merge / dedup | key extractor + `MergeStrategy.KEEP_EXISTING`，另有 SemHash 后处理（`kg_gen.py:10-20`） | 未能验证 | Phase 2 reducer 已覆盖大部分需求；可借 SemHash 思路做后续实验，不进 Phase 3 最小集 |
| BOT050 受控词汇兼容 | KG-Gen 源码是通用 KG，无 actor_type / interaction_type / issue schema | 未能验证 | 只借两阶段 protocol，不借通用 prompt 文案 |

### 4.3 borrow / not borrow 决策

| 能力 | 决策 | 理由 |
|---|---|---|
| KG-Gen two-stage method registry | borrow | 上游 Phase 3 目标就是 method registry + two-stage。`kg_gen.py` 提供了最小可证实现：`AutoGraph` wrapper、`extraction_mode="two_stage"`、两段 prompt、known_nodes 占位符。 |
| KG-Gen exact triple schema | not borrow | BOT050 不是通用 triple KG；本地 Pydantic schema 已固定为 entities / relations / groups / issues / alignment / chunk_meta / raw_llm_responses。 |
| KG-Gen `KEEP_EXISTING` merge | partial borrow | 思路可参考，但 BOT050 Phase 2 reducer 已按 label / triple / group / issue 语义做结构化合并；Phase 3 不应再引入另一套 OMem merge。 |
| KG-Gen SemHash dedup | not borrow for Phase 3 | 有价值，但属于 reducer/近似去重增强，不是两阶段 prompt 的最小闭环；会引入 embedding、threshold、审计解释问题。 |
| iText2KG / iText2KG* | not borrow for Phase 3 | 本轮未读到源码，无法证明其 prompt、known entity 注入、错误处理、merge behavior 能满足 BOT050。先保守排除，待网络/source 可读后再单独评估。 |
| Hyper-Extract YAML template layer | not borrow | 既有 borrowing spec 已明确 YAML 会冲掉 BOT050 受控词汇；本轮研究没有发现改变该结论的证据。 |

Negative finding：除 KG-Gen 的 two-stage protocol 外，iText2KG / iText2KG* 本轮没有形成可落地借鉴项。Phase 3 应把实验面收窄到 `SinglePassMethod` vs `TwoStageMethod`，不要把未知 engine 同时纳入。

## 5. 待解决问题（留给维护者决定）

1. `known_nodes` 注入是否只包含 label，还是包含 `label / actor_type / aliases`？
   - 本研究建议用 JSON array 且包含三者。只传 label 更接近 KG-Gen 极简模式，但 BOT050 第二阶段需要避免把同一主体换名后输出 orphan relation。

2. 第一阶段是否允许输出 legacy `actor_type=instrument/platform`？
   - 实际 `ActorType` 仍包含这两个枚举值（`types.py:51-55`），但 `ACTOR_KIND_ACTOR_TYPES` 已排除它们（`types.py:60-76`）。Phase 3 实施时需要决定：继续允许 prompt 输出 legacy 值，还是在 two-stage prompt 里强制 instrument/platform 走 NodeKind 后续迁移。

3. 第二阶段 unknown label 的失败语义：raise 还是过滤？
   - KG-Gen wrapper 未显示 filter/raise 行为。BOT050 如果要降低孤儿边风险，建议 raise 并重试；过滤会静默丢关系，研究审计上不如失败透明。

4. 第二阶段若发现 missing entity，是否把它放进 `raw_llm_responses`？
   - prompt 草案建议记录 `missing_entity:<名称>`，但这会把 raw_llm_responses 从纯原始响应/审计字段扩展为轻量 warning channel。需要确认是否接受。

5. 是否新增 `EntitiesOnlyResult` / `RelationsOnlyResult` schema？
   - 本研究为了兼容现有 `derive_tool_schema` 和 `_extract_with_dual_track`，建议先复用 `ExtractionResult` 并用空数组约束阶段输出。若之后测试发现模型经常误填其他字段，再考虑独立 schema。

6. iText2KG / iText2KG* 是否需要二次源码审计？
   - 本轮无法读取完整源码，不能做技术级判断。若 Phase 3 后还要扩展 method registry，可在网络恢复后单独读 `itext2kg.py` / `itext2kg_star.py`，但不建议阻塞 KG-Gen two-stage 实验。

7. GitNexus 索引是否要重建后再实施 Phase 3？
   - 本轮 `list_repos` 显示 BOT003 GitNexus 索引落后 11 commits。由于本任务只允许写目标 spec，未运行可能改写索引的 `npx gitnexus analyze`。Phase 3 真正写代码前应在干净环境重建索引，再按 AGENTS.md 对待修改符号做 impact analysis。
