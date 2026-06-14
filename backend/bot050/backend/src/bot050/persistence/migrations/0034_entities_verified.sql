-- 0034: A3b entity verification provenance.
--
-- Tri-tuple (verified, verified_by, verified_at) records human ground-truth
-- approval — distinct from `created_via` (which is "who/what *created* this
-- row", typically the agent or an import) and from `deleted_at` (tombstone).
-- A verified=TRUE row means a human reviewer (verified_by) signed off on it
-- at verified_at; un-verifying resets all three back to (FALSE, NULL, NULL)
-- so we never carry stale "approved by Alice in March" alongside
-- verified=FALSE.
--
-- DuckDB note: adding `verified BOOLEAN DEFAULT FALSE` directly can fail to
-- commit on populated tables. Add it nullable first, backfill existing rows,
-- then set the default for rows created after the migration. IF NOT EXISTS
-- lets a retry finish cleanly if a previous attempt added any column before
-- failing to record schema version 34.

ALTER TABLE entities ADD COLUMN IF NOT EXISTS verified     BOOLEAN;
ALTER TABLE entities ADD COLUMN IF NOT EXISTS verified_by  VARCHAR;
ALTER TABLE entities ADD COLUMN IF NOT EXISTS verified_at  TIMESTAMP;

UPDATE entities SET verified = FALSE WHERE verified IS NULL;

ALTER TABLE entities ALTER COLUMN verified SET DEFAULT FALSE;
