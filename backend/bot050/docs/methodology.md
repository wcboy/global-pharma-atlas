# BOT050 Methodology

## MVP Scope

BOT050 MVP supports three researcher workflows:

- Manual graph editing: create scenes, add/delete entities and groups, select graph items, edit labels/descriptions, and browse narratives.
- LLM scene initialization: submit a scenario prompt, review the extracted graph preview, then merge it into the active scene.
- Single-document extraction: upload markdown/plain text, docx, or text PDF, review the extraction preview, then merge it into the active scene.

OCR, ASR, semantic embedding deduplication, problem/solution layers, and BOT003 embedding are post-MVP.

## Controlled Vocabularies

Actor types: `government`, `payer`, `provider`, `supplier`, `patient`, `intermediary`, `other`.

Relation types: `money_flow`, `information_flow`, `service_flow`, `policy_flow`, `contractual`, `other`.

Group semantic types: `process`, `institutional`, `geographic`, `informal`.

Locale rule: in Chinese health-policy research, third-party administrators should be represented as `TPA`, not US-specific `PBM`. Prompting and post-processing should preserve that distinction.

## Extraction And Review

LLM outputs are validated against `ExtractionResult`:

- `entities`: candidate graph nodes with labels, actor types, short descriptions, aliases, and alignment hints.
- `relations`: candidate edges with source/destination labels, interaction type, direction, short description, and narrative text.
- `groups`: candidate dashed regions with member labels and semantic type.

The backend aligns extracted entities against existing graph entities by exact label/alias, fuzzy match, and LLM-suggested match. Relation alignment uses `(src_id, dst_id, interaction_type)` triple equality. Conflicts disable auto-accept and should be reviewed before merge.

## Trigger Modes

- `d1`: intended for auto-accept when alignment reports no conflicts.
- `d2`: review-first default for MVP testing.
- `d3`: strict review mode for cautious ingestion.

The MVP UI exposes the mode selector for scene initialization and document extraction. The preview modal shows the aligned summary and merges the current job when the user accepts it.

## MVP Test Sample

Use `data/samples/mvp-commercial-insurance.md` as a small Chinese policy text sample for document extraction. It is intentionally short so local GLM runs are easy to inspect.
