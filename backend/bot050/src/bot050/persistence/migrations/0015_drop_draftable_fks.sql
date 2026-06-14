-- 0015: drop foreign-key constraints that target draftable tables.
--
-- Why: DuckDB 1.5.2 rejects ANY UPDATE on a row that is referenced by a
-- foreign key from another table — even when the UPDATE doesn't touch the
-- FK target column. The agent-draft commit path needs to flip
-- `draft_session_id` from a session id to NULL for pure-add rows; if those
-- rows are also FK-referenced (e.g. a draft entity referenced by a draft
-- relation), the UPDATE fails.
--
-- DuckDB does not support `ALTER TABLE ... DROP CONSTRAINT`, so the only
-- way to remove a FK is to recreate the table. We do that here for the
-- two FKs that point at draftable parents:
--   - relations.src_id  → entities(id)   ❌ drop
--   - relations.dst_id  → entities(id)   ❌ drop
--   - solutions.issue_id → issues(id)    ❌ drop
--
-- We keep every other constraint (PRIMARY KEY, NOT NULL, indexes) and the
-- entity.actor_type FK (its target is the immutable actor_types vocab).
-- Application-layer integrity (alignment, write-tool resolvers, route DTOs)
-- already validates references at write time; the FK was a defense-in-depth
-- safety net whose cost (broken UPDATE semantics) outweighs its benefit
-- under the draft sandbox model.
--
-- Data is preserved in full — copy old → new, drop old, rename new.

CREATE TABLE relations_new (
  id                    VARCHAR PRIMARY KEY,
  src_id                VARCHAR NOT NULL,
  dst_id                VARCHAR NOT NULL,
  scene_ids             VARCHAR[] DEFAULT [],
  label                 VARCHAR NOT NULL,
  interaction_type      VARCHAR NOT NULL,
  direction             VARCHAR NOT NULL DEFAULT 'directed',
  description_short     VARCHAR,
  source_refs           VARCHAR[] DEFAULT [],
  created_via           VARCHAR NOT NULL,
  schema_version        INTEGER DEFAULT 1,
  attributes            JSON DEFAULT '{}',
  tags                  VARCHAR[] DEFAULT [],
  extra                 JSON DEFAULT '{}',
  embedding             BLOB,
  deleted_at            TIMESTAMP,
  created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  draft_session_id      VARCHAR,
  draft_replaces_id     VARCHAR,
  draft_pending_delete  BOOLEAN DEFAULT FALSE
);
INSERT INTO relations_new
SELECT id, src_id, dst_id, scene_ids, label, interaction_type, direction,
       description_short, source_refs, created_via, schema_version,
       attributes, tags, extra, embedding, deleted_at, created_at, updated_at,
       draft_session_id, draft_replaces_id, draft_pending_delete
FROM relations;
DROP TABLE relations;
ALTER TABLE relations_new RENAME TO relations;
CREATE INDEX idx_relations_src   ON relations(src_id);
CREATE INDEX idx_relations_dst   ON relations(dst_id);
CREATE INDEX idx_relations_draft ON relations(draft_session_id);

CREATE TABLE solutions_new (
  id                    VARCHAR PRIMARY KEY,
  issue_id              VARCHAR NOT NULL,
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
INSERT INTO solutions_new
SELECT id, issue_id, label, description, status, source_refs, created_via,
       schema_version, attributes, tags, extra,
       draft_session_id, draft_replaces_id, draft_pending_delete,
       deleted_at, created_at, updated_at
FROM solutions;
DROP TABLE solutions;
ALTER TABLE solutions_new RENAME TO solutions;
CREATE INDEX idx_solutions_issue  ON solutions(issue_id);
CREATE INDEX idx_solutions_status ON solutions(status);
CREATE INDEX idx_solutions_draft  ON solutions(draft_session_id);
