-- 0008: narratives — sole truth source for long-form descriptions of an
-- entity or relation. content_hash is SHA256 over normalized text and is
-- the dedup key for the same source's exact-content re-extraction.

CREATE TABLE narratives (
  id              VARCHAR PRIMARY KEY,
  parent_type     VARCHAR NOT NULL,
  parent_id       VARCHAR NOT NULL,
  scene_id        VARCHAR REFERENCES scenes(id),
  text            VARCHAR NOT NULL,
  source_ref      VARCHAR REFERENCES documents(id),
  content_hash    VARCHAR,
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  embedding       BLOB,
  extracted_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at      TIMESTAMP
);
CREATE INDEX idx_narratives_parent ON narratives(parent_type, parent_id);
CREATE INDEX idx_narratives_hash ON narratives(content_hash);
