-- 0031: commits — group atomic revision batches into a single audit
-- entry, like a git commit. One commits row per agent commit_drafts
-- batch (multi-row); single manual edits still write to revisions
-- without a commit_id and surface as standalone entries in the unified
-- timeline.
--
-- A "commit" here is descriptive metadata around a set of revisions
-- that share a transaction. The revisions table now carries a nullable
-- commit_id back-reference so the read endpoint can group them.
--
-- We deliberately do NOT add a foreign-key constraint between
-- revisions.commit_id and commits.id. DuckDB FK enforcement on
-- existing tables is fragile, and rebuilding revisions for an FK we
-- do not need (the read path joins LEFT and tolerates orphans)
-- adds risk for a Phase-1 view-only feature.

CREATE TABLE commits (
  id              VARCHAR PRIMARY KEY,
  scene_id        VARCHAR,                       -- NULL for project-wide ops
  actor           VARCHAR NOT NULL,              -- 'user' | 'agent:<session_id>' | 'system'
  message         VARCHAR,                       -- optional user-supplied note
  source          VARCHAR NOT NULL,              -- 'agent_commit' | 'manual_edit' | future
  recorded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_commits_scene ON commits(scene_id, recorded_at);

ALTER TABLE revisions ADD COLUMN commit_id VARCHAR;
CREATE INDEX idx_revisions_commit ON revisions(commit_id);
