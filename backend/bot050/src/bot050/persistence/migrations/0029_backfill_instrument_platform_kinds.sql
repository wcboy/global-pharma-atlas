-- 0029: backfill node_kind for legacy actor_type='instrument'/'platform'.
--
-- Pre-NodeKind, instruments and platforms lived as actor_type values on
-- the actor axis. After 0028 introduces node_kind, they belong on the
-- kind axis — actor_type for non-actor nodes is set to 'other'
-- (NODEKIND_REFACTOR §9 Q2 decision: keep column NOT NULL, simpler).
--
-- These two UPDATEs are idempotent — re-running them just no-ops
-- because the WHERE clause filters on the legacy actor_type values
-- which no longer exist after the first run.

UPDATE entities
SET node_kind = 'instrument', actor_type = 'other'
WHERE actor_type = 'instrument';

UPDATE entities
SET node_kind = 'platform', actor_type = 'other'
WHERE actor_type = 'platform';
