-- 0006: groups — dashed-boundary regions over multiple entities, scene-scoped.

CREATE TABLE groups (
  id                VARCHAR PRIMARY KEY,
  label             VARCHAR NOT NULL,
  member_node_ids   VARCHAR[] DEFAULT [],
  scene_ids         VARCHAR[] DEFAULT [],
  description       VARCHAR,
  semantic_type     VARCHAR NOT NULL,
  source_refs       VARCHAR[] DEFAULT [],
  created_via       VARCHAR NOT NULL,
  schema_version    INTEGER DEFAULT 1,
  attributes        JSON DEFAULT '{}',
  tags              VARCHAR[] DEFAULT [],
  extra             JSON DEFAULT '{}',
  deleted_at        TIMESTAMP,
  created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
