-- 0010: ingestion_jobs — async extraction state machine. Holds the
-- ExtractionResult preview JSON until the user accepts/rejects.

CREATE TABLE ingestion_jobs (
  id              VARCHAR PRIMARY KEY,
  document_id     VARCHAR REFERENCES documents(id),
  scene_id        VARCHAR REFERENCES scenes(id),
  trigger_mode    VARCHAR NOT NULL,
  status          VARCHAR NOT NULL,
  result          JSON,
  error           VARCHAR,
  llm_provider    VARCHAR,
  llm_token_in    INTEGER,
  llm_token_out   INTEGER,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  completed_at    TIMESTAMP
);
