-- 0004: entities — globally shared across scenes (scene visibility comes
-- from the relations they participate in).
-- Refinement vs spec: aliases / source_refs are VARCHAR[] for indexed
-- list_contains lookups; tags also VARCHAR[].

CREATE TABLE entities (
  id                VARCHAR PRIMARY KEY,
  label             VARCHAR NOT NULL,
  actor_type        VARCHAR NOT NULL REFERENCES actor_types(type_key),
  description_short VARCHAR,
  aliases           VARCHAR[] DEFAULT [],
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
CREATE INDEX idx_entities_actor_type ON entities(actor_type);
CREATE INDEX idx_entities_label ON entities(label);
