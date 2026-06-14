-- 0023: sub_entity_ids on entities (Slice H.2).
--
-- Use case: scenes start with abstract actor entities (e.g. "大型跨国
-- 药企"); later, document extraction or user input identifies specific
-- companies within that abstract entity (辉瑞, 默沙东). Instead of
-- creating sibling entities or hand-rolling parent/child via attributes,
-- the parent gets a first-class `sub_entity_ids: VARCHAR[]` pointing
-- at the children. Children remain independent Entity rows so they
-- can carry their own aliases/source_refs/relations.
--
-- Implementation note: ADD COLUMN ... VARCHAR[] DEFAULT [] crashes
-- DuckDB on a populated table ("Operation requires a flat vector but a
-- non-flat vector was encountered" — reproduced on production with 75
-- entity rows; passes on empty test DBs). Workaround: add the column
-- without a default (NULL on existing rows), then backfill explicitly.
-- Inserts going forward set the column directly via the repo, so the
-- absence of a column-level DEFAULT is fine.

ALTER TABLE entities ADD COLUMN sub_entity_ids VARCHAR[];
UPDATE entities SET sub_entity_ids = [] WHERE sub_entity_ids IS NULL;
