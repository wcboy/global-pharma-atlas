-- 0024: source_doc_ids on solutions (Agent-1).
--
-- Mirrors issues.source_doc_ids — when the agent proposes a solution
-- after analyzing an attachment, the solution must be anchored back to
-- the document(s) that suggested it. Without this, the literature-driven
-- solutions surface only in chat and never make it onto the canvas.
--
-- Same DuckDB ALTER+UPDATE split as 0023 to dodge the non-flat-vector
-- bug on populated tables: ADD COLUMN without a default (NULL on
-- existing rows), then backfill explicitly.

ALTER TABLE solutions ADD COLUMN source_doc_ids VARCHAR[];
UPDATE solutions SET source_doc_ids = [] WHERE source_doc_ids IS NULL;
