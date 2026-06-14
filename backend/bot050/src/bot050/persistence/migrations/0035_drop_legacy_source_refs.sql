-- 0035: repair live databases that recorded an older version-32 migration.
--
-- Some long-lived local databases already have schema_versions.version = 32
-- from an earlier 0032_issues_solutions_dedup migration. Current codebase
-- version 0032 derives source_refs from citations and drops persisted
-- source_refs columns, but those older databases skip it because version 32
-- is already marked applied.
--
-- DuckDB cannot reliably DROP COLUMN on indexed tables ("an index depends on
-- a column after it"), so mirror current 0032 and rebuild the affected tables.
-- This runs after 0034, so entities keeps the verified tri-tuple.

CREATE TABLE entities_new (
  id                     VARCHAR PRIMARY KEY,
  label                  VARCHAR NOT NULL,
  node_kind              VARCHAR,
  actor_type             VARCHAR NOT NULL,
  description_short      VARCHAR,
  aliases                VARCHAR[] DEFAULT [],
  created_via            VARCHAR NOT NULL,
  schema_version         INTEGER DEFAULT 1,
  attributes             JSON DEFAULT '{}',
  tags                   VARCHAR[] DEFAULT [],
  extra                  JSON DEFAULT '{}',
  embedding              BLOB,
  deleted_at             TIMESTAMP,
  created_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  draft_session_id       VARCHAR,
  draft_replaces_id      VARCHAR,
  draft_pending_delete   BOOLEAN DEFAULT FALSE,
  sub_entity_ids         VARCHAR[] DEFAULT [],
  secondary_actor_types  VARCHAR[] DEFAULT [],
  citations              JSON,
  verified               BOOLEAN DEFAULT FALSE,
  verified_by            VARCHAR,
  verified_at            TIMESTAMP
);

INSERT INTO entities_new
SELECT id, label, node_kind, actor_type, description_short,
       aliases, created_via, schema_version, attributes, tags, extra,
       embedding, deleted_at, created_at, updated_at,
       draft_session_id, draft_replaces_id, draft_pending_delete,
       sub_entity_ids, secondary_actor_types, citations,
       verified, verified_by, verified_at
FROM entities;

DROP TABLE entities;
ALTER TABLE entities_new RENAME TO entities;
CREATE INDEX idx_entities_actor_type ON entities(actor_type);
CREATE INDEX idx_entities_label      ON entities(label);
CREATE INDEX idx_entities_draft      ON entities(draft_session_id);

CREATE TABLE relations_new (
  id                    VARCHAR PRIMARY KEY,
  src_id                VARCHAR NOT NULL,
  dst_id                VARCHAR NOT NULL,
  scene_ids             VARCHAR[] DEFAULT [],
  label                 VARCHAR NOT NULL,
  interaction_type      VARCHAR NOT NULL,
  direction             VARCHAR NOT NULL DEFAULT 'directed',
  description_short     VARCHAR,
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
  draft_pending_delete  BOOLEAN DEFAULT FALSE,
  citations             JSON
);

INSERT INTO relations_new
SELECT id, src_id, dst_id, scene_ids, label, interaction_type, direction,
       description_short, created_via, schema_version,
       attributes, tags, extra, embedding, deleted_at, created_at, updated_at,
       draft_session_id, draft_replaces_id, draft_pending_delete, citations
FROM relations;

DROP TABLE relations;
ALTER TABLE relations_new RENAME TO relations;
CREATE INDEX idx_relations_src   ON relations(src_id);
CREATE INDEX idx_relations_dst   ON relations(dst_id);
CREATE INDEX idx_relations_draft ON relations(draft_session_id);

CREATE TABLE issues_new (
  id                    VARCHAR PRIMARY KEY,
  scene_id              VARCHAR NOT NULL,
  label                 VARCHAR NOT NULL,
  severity              VARCHAR NOT NULL,
  status                VARCHAR NOT NULL DEFAULT 'open',
  description           VARCHAR,
  anchored_entity_ids   VARCHAR[] DEFAULT [],
  anchored_relation_ids VARCHAR[] DEFAULT [],
  source_doc_ids        VARCHAR[] DEFAULT [],
  resolution_notes      VARCHAR,
  created_via           VARCHAR NOT NULL,
  schema_version        INTEGER DEFAULT 1,
  attributes            JSON DEFAULT '{}',
  tags                  VARCHAR[] DEFAULT [],
  extra                 JSON DEFAULT '{}',
  deleted_at            TIMESTAMP,
  created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  draft_session_id      VARCHAR,
  draft_replaces_id     VARCHAR,
  draft_pending_delete  BOOLEAN DEFAULT FALSE,
  citations             JSON
);

INSERT INTO issues_new
SELECT id, scene_id, label, severity, status, description,
       anchored_entity_ids, anchored_relation_ids, source_doc_ids,
       resolution_notes, created_via, schema_version, attributes, tags,
       extra, deleted_at, created_at, updated_at,
       draft_session_id, draft_replaces_id, draft_pending_delete, citations
FROM issues;

DROP TABLE issues;
ALTER TABLE issues_new RENAME TO issues;
CREATE INDEX idx_issues_scene    ON issues(scene_id);
CREATE INDEX idx_issues_severity ON issues(severity);
CREATE INDEX idx_issues_status   ON issues(status);
CREATE INDEX idx_issues_draft    ON issues(draft_session_id);

CREATE TABLE solutions_new (
  id                    VARCHAR PRIMARY KEY,
  issue_id              VARCHAR NOT NULL,
  label                 VARCHAR NOT NULL,
  description           VARCHAR,
  status                VARCHAR NOT NULL DEFAULT 'proposed',
  source_doc_ids        VARCHAR[] DEFAULT [],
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
  updated_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  citations             JSON
);

INSERT INTO solutions_new
SELECT id, issue_id, label, description, status, source_doc_ids,
       created_via, schema_version, attributes, tags, extra,
       draft_session_id, draft_replaces_id, draft_pending_delete,
       deleted_at, created_at, updated_at, citations
FROM solutions;

DROP TABLE solutions;
ALTER TABLE solutions_new RENAME TO solutions;
CREATE INDEX idx_solutions_issue  ON solutions(issue_id);
CREATE INDEX idx_solutions_status ON solutions(status);
CREATE INDEX idx_solutions_draft  ON solutions(draft_session_id);
