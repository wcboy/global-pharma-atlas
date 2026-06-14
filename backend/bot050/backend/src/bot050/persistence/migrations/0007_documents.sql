-- 0007: documents — uploaded source files. Created before narratives
-- because narratives.source_ref references documents(id).

CREATE TABLE documents (
  id              VARCHAR PRIMARY KEY,
  filename        VARCHAR NOT NULL,
  mime_type       VARCHAR,
  ingestor_used   VARCHAR,
  file_path       VARCHAR,
  text_extracted  VARCHAR,
  language        VARCHAR,
  scene_id        VARCHAR REFERENCES scenes(id),
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  uploaded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at      TIMESTAMP
);
