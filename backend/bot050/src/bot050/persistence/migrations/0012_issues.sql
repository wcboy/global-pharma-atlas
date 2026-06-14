-- 0012: issues — scene-scoped problems extracted from interview corpora.
-- Each issue is anchored to zero or more entities/relations and source
-- documents, and tracks severity (critical/high/medium/low) plus a
-- coarse resolution lifecycle (open/in_progress/resolved). Soft-delete
-- and the standard extensibility hooks mirror the other domain tables.

CREATE TABLE issues (
  id                      VARCHAR PRIMARY KEY,
  scene_id                VARCHAR NOT NULL REFERENCES scenes(id),
  label                   VARCHAR NOT NULL,
  severity                VARCHAR NOT NULL,
  status                  VARCHAR NOT NULL DEFAULT 'open',
  description             VARCHAR,
  anchored_entity_ids     VARCHAR[] DEFAULT [],
  anchored_relation_ids   VARCHAR[] DEFAULT [],
  source_doc_ids          VARCHAR[] DEFAULT [],
  resolution_notes        VARCHAR,
  source_refs             VARCHAR[] DEFAULT [],
  created_via             VARCHAR NOT NULL,
  schema_version          INTEGER DEFAULT 1,
  attributes              JSON DEFAULT '{}',
  tags                    VARCHAR[] DEFAULT [],
  extra                   JSON DEFAULT '{}',
  deleted_at              TIMESTAMP,
  created_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_issues_scene    ON issues(scene_id);
CREATE INDEX idx_issues_severity ON issues(severity);
CREATE INDEX idx_issues_status   ON issues(status);
