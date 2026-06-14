-- 0005: relations — scoped by scene_ids so the same edge can appear in
-- multiple scenes without duplication.
-- Refinement vs spec: scene_ids / source_refs are VARCHAR[] for native
-- list_contains; tags is VARCHAR[].

CREATE TABLE relations (
  id                VARCHAR PRIMARY KEY,
  src_id            VARCHAR NOT NULL REFERENCES entities(id),
  dst_id            VARCHAR NOT NULL REFERENCES entities(id),
  scene_ids         VARCHAR[] DEFAULT [],
  label             VARCHAR NOT NULL,
  interaction_type  VARCHAR NOT NULL,
  direction         VARCHAR NOT NULL DEFAULT 'directed',
  description_short VARCHAR,
  source_refs       VARCHAR[] DEFAULT [],
  created_via       VARCHAR NOT NULL,
  schema_version    INTEGER DEFAULT 1,
  attributes        JSON DEFAULT '{}',
  tags              VARCHAR[] DEFAULT [],
  extra             JSON DEFAULT '{}',
  embedding         BLOB,
  deleted_at        TIMESTAMP,
  created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_relations_src ON relations(src_id);
CREATE INDEX idx_relations_dst ON relations(dst_id);
