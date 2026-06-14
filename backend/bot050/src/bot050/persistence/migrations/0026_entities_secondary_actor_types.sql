-- 0026: secondary_actor_types on entities (Slice N).
--
-- Use case: an entity may primarily be one actor kind but also read
-- as another in stakeholder mapping (e.g. 患者组织 = association +
-- patient). The primary classification stays in `actor_type` (drives
-- color, shape, parent/child consistency); `secondary_actor_types`
-- carries additional kinds as supplemental tags.
--
-- Same DuckDB ALTER+UPDATE split as 0023/0024/0025 to dodge the
-- non-flat-vector bug on populated tables: ADD COLUMN without a default
-- (NULL on existing rows), then backfill explicitly to []. Inserts
-- going forward set the column directly via the repo, so the absence
-- of a column-level DEFAULT is fine.

ALTER TABLE entities ADD COLUMN secondary_actor_types VARCHAR[];
UPDATE entities SET secondary_actor_types = [] WHERE secondary_actor_types IS NULL;
