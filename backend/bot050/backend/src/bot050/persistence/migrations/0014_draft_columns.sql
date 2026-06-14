-- 0014: agent draft sandbox.
--
-- Adds copy-on-write draft semantics to entities/relations/groups/issues
-- and introduces the first-class `solutions` table.
--
-- Three new columns per draftable table:
--   draft_session_id      — NULL = committed/live row; NOT NULL = owned by
--                           that agent_session and invisible to the public
--                           graph until commit.
--   draft_replaces_id     — NULL = pure addition (commit just clears
--                           draft_session_id). NOT NULL = at commit, the
--                           draft's fields are copied onto the row with this
--                           id (copy-on-write update) and the draft row is
--                           deleted; preserves IDs for downstream references.
--   draft_pending_delete  — TRUE marks a tombstone draft. At commit the row
--                           pointed to by draft_replaces_id is soft-deleted
--                           and the tombstone draft itself is deleted.
--
-- Discard is symmetric and trivial: DELETE FROM <table> WHERE
-- draft_session_id = ? — the original committed rows are untouched because
-- the copy-on-write design never mutates them in place.
--
-- Solutions table follows the same draft model so the agent can propose
-- (and the user can review) issue resolutions before they land.

ALTER TABLE entities ADD COLUMN draft_session_id     VARCHAR;
ALTER TABLE entities ADD COLUMN draft_replaces_id    VARCHAR;
ALTER TABLE entities ADD COLUMN draft_pending_delete BOOLEAN DEFAULT FALSE;

ALTER TABLE relations ADD COLUMN draft_session_id     VARCHAR;
ALTER TABLE relations ADD COLUMN draft_replaces_id    VARCHAR;
ALTER TABLE relations ADD COLUMN draft_pending_delete BOOLEAN DEFAULT FALSE;

ALTER TABLE groups ADD COLUMN draft_session_id     VARCHAR;
ALTER TABLE groups ADD COLUMN draft_replaces_id    VARCHAR;
ALTER TABLE groups ADD COLUMN draft_pending_delete BOOLEAN DEFAULT FALSE;

ALTER TABLE issues ADD COLUMN draft_session_id     VARCHAR;
ALTER TABLE issues ADD COLUMN draft_replaces_id    VARCHAR;
ALTER TABLE issues ADD COLUMN draft_pending_delete BOOLEAN DEFAULT FALSE;

CREATE INDEX idx_entities_draft  ON entities(draft_session_id);
CREATE INDEX idx_relations_draft ON relations(draft_session_id);
CREATE INDEX idx_groups_draft    ON groups(draft_session_id);
CREATE INDEX idx_issues_draft    ON issues(draft_session_id);

-- solutions: first-class proposals/notes resolving an issue. One issue can
-- accumulate many solutions over its lifetime; status tracks adoption.
CREATE TABLE solutions (
  id                    VARCHAR PRIMARY KEY,
  issue_id              VARCHAR NOT NULL REFERENCES issues(id),
  label                 VARCHAR NOT NULL,
  description           VARCHAR,
  status                VARCHAR NOT NULL DEFAULT 'proposed',
  source_refs           VARCHAR[] DEFAULT [],
  created_via           VARCHAR NOT NULL,
  schema_version        INTEGER DEFAULT 1,
  attributes            JSON DEFAULT '{}',
  tags                  VARCHAR[] DEFAULT [],
  extra                 JSON DEFAULT '{}',
  draft_session_id      VARCHAR,
  draft_replaces_id     VARCHAR,
  draft_pending_delete  BOOLEAN DEFAULT FALSE,
  deleted_at            TIMESTAMP,
  created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_solutions_issue  ON solutions(issue_id);
CREATE INDEX idx_solutions_status ON solutions(status);
CREATE INDEX idx_solutions_draft  ON solutions(draft_session_id);
