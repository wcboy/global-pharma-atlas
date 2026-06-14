# BOT050 — Policy Graph Design Specification

| Field | Value |
|---|---|
| **Spec Date** | 2026-04-25 |
| **Status** | Brainstorming complete; ready for `writing-plans` |
| **Scope** | MVP = manual editing + LLM scenario initialization + single-document extraction with merge |
| **Embedding Target** | BOT003 React/Vite shell (deferred to post-MVP — see §5.4 M10) |
| **Companion Docs** | `docs/methodology.md` (to be written in M11) |

---

## 0. Executive Summary

BOT050 is a **policy knowledge-graph editor** built to support qualitative policy research. A researcher gives a scenario description ("商业保险支付"), the system uses an LLM to seed an initial graph of policy actors and their interactions, then incrementally enriches the graph by ingesting documents (interview transcripts, policy texts, literature). Long-form narrative descriptions of each interaction are accumulated as evidence trails so that, in later phases (D/E), policy bottlenecks can be located on specific nodes/edges and traced back to source interviews.

BOT050 ships as **a self-contained service**: a FastAPI backend (DuckDB-persisted) plus a React-Flow-based frontend npm package. It will eventually be mounted into BOT003's web shell as an embedded panel, but MVP polish happens in standalone mode.

---

## 1. Architecture

### 1.1 System Structure

```
┌──────────────────────────── BOT003 web shell (post-MVP integration) ─────────────────────────────┐
│   import { PolicyGraphPanel } from "@bot050/ui"                                                  │
│   <PolicyGraphPanel apiBaseUrl="http://localhost:8050" />                                        │
└──────────────────────────────────────┬───────────────────────────────────────────────────────────┘
                                       │ fetch / SSE
                                       ▼
┌──────────────────────────── BOT050 backend (FastAPI :8050) ──────────────────────────────────────┐
│   REST API (/api/scenes /entities /relations /groups /narratives /ingest /generate /export ...) │
│        │                                                                                         │
│        ▼  Service Layer (single source of truth)                                                 │
│   GraphService · IngestionService · LLMService · NarrativeService                                │
│        │                          │                          │                                   │
│        ▼                          ▼                          ▼                                   │
│   DuckDB graph.duckdb     LLMProvider (ABC)            DocumentIngestor (ABC)                    │
│   single-file persist     ├ GLMProvider ✓              ├ MarkdownIngestor ✓                      │
│                           ├ ClaudeProvider ○           ├ DocxIngestor ✓                          │
│                           └ OpenAIProvider ○           ├ PdfTextIngestor ✓                       │
│                           Strategy: ToolUse + JSON     ├ OcrIngestor ○                           │
│                           Schema dual-track            └ AsrIngestor ○                           │
│                                                                                                  │
│   ✓ MVP implemented   ○ Interface reserved (post-MVP)                                            │
│   (MCP server: post-MVP, thin wrapper above service layer)                                       │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Repository Layout

```
BOT050/
├── BOT_MANIFEST.json              # bot_id, version, llm: enabled, mcp: deferred
├── README.md
├── pyproject.toml                 # FastAPI, duckdb, pydantic, httpx, python-docx, pypdf, dagre, ulid-py
├── backend/
│   └── src/bot050/
│       ├── api/                   # FastAPI routes
│       ├── services/              # GraphService / IngestionService / LLMService / NarrativeService
│       ├── llm/
│       │   ├── base.py            # LLMProvider ABC
│       │   ├── glm_provider.py    # GLM-5.1 via api.svips.org gateway
│       │   ├── claude_provider.py # interface stub, raises NotImplementedError
│       │   ├── openai_provider.py # interface stub
│       │   ├── schemas.py         # ExtractionResult, ExtractedEntity, ExtractedRelation, ExtractedGroup, AlignmentHint
│       │   └── prompts.py         # central PROMPTS registry + few-shot examples
│       ├── ingestors/
│       │   ├── base.py            # DocumentIngestor ABC
│       │   ├── markdown.py · docx.py · pdf_text.py
│       │   ├── ocr.py             # stub
│       │   └── asr.py             # stub
│       ├── persistence/
│       │   ├── db.py              # DuckDB connection management
│       │   ├── migrations/        # numbered SQL migrations
│       │   └── repositories/      # EntityRepo, RelationRepo, GroupRepo, NarrativeRepo, DocumentRepo, JobRepo
│       ├── chunking/
│       │   └── map_reduce.py      # split + concurrent extract + reduce-merge + alignment
│       └── config.py              # env vars: DB_PATH, LLM_PROVIDER, LLM_API_KEY, LLM_BASE_URL, ...
├── frontend/                       # @bot050/ui — npm package + dev vite app
│   ├── package.json               # name: "@bot050/ui", peerDeps: react^19, react-dom^19
│   ├── src/
│   │   ├── PolicyGraphPanel.tsx   # top-level export
│   │   ├── canvas/                # React Flow + CustomNode + CustomEdge + GroupOverlay
│   │   ├── sidebar-left/          # SceneList, ActorCatalog, DocumentList
│   │   ├── sidebar-right/         # SelectionInfo, PropertyEditor, NarrativeList, DocumentIngest
│   │   ├── api/                   # fetch client, SSE subscription
│   │   ├── store/                 # Zustand store
│   │   └── types/                 # auto-generated from backend pydantic
│   └── tsconfig.json              # composite: true (for BOT003 link consumption)
├── tests/
│   ├── backend/                   # unit / integration / llm-golden / api
│   └── frontend/                  # Vitest + RTL + Playwright e2e
├── data/
│   ├── graph.duckdb               # main DB (gitignored)
│   └── samples/                   # docx/pdf for testing
└── docs/
    ├── architecture.md
    ├── methodology.md             # CORE — prompts, taxonomies, thresholds, calibration log
    ├── api.md                     # auto-generated from OpenAPI
    └── frontend-integration.md    # how BOT003 consumes @bot050/ui
```

### 1.3 Three Data Paths

| ID | Path | Flow |
|---|---|---|
| **P1** | Manual editing | Frontend canvas op → `POST /api/entities|relations|groups` → `GraphService` → DuckDB |
| **P2** | LLM scene initialization | "✨ Initialize" → `POST /api/scenes/{id}/generate` → `LLMService.generate_initial_scene(prompt)` → ExtractionResult preview → user `d1/d2/d3` decision → `POST /api/ingestion/{job}/merge` |
| **P3** | Document extraction | Drop file → `POST /api/scenes/{id}/ingest` → `IngestionService` selects ingestor → text → `chunking.map_reduce` (split + concurrent extract + cross-chunk merge + alignment) → preview → `d1/d2/d3` decision → merge |

### 1.4 Deploy / Launch

```bash
# Backend
cd BOT050 && pip install -e .
DB_PATH=./data/graph.duckdb \
LLM_PROVIDER=glm \
LLM_BASE_URL=https://api.svips.org \
LLM_API_KEY=$(cat ../config.sh | grep GLM_KEY | cut -d= -f2) \
HTTP_PROXY=http://127.0.0.1:7897 \
uvicorn bot050.api.main:app --port 8050 --reload

# Frontend (standalone development; bypasses BOT003)
cd BOT050/frontend && npm i && npm run dev   # :5174

# Future BOT003 embedding (post-MVP, M10):
# cd BOT003/web && npm install file:../BOT050/frontend
# add route → import { PolicyGraphPanel } from "@bot050/ui"
```

---

## 2. Data Model

### 2.1 Controlled Vocabularies

```python
class ActorType(str, Enum):
    GOVERNMENT    = "government"     # 中央部委、省级、地市级、监管机构（含金监局/医保局）
    PAYER         = "payer"          # 医保局、商保公司、统筹账户
    PROVIDER      = "provider"       # 医院、诊所、药房、互联网医院
    SUPPLIER      = "supplier"       # 药企、器械商、第三方服务
    PATIENT       = "patient"        # 普通/慢病/特殊人群
    INTERMEDIARY  = "intermediary"   # 行业协会、咨询、TPA（NOT PBM — 国内本土术语为 TPA）
    OTHER         = "other"
    # User-defined types stored as "custom:xxx" in actor_types table

class EdgeType(str, Enum):
    MONEY_FLOW       = "money_flow"
    INFORMATION_FLOW = "information_flow"
    SERVICE_FLOW     = "service_flow"
    POLICY_FLOW      = "policy_flow"
    CONTRACTUAL      = "contractual"
    OTHER            = "other"

class GroupSemanticType(str, Enum):
    PROCESS       = "process"        # 流程链路（医保结算闭环）
    INSTITUTIONAL = "institutional"  # 制度归属（公立医疗体系）
    GEOGRAPHIC    = "geographic"     # 地理范围（东部沿海试点 / 全国 / 长三角）
    INFORMAL      = "informal"

class CreatedVia(str, Enum):
    MANUAL         = "manual"
    LLM_SCENE_INIT = "llm_scene"
    LLM_DOC        = "llm_doc"
```

**Locale note (critical for prompts)**: in Chinese policy research, third-party administrators are called **TPA**, not PBM. PBM is a US-specific term. Prompt templates must bias the LLM to output TPA when the Chinese context applies, and a post-process hook must rewrite `"PBM"` → `"TPA"` defensively.

### 2.2 DuckDB DDL (MVP)

```sql
-- 0. schema_versions: DDL evolution audit
CREATE TABLE schema_versions (
  version INTEGER PRIMARY KEY,
  applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  description VARCHAR
);

-- 1. scenes
CREATE TABLE scenes (
  id              VARCHAR PRIMARY KEY,
  name            VARCHAR NOT NULL UNIQUE,
  description     VARCHAR,
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  tags            JSON DEFAULT '[]',
  extra           JSON DEFAULT '{}',
  deleted_at      TIMESTAMP,
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. actor_types (controlled + extensible)
CREATE TABLE actor_types (
  type_key       VARCHAR PRIMARY KEY,        -- "government" / "custom:foo"
  display_name   VARCHAR NOT NULL,
  default_color  VARCHAR,
  default_shape  VARCHAR DEFAULT 'rect',
  is_builtin     BOOLEAN DEFAULT TRUE,
  attributes     JSON DEFAULT '{}',
  extra          JSON DEFAULT '{}',
  created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
-- On startup, seed 7 builtins: government, payer, provider, supplier, patient, intermediary, other

-- 3. entities (globally shared across scenes)
CREATE TABLE entities (
  id                VARCHAR PRIMARY KEY,
  label             VARCHAR NOT NULL,
  actor_type        VARCHAR NOT NULL REFERENCES actor_types(type_key),
  description_short VARCHAR,
  aliases           JSON DEFAULT '[]',
  source_refs       JSON DEFAULT '[]',
  created_via       VARCHAR NOT NULL,
  schema_version    INTEGER DEFAULT 1,
  attributes        JSON DEFAULT '{}',
  tags              JSON DEFAULT '[]',
  extra             JSON DEFAULT '{}',
  embedding         BLOB,                     -- post-MVP: semantic dedup
  deleted_at        TIMESTAMP,
  created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_entities_actor_type ON entities(actor_type);
CREATE INDEX idx_entities_label ON entities(label);

-- 4. relations (scoped by scene_ids JSON array)
CREATE TABLE relations (
  id                VARCHAR PRIMARY KEY,
  src_id            VARCHAR NOT NULL REFERENCES entities(id),
  dst_id            VARCHAR NOT NULL REFERENCES entities(id),
  scene_ids         JSON DEFAULT '[]',
  label             VARCHAR NOT NULL,
  interaction_type  VARCHAR NOT NULL,
  direction         VARCHAR NOT NULL DEFAULT 'directed',
  description_short VARCHAR,
  source_refs       JSON DEFAULT '[]',
  created_via       VARCHAR NOT NULL,
  schema_version    INTEGER DEFAULT 1,
  attributes        JSON DEFAULT '{}',
  tags              JSON DEFAULT '[]',
  extra             JSON DEFAULT '{}',
  embedding         BLOB,
  deleted_at        TIMESTAMP,
  created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_relations_src ON relations(src_id);
CREATE INDEX idx_relations_dst ON relations(dst_id);

-- 5. groups (dashed boundary regions)
CREATE TABLE groups (
  id                VARCHAR PRIMARY KEY,
  label             VARCHAR NOT NULL,
  member_node_ids   JSON DEFAULT '[]',
  scene_ids         JSON DEFAULT '[]',
  description       VARCHAR,
  semantic_type     VARCHAR NOT NULL,
  source_refs       JSON DEFAULT '[]',
  created_via       VARCHAR NOT NULL,
  schema_version    INTEGER DEFAULT 1,
  attributes        JSON DEFAULT '{}',
  tags              JSON DEFAULT '[]',
  extra             JSON DEFAULT '{}',
  deleted_at        TIMESTAMP,
  created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 6. narratives (long-form scenario descriptions, sole truth source for "detailed" descriptions)
CREATE TABLE narratives (
  id              VARCHAR PRIMARY KEY,
  parent_type     VARCHAR NOT NULL,           -- 'entity' | 'relation'
  parent_id       VARCHAR NOT NULL,
  scene_id        VARCHAR REFERENCES scenes(id),
  text            VARCHAR NOT NULL,
  source_ref      VARCHAR REFERENCES documents(id),
  content_hash    VARCHAR,                    -- SHA256(normalize(text)) — exact dedup
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  embedding       BLOB,
  extracted_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at      TIMESTAMP
);
CREATE INDEX idx_narratives_parent ON narratives(parent_type, parent_id);
CREATE INDEX idx_narratives_hash ON narratives(content_hash);

-- 7. documents (uploaded source files)
CREATE TABLE documents (
  id              VARCHAR PRIMARY KEY,
  filename        VARCHAR NOT NULL,
  mime_type       VARCHAR,
  ingestor_used   VARCHAR,
  file_path       VARCHAR,
  text_extracted  VARCHAR,
  language        VARCHAR,
  scene_id        VARCHAR REFERENCES scenes(id),
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  uploaded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at      TIMESTAMP
);

-- 8. generic_links (D/E phase reservation: built but unused in MVP)
CREATE TABLE generic_links (
  id          VARCHAR PRIMARY KEY,
  src_type    VARCHAR NOT NULL,
  src_id      VARCHAR NOT NULL,
  dst_type    VARCHAR NOT NULL,
  dst_id      VARCHAR NOT NULL,
  link_kind   VARCHAR NOT NULL,                -- 'problem_on' | 'solves' | 'composite_of' | ...
  scene_id    VARCHAR REFERENCES scenes(id),
  attributes  JSON DEFAULT '{}',
  extra       JSON DEFAULT '{}',
  created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at  TIMESTAMP
);
CREATE INDEX idx_glinks_src  ON generic_links(src_type, src_id);
CREATE INDEX idx_glinks_dst  ON generic_links(dst_type, dst_id);
CREATE INDEX idx_glinks_kind ON generic_links(link_kind);

-- 9. ingestion_jobs (async extraction state machine)
CREATE TABLE ingestion_jobs (
  id              VARCHAR PRIMARY KEY,
  document_id     VARCHAR REFERENCES documents(id),
  scene_id        VARCHAR REFERENCES scenes(id),
  trigger_mode    VARCHAR NOT NULL,            -- 'd1' | 'd2' | 'd3'
  status          VARCHAR NOT NULL,            -- 'pending'|'extracting'|'awaiting_review'|'merging'|'done'|'failed'|'cancelled'
  result          JSON,                        -- ExtractionResult preview payload
  error           VARCHAR,
  llm_provider    VARCHAR,
  llm_token_in    INTEGER,
  llm_token_out   INTEGER,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  completed_at    TIMESTAMP
);
```

### 2.3 Shared Base Models

```python
# backend/src/bot050/persistence/models.py
class ExtensibleBase(BaseModel):
    id: str
    schema_version: int = 1
    attributes: dict = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict = Field(default_factory=dict)
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

class Entity(ExtensibleBase):
    label: str
    actor_type: str
    description_short: str | None = None
    aliases: list[str] = []
    source_refs: list[str] = []
    created_via: CreatedVia
    embedding: bytes | None = None
# Relation, Group, Narrative, Document, GenericLink follow the same pattern.
```

TypeScript types are auto-generated from pydantic via `datamodel-code-generator` into `frontend/src/types/`. Manual TS type maintenance is forbidden — schema drift between backend and frontend is the single most common failure mode for this kind of system.

### 2.4 Key Query Patterns

```sql
-- Visible entities for a scene (entities reachable through scene-scoped relations)
SELECT DISTINCT e.* FROM entities e
JOIN relations r ON (r.src_id = e.id OR r.dst_id = e.id)
WHERE list_contains(r.scene_ids, ?scene_id)
  AND e.deleted_at IS NULL AND r.deleted_at IS NULL;

-- Visible relations for a scene
SELECT * FROM relations
WHERE list_contains(scene_ids, ?scene_id) AND deleted_at IS NULL;

-- Narratives attached to a relation, scene-scoped
SELECT * FROM narratives
WHERE parent_type='relation' AND parent_id=?
  AND (scene_id=?scene_id OR scene_id IS NULL)
  AND deleted_at IS NULL
ORDER BY extracted_at DESC;

-- Entity alignment: exact + alias match
SELECT * FROM entities
WHERE deleted_at IS NULL
  AND (lower(label) = lower(?candidate)
    OR list_contains(aliases, ?candidate));
```

### 2.5 Evolution Anchors

| Anchor | MVP State | Activates |
|---|---|---|
| `embedding` BLOB on entity/relation/narrative | Empty | D-phase semantic dedup |
| `generic_links` table | Built, unused | D-phase problem layer; E-phase composite-of |
| `extra` JSON column | Available | Any unplanned field — safe dumping ground |
| `composite_of` field | Not built | E-phase, expressed via `generic_links(link_kind='composite_of')` |
| `description_detailed` field | Removed; narratives are sole truth source | — |

---

## 3. Methodology — LLM Extraction & Merging

> Detailed prompt templates, full few-shot examples, and threshold calibration log live in **`docs/methodology.md`** (written in M11). This section locks the contracts and algorithms.

### 3.1 LLM Output Schemas

```python
# backend/src/bot050/llm/schemas.py
class ExtractedEntity(BaseModel):
    label: str
    actor_type: ActorType                 # must be in controlled vocabulary
    description_short: str
    aliases: list[str] = []
    attributes: dict = {}
    alignment: AlignmentHint              # LLM-self-reported alignment

class ExtractedRelation(BaseModel):
    src_label: str                         # uses label, not id (id doesn't exist yet)
    dst_label: str
    label: str
    interaction_type: EdgeType
    direction: Literal["directed","undirected"] = "directed"
    description_short: str
    description_detailed: str              # narrative text — becomes a narrative row at merge
    attributes: dict = {}
    alignment: AlignmentHint

class ExtractedGroup(BaseModel):
    label: str
    semantic_type: GroupSemanticType
    member_labels: list[str]
    description: str
    alignment: AlignmentHint

class AlignmentHint(BaseModel):
    suggested_match_id: str | None = None  # LLM-suggested match to existing entity
    confidence: float                       # 0~1, LLM-self-reported
    reasoning: str

class ExtractionResult(BaseModel):
    entities: list[ExtractedEntity]
    relations: list[ExtractedRelation]
    groups: list[ExtractedGroup]
    chunk_meta: list[ChunkMeta] = []        # populated for doc extraction only
    raw_llm_responses: list[str] = []       # debug trail

class ChunkMeta(BaseModel):
    chunk_index: int
    char_offset_start: int
    char_offset_end: int
    entity_indices: list[int]
    relation_indices: list[int]
```

### 3.2 LLMProvider Abstraction (Generalized)

```python
class LLMProvider(ABC):
    @abstractmethod
    async def generate_initial_scene(
        self, scene_name: str, scene_description: str,
        existing_entities: list[Entity],
        constraints: SceneGenerationConstraints
    ) -> ExtractionResult: ...

    @abstractmethod
    async def extract_from_chunk(
        self, chunk_text: str, chunk_index: int, chunk_offset: tuple[int,int],
        existing_entities: list[Entity], scene: Scene, document_meta: DocumentMeta,
        target_schema: type[BaseModel] = ExtractionResult     # ← generalized for D-phase
    ) -> BaseModel: ...

    @property
    @abstractmethod
    def supports_tool_use(self) -> bool: ...
```

**Dual-track strategy** (i + ii both implemented):

```python
async def _call_with_dual_track(self, prompt, schema_class):
    if self.supports_tool_use:
        return await self._tool_call(prompt, schema_class)        # strategy i
    for attempt in range(3):                                       # strategy ii
        raw = await self._raw_call(prompt + json_schema_hint(schema_class))
        try:
            return schema_class.model_validate_json(extract_json_block(raw))
        except ValidationError as e:
            prompt = self._add_correction_hint(prompt, raw, e)
    raise LLMOutputError(...)
```

### 3.3 Map-Reduce Document Extraction Pipeline

```
upload → IngestionService → Ingestor (md/docx/pdf_text) → raw text
   → chunking.split (≤6000 zh chars per chunk, 200 char overlap, paragraph-aware)
   → MAP: asyncio.gather([llm.extract_from_chunk(c, existing, ...) for c in chunks], semaphore=5)
   → REDUCE:
       R1. cross-chunk entity merge (label/alias overlap)
       R2. entity alignment to existing graph (3-stage — see §3.4)
       R3. cross-chunk relation merge + relation linking (resolve src_label/dst_label → entity_id)
       R4. group merge (label-equality, member_labels union)
       R5. construct ExtractionResult preview with match_kind tags
   → ingestion_job.result = preview
   → status = 'awaiting_review' → frontend SSE notified
```

**Concurrency**: `asyncio.Semaphore(5)` caps concurrent LLM calls per ingestion. Configurable via `LLM_MAX_CONCURRENCY` env var.

### 3.4 Entity Alignment (Three-Stage)

Applied in strict order; first hit wins:

| Stage | Method | Marker | Threshold |
|---|---|---|---|
| **S1 Exact** | `lower(label) == lower(candidate)` OR `candidate ∈ aliases` | `match_kind = exact` / `alias` | hit-or-miss |
| **S2 Fuzzy** | `rapidfuzz.token_sort_ratio` ≥ threshold AND `actor_type` matches | `match_kind = fuzzy` | ratio ≥ 92 |
| **S3 LLM hint** | LLM's self-reported `alignment.suggested_match_id` + confidence | `match_kind = llm_suggested` | confidence ≥ 0.75 |
| **S4 No match** | New entity | `match_kind = new` | — |

**Conflict**: S2 hit but S3 LLM suggested a *different* id → `match_kind = conflict`, forces user resolution even in d1 mode (auto-downgrades to d2).

**Validation guard**: if LLM's `suggested_match_id` doesn't exist in `existing_entities`, ignore it (hallucination defense).

### 3.5 Relation Alignment

Triple-equality only: `(src_id, dst_id, interaction_type)`. No fuzzy matching on relation labels (intentional — relation label vocabulary is too free-form; narratives carry the nuance instead).

- Triple match → no new relation, but `description_detailed` becomes a narrative on the existing relation
- Triple match with conflicting `direction` → `conflict`, user must decide
- Either endpoint is a new entity → new relation (even with identical label)

### 3.6 Narrative Dedup & Merge

```python
def upsert_narrative(parent_type, parent_id, scene_id, text, source_ref):
    content_hash = sha256(normalize(text))   # normalize: lowercase + strip whitespace + strip punct
    if narrative_repo.find_by_hash(content_hash, parent_id):
        return                               # exact match: skip
    narrative_repo.insert(parent_type, parent_id, scene_id, text, source_ref, content_hash)
```

Each new ingestion appends new narratives; only exact-content duplicates are skipped. D-phase will upgrade dedup from hash to embedding-cosine ≥ 0.95.

### 3.7 Confidence × Trigger-Mode Interaction

```
auto-accept (d1) condition:
  ALL extracted items satisfy:
    match_kind ∈ {exact, alias} OR
    (match_kind == fuzzy AND ratio ≥ 95) OR
    match_kind == new (no conflicts)
  AND no item has match_kind == conflict

If d1 condition fails → silently downgrade to d2 (user must review).
d2/d3 always go to the review modal.
```

### 3.8 Scene Initialization vs Document Extraction

Scene initialization is "from prompt only" — no chunking, no Map step. But it **does** run R2 alignment against the global entity pool, because new scenes can reference entities that already exist.

```python
async def generate_initial_scene(scene_id, prompt):
    scene = scene_repo.get(scene_id)
    existing = entity_repo.list_alive()
    result = await llm.generate_initial_scene(
        scene_name=scene.name, scene_description=prompt,
        existing_entities=existing,
        constraints=SceneGenerationConstraints(
            min_entities=4, max_entities=15,    # protect researcher cognitive bandwidth
            min_relations=3, max_relations=25,
            require_groups=True
        )
    )
    aligned = await alignment_service.align(result, existing)
    return ingestion_job.set_preview(aligned)   # same review flow as doc extraction
```

### 3.9 Prompt Centralization

`backend/src/bot050/llm/prompts.py` is the single source. Each prompt has:
- `system` (role + controlled vocabularies + locale rules: TPA not PBM)
- `user_template` (Jinja2-style placeholders)
- `examples` (few-shot demonstrations)

MVP includes 2 scene-init few-shot (商保支付 simplified, 集采流程 simplified) + 1 doc-extract few-shot (with cross-chunk merge example). Full prompts and calibration log live in `docs/methodology.md`.

### 3.10 Error Recovery

| Failure | Recovery |
|---|---|
| LLM output not JSON | Retry up to 3× with error feedback in next prompt |
| pydantic validation fails | Retry up to 3× with field-level correction hint |
| LLM returns unknown `actor_type` | Fallback to `OTHER`, store original in `attributes.actor_type_raw` |
| LLM references `src_label` not in extracted entities | Insert stub entity (`actor_type=OTHER`), flag in review |
| LLM returns "PBM" | Post-process rewrite to "TPA" + log warning |
| LLM call timeout (>60s) | That chunk fails; siblings succeed; preview marks "chunk N failed" |
| Ingestor parse error (corrupt docx, image-only PDF) | `documents.text_extracted=NULL`, job → `failed` |

### 3.11 Reference Example Output (商保支付 scene init)

```jsonc
{
  "entities": [
    { "label": "投保用户", "actor_type": "patient", "aliases": ["参保人","被保险人"], ... },
    { "label": "商业保险公司", "actor_type": "payer", "aliases": ["商保公司"], ... },
    { "label": "国家金融监督管理总局", "actor_type": "government",
      "aliases": ["金监局","金融监管总局","NFRA"], ... },
    { "label": "国家医保局", "actor_type": "government", "aliases": ["医保局","NHSA"], ... },
    { "label": "TPA 第三方管理公司", "actor_type": "intermediary", "aliases": ["TPA"],
      "attributes": {"locale_note":"国内本土术语，区别于美国 PBM"}, ... },
    { "label": "三甲医院", "actor_type": "provider", ... },
    { "label": "药房", "actor_type": "provider", ... },
    { "label": "药企", "actor_type": "supplier", ... }
  ],
  "relations": [
    { "src_label": "投保用户", "dst_label": "商业保险公司",
      "label": "缴纳保费", "interaction_type": "money_flow", ... },
    { "src_label": "商业保险公司", "dst_label": "三甲医院",
      "label": "理赔结算", "interaction_type": "money_flow", ... },
    { "src_label": "商业保险公司", "dst_label": "药企",
      "label": "特药定向结算", "interaction_type": "money_flow",
      "description_detailed": "针对创新药、罕见病用药等高价品类，部分商保产品通过 TPA 与药企直接签订定向结算协议..." },
    { "src_label": "商业保险公司", "dst_label": "药企",
      "label": "供货采购协议", "interaction_type": "contractual", ... },
    { "src_label": "国家金融监督管理总局", "dst_label": "商业保险公司",
      "label": "保险产品备案与合规审查", "interaction_type": "policy_flow", ... },
    { "src_label": "TPA 第三方管理公司", "dst_label": "三甲医院",
      "label": "理赔审核与定点合作", "interaction_type": "service_flow", ... },
    { "src_label": "TPA 第三方管理公司", "dst_label": "商业保险公司",
      "label": "代办理赔与风控服务", "interaction_type": "contractual", ... }
  ],
  "groups": [
    { "label": "支付链路", "semantic_type": "process",
      "member_labels": ["投保用户","商业保险公司","三甲医院","药房","药企","TPA 第三方管理公司"], ... },
    { "label": "东部沿海试点", "semantic_type": "geographic",
      "member_labels": ["商业保险公司","三甲医院"],
      "description": "上海、江苏、浙江、广东、福建等沿海省市的惠民保/医保差额补充险试点", ... }
  ]
}
```

---

## 4. Frontend

### 4.1 Component Tree

```
PolicyGraphPanel.tsx                            # @bot050/ui top-level export
├── <ApiProvider baseUrl={...} />               # configurable, BOT003 sets http://localhost:8050
├── <PolicyGraphStore>                          # Zustand provider
│   ├── <LeftSidebar />
│   │   ├── <SceneList />                       # scene selector + create
│   │   ├── <ActorCatalog />                    # global entities by actor_type
│   │   └── <DocumentList />
│   ├── <Canvas />                              # React Flow
│   │   ├── <CanvasToolbar />                   # select/drag/+node/+edge/+group/auto-layout/undo
│   │   ├── <ReactFlow>
│   │   │   ├── <CustomNode>                    # per actor_type
│   │   │   ├── <CustomEdge>                    # per interaction_type
│   │   │   ├── <GroupOverlay>                  # custom dashed bbox over member nodes
│   │   │   ├── <Controls /> <MiniMap />        # React Flow built-ins
│   │   └── <SceneGenerator />                  # ✨ LLM scene-init dialog
│   └── <RightSidebar />
│       ├── <SelectionInfo />
│       ├── <PropertyEditor />
│       ├── <NarrativeList />
│       └── <DocumentIngest />                  # upload + trigger-mode picker + progress
```

### 4.2 Custom Nodes (per ActorType)

```ts
const ACTOR_VISUAL = {
  government:    { color: "#a83b9a", shape: "rect",    icon: Building2 },
  payer:         { color: "#a8633b", shape: "rect",    icon: Wallet },
  provider:      { color: "#3ba87a", shape: "rect",    icon: Hospital },
  supplier:      { color: "#a89c3b", shape: "rect",    icon: Factory },
  patient:       { color: "#3b6ea8", shape: "circle",  icon: User },
  intermediary:  { color: "#888888", shape: "hexagon", icon: Network },
  other:         { color: "#666666", shape: "rect",    icon: Box }
};
```

Node renders include a `narrative_count` badge (📝 N) when narratives are attached — researcher can spot focal nodes at a glance.

### 4.3 Custom Edges (per EdgeType)

```ts
const EDGE_VISUAL = {
  money_flow:        { color: "#fac858", strokeDasharray: "0" },
  information_flow:  { color: "#5470c6", strokeDasharray: "0" },
  service_flow:      { color: "#91cc75", strokeDasharray: "0" },
  policy_flow:       { color: "#a83b9a", strokeDasharray: "0" },
  contractual:       { color: "#888888", strokeDasharray: "5,3" },
  other:             { color: "#666666", strokeDasharray: "3,3" },
};
```

Undirected edges omit arrow markers on both ends.

### 4.4 Group Overlay (Dashed Boundaries)

Custom overlay layer (NOT React Flow's `subFlows` — wrong semantics). Computes bounding box from member node positions; updates reactively as nodes move. Overlay is `pointerEvents: none` so it doesn't intercept canvas interactions.

```
semantic_type → strokeDasharray:
  process:       "5,3"     (medium dash)
  institutional: "10,5"    (long dash)
  geographic:    "2,2"     (fine dot-dash)
  informal:      "1,4"     (sparse dots)
```

### 4.5 UX Flows

| ID | Flow | Summary |
|---|---|---|
| **F1** | Manual graph build | new scene → add nodes (+N) → drag edge handles to connect → +group multi-select → autosave |
| **F2** | LLM scene init | empty scene → "✨ Initialize" button → enter description → progress UI → preview modal → d1/d2/d3 → merge |
| **F3** | Document extract | drag/select file → trigger-mode picker → SSE progress (parse → chunks → reduce → align) → preview modal → d1/d2/d3 → merge |
| **F4** | Edit entity/relation | click → right sidebar PropertyEditor → autosave on blur → soft-delete cascades to involving relations |
| **F5** | Browse narratives | select item → NarrativeList shows all narratives for that parent, scene-tagged, expandable; manual narrative add via "+ add narrative" |

### 4.6 State Management (Zustand)

```ts
type PolicyGraphState = {
  scenes: Scene[];
  activeSceneId: string | null;
  entities: Map<string, Entity>;
  relations: Map<string, Relation>;
  groups: Map<string, Group>;
  documents: Document[];
  selection: { type: 'entity'|'relation'|'group'|null; id: string|null };
  ingestionJobs: Map<string, IngestionJob>;

  visibleEntities: () => Entity[];                  // derived: through visibleRelations
  visibleRelations: () => Relation[];               // filtered by activeSceneId
  visibleGroups: () => Group[];

  createEntity, updateEntity, deleteEntity,
  createRelation, updateRelation, deleteRelation,
  createGroup, updateGroup, deleteGroup,
  generateScene, uploadDocument, commitMerge,
  // optimistic updates with rollback on failure
};
```

### 4.7 API Client

`frontend/src/api/client.ts` — fetch wrapper + `EventSource`-based SSE subscription for ingestion job progress. Types are imported from auto-generated `frontend/src/types/api.ts` (sourced from backend OpenAPI).

### 4.8 Keyboard Shortcuts

| Key | Action |
|---|---|
| `N` | Add-node mode |
| `E` | Add-edge mode |
| `G` | Add-group (requires multi-select) |
| `Backspace` / `Delete` | Soft-delete selection |
| `Cmd/Ctrl + Z` / `Cmd/Ctrl + Shift + Z` | Undo / Redo |
| `Cmd/Ctrl + S` | Force flush to backend (autosave already runs) |
| `/` | Focus left sidebar search |
| `F` | Fit view |
| `Esc` | Cancel mode / close modal |

### 4.9 Auto Layout

`dagre` (layered, top-to-bottom — matches policy upstream→downstream semantics). Triggered by toolbar button. Group overlays reposition automatically as nodes move. Future: optional `elkjs` or `d3-force` layouts post-MVP.

### 4.10 Styling Stack (BOT003 Visual Parity)

`@bot050/ui` matches BOT003's existing stack so the embedded panel inherits the host's theme without tweaking:

| Concern | Choice | Rationale |
|---|---|---|
| CSS framework | **Tailwind CSS 4** (same as BOT003) | tokens, dark mode, spacing scale all share with host |
| Component primitives | **shadcn-style** (lucide-react + class-variance-authority + clsx + tailwind-merge) | matches BOT003's `components.json` pattern |
| Color tokens | scoped under `.bot050-root` CSS class | prevents host-app token collisions |
| Build output | ESM + d.ts via `vite build --mode lib` | consumable both as source (npm link) and built artifact |
| Peer deps | `react ^19`, `react-dom ^19` | host (BOT003) supplies React |
| Bundled deps | `reactflow`, `dagre`, `zustand`, `lucide-react`, `class-variance-authority`, `clsx`, `tailwind-merge`, `rapidfuzz` (browser bundle for client-side preview filters) | self-contained; host doesn't need to install them |

Standalone dev mode (`cd frontend && npm run dev`) uses a thin `src/main.tsx` to mount `<PolicyGraphPanel>` for local development at :5174. This entry is excluded from the published package.

---

## 5. API · Test Strategy · Roadmap

### 5.1 REST Endpoints

```
GET    /api/health
GET    /api/config                            # vocabularies + active LLM provider name

# Scenes
GET    /api/scenes                            # with entity/relation counts
POST   /api/scenes
GET    /api/scenes/{id}
PATCH  /api/scenes/{id}
DELETE /api/scenes/{id}
POST   /api/scenes/{id}/generate              # body: {prompt} → IngestionJob
GET    /api/scenes/{id}/export?format=json|svg

# Entities (global)
GET    /api/entities?scene_id=                # scene-filtered visible
POST   /api/entities
POST   /api/entities/batch
GET    /api/entities/{id}                     # includes narrative_count
PATCH  /api/entities/{id}
DELETE /api/entities/{id}                     # cascades soft-delete to relations

# Relations (scene-scoped via scene_ids array)
GET    /api/relations?scene_id=
POST   /api/relations
POST   /api/relations/batch
PATCH  /api/relations/{id}
DELETE /api/relations/{id}

# Groups
GET    /api/groups?scene_id=
POST   /api/groups
PATCH  /api/groups/{id}
DELETE /api/groups/{id}

# Narratives
GET    /api/narratives?parent_type=&parent_id=&scene_id=
POST   /api/narratives
DELETE /api/narratives/{id}

# Documents
GET    /api/documents?scene_id=
POST   /api/documents/upload                  # multipart, returns {document_id}, no extract
DELETE /api/documents/{id}

# Ingestion
POST   /api/scenes/{id}/ingest                # multipart file + form trigger_mode → IngestionJob
GET    /api/ingestion/{job_id}
GET    /api/ingestion/{job_id}/stream         # SSE progress
POST   /api/ingestion/{job_id}/merge          # body: {accepted_indices, edits?}
DELETE /api/ingestion/{job_id}                # cancel

# Actor types (controlled + extensible)
GET    /api/actor-types
POST   /api/actor-types                       # creates "custom:xxx"
DELETE /api/actor-types/{type_key}            # custom only
```

OpenAPI auto-generated at `/openapi.json`; CI feeds it to `openapi-typescript` for frontend type generation.

### 5.2 Error Response Format

```python
class ErrorResponse(BaseModel):
    error_code: str            # e.g., ENTITY_NOT_FOUND, VALIDATION_ERROR, LLM_TIMEOUT, LLM_PROVIDER_DOWN
    message: str
    details: dict = {}
    request_id: str
```

### 5.3 Test Strategy

**Backend (pytest)**:
- `unit/`: alignment algo, relation triple-equality, narrative hashing, chunking, schema validation, vocab seeding
- `integration/`: full GraphService flows on tmp DuckDB, scene isolation, cascade soft-delete
- `llm/`: GLM provider with mocked `httpx`, dual-track switching, retry-on-validation-fail, golden samples
- `llm/golden/`: at least `scene_init_商保支付.json`, `scene_init_集采流程.json`, `doc_extract_访谈A.json`, `alignment_conflict.json`
- `api/`: FastAPI TestClient covering all happy paths + error responses

**Frontend (Vitest + RTL + Playwright)**:
- Component snapshots for 7 actor types + 6 edge types + group semantic variants
- Store tests including optimistic update + rollback
- API contract drift test (regenerate types on every CI, diff fail)
- E2E happy paths for F1, F2, F3 (mocked LLM)

**Live LLM tests** (`@pytest.mark.live_llm`): excluded from CI, manual weekly run, results logged to `tests/backend/llm/cost_tracking.csv`.

**Coverage targets**: services 90% / LLM provider 85% / API 100% happy / frontend components 70% / store 90% / E2E F1+F2+F3.

### 5.4 Phased Delivery

```
═══ MVP (this spec) ═══════════════════════════════════════════════════════════════════
  M0  · Repo scaffold        BOT_MANIFEST + pyproject + frontend pkg + CI
  M1  · Data layer           DuckDB DDL + repos + migrations + actor_type seed
  M2  · Backend service+API  GraphService + REST routes + OpenAPI + error format
  M3  · LLM provider         ABC + GLMProvider + dual-track + golden harness
  M4  · Document ingestors   markdown/docx/pdf_text + OCR/ASR stubs
  M5  · Map-Reduce pipeline  chunking + concurrent extract + reduce-merge + alignment + narrative hash
  M6  · Frontend skeleton    PolicyGraphPanel + Zustand + API client + auto-typed contracts
  M7  · Canvas               React Flow + CustomNode + CustomEdge + GroupOverlay + MiniMap
  M8  · Edit flows           F1 + F4 + F5 (manual edit, property editor, narrative list, undo/redo)
  M9  · LLM flows            F2 + F3 (scene init dialog, doc upload, preview modal, d1/d2/d3 switch)
  M11 · Polish               methodology.md complete, few-shot calibration, e2e suite, demo data set

═══ Deferred to post-MVP ══════════════════════════════════════════════════════════════
  M10 · BOT003 embedding     npm link + import + theme adapt + route mount
                             (intentionally split — polish standalone first)

═══ Phase D (future) ═══════════════════════════════════════════════════════════════════
  · Problem layer: problems table, ProblemExtractionResult schema, badges on entities/relations,
    sidebar problem list (slot already reserved in RightSidebar)
  · Multi-doc dedup: embedding-cosine narrative dedup, bottleneck heatmap aggregation
  · Solution layer: solutions table, generic_links(solution → problem) connections

═══ Phase E (future) ═══════════════════════════════════════════════════════════════════
  · Composite/nested entities & relations via generic_links(link_kind='composite_of')
  · OcrIngestor / AsrIngestor implementations
  · MCP server (thin wrapper over service layer; CC-driven batch operations)
  · Multi-user / authentication
```

---

## 6. Decisions Log

Ten root decisions captured during brainstorming (2026-04-25):

| # | Decision | Choice | Rationale |
|---|---|---|---|
| 1 | MVP scope | C (manual + LLM init + single-doc extract; D/E deferred) | Smallest meaningful slice; D/E need MVP foundation |
| 2 | Embedding mode | Library (npm pkg `@bot050/ui` consumed by BOT003) | UX/state share via React tree; cleanest evolution |
| 3 | Graph library | React Flow v12 | Editor-first; React-component custom nodes; built-in edge handles |
| 4 | LLM | Provider abstraction; GLM-5.1 baseline; Claude/OpenAI stubs; dual-track Tool Use + JSON Schema | Reuse GLM credentials; future-proof for provider swaps |
| 5 | Scene model | Globally shared entities + scene_ids-scoped relations | Avoids cross-scene entity duplication |
| 6 | Data model extensibility | `schema_version` + `attributes`/`extra` JSON + `tags` + `deleted_at` + `generic_links` reservation everywhere | Adding D/E features won't touch core tables |
| 7 | Document scope | All types designed for; MVP impl: md+docx+pdf_text; Map-Reduce; zh+en; d1+d2+d3 selectable | Researcher-driven trigger granularity |
| 8 | Backend stack | FastAPI + DuckDB; local single-user, cloud-ready via env vars | Async LLM ergonomics; DuckDB JSON support |
| 9 | Frontend layout | A: classic three-column (left scenes/catalog, center canvas, right properties+narratives+ingest) | Evolution path to layout C is monotonic |
| 10 | MCP exposure | Deferred to post-MVP; methodology first | Methodology must stabilize before tool surface freezes |

---

## 7. Open Questions / Future Work

- **Problem layer schema (D phase)**: needs its own brainstorming pass — what attributes, severity scale, affinity to nodes vs edges, lifecycle (open/in-progress/resolved)
- **Solution layer schema (D/E phase)**: linking model via `generic_links(link_kind='solves')` is anchored, but solution attributes (proposed-by, status, evidence) need design
- **Embedding model choice for semantic dedup (D phase)**: BGE-M3 (zh-en) vs OpenAI text-embedding-3-small vs domain-finetuned
- **Cost monitoring UI**: aggregate `ingestion_jobs.llm_token_in/out` into a researcher dashboard
- **Export formats beyond JSON/SVG**: GEXF for Gephi import, GraphML, Cytoscape JSON
- **Backup/snapshot strategy**: DuckDB single-file makes manual copy easy, but consider built-in periodic snapshot

---

## 8. Methodology Document Outline (Forward Reference)

`docs/methodology.md` (written in M11) will contain:

1. **Vocabulary specification** — full ActorType / EdgeType / GroupSemanticType definitions with locale notes (TPA-not-PBM rule explicit)
2. **Prompt registry** — every prompt in `prompts.py` reproduced verbatim with rationale
3. **Few-shot library** — at least 5 worked examples (商保支付 simplified, 集采流程 simplified, 慢病管理, full doc extract, cross-chunk merge case)
4. **Calibration log** — date-stamped record of each threshold tuning (S2 fuzzy ratio, S3 LLM confidence, narrative hash normalization rules) with the empirical evidence behind the change
5. **Failure case catalog** — anonymized real outputs that failed, what went wrong, what fix landed
6. **Cost tracking** — token usage per task type, GLM vs (future) Claude comparison

---

*End of spec. Next step: invoke `writing-plans` skill to produce per-milestone implementation plan.*
