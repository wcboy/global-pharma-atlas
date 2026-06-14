-- 0025: citations on entities/relations/issues/solutions (Cite-1).
--
-- Each row carries a JSON list of {doc_id, snippet, offset_start?,
-- offset_end?, note?} so the agent can anchor an extracted assertion
-- back to the source attachment text. Powers the future
-- "📑 引用原文" UI button (Cite-2).
--
-- JSON column (not STRUCT[]) mirrors how `attributes` / `extra` are
-- stored — repos hand-encode via `encode_json` and decode through
-- `row_to_dict`'s `json_fields` mechanism, so adding a column without
-- DDL-level structure is the cheapest path.
--
-- Same DuckDB ALTER+UPDATE split as 0023/0024 to dodge the non-flat-
-- vector bug on populated tables: ADD COLUMN without a default (NULL
-- on existing rows), then backfill explicitly to '[]'. Inserts going
-- forward set the column directly via the repo so the absence of a
-- column-level DEFAULT is fine.

ALTER TABLE entities ADD COLUMN citations JSON;
ALTER TABLE relations ADD COLUMN citations JSON;
ALTER TABLE issues ADD COLUMN citations JSON;
ALTER TABLE solutions ADD COLUMN citations JSON;

UPDATE entities SET citations = '[]' WHERE citations IS NULL;
UPDATE relations SET citations = '[]' WHERE citations IS NULL;
UPDATE issues SET citations = '[]' WHERE citations IS NULL;
UPDATE solutions SET citations = '[]' WHERE citations IS NULL;
