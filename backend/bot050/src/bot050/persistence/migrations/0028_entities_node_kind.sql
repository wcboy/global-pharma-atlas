-- 0028: node_kind on entities (NodeKind refactor — phase P).
--
-- Adds the top-level ontology axis. See `docs/proposals/NODEKIND_REFACTOR.md`.
-- Three values: actor / instrument / platform. Default 'actor' so the
-- common case is a no-op.
--
-- Same DuckDB ALTER+UPDATE split as 0023/0024/0025/0026 — column added
-- without DEFAULT clause to dodge the "non-flat vector" crash on
-- populated tables, then backfilled in a separate statement.

ALTER TABLE entities ADD COLUMN node_kind VARCHAR;
UPDATE entities SET node_kind = 'actor' WHERE node_kind IS NULL;
