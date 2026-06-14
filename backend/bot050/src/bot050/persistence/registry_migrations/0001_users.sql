-- Registry database (separate from per-user graph DuckDB files).
-- Holds accounts and optional per-user LLM API credentials.

CREATE TABLE IF NOT EXISTS schema_versions (
  version     INTEGER PRIMARY KEY,
  description VARCHAR NOT NULL,
  applied_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
  id              VARCHAR PRIMARY KEY,
  username        VARCHAR NOT NULL UNIQUE,
  password_hash   VARCHAR NOT NULL,
  llm_provider    VARCHAR DEFAULT 'glm',
  glm_base_url    VARCHAR,
  glm_api_key     VARCHAR,
  mimo_base_url   VARCHAR,
  mimo_api_key    VARCHAR,
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO schema_versions(version, description)
SELECT 1, '0001_users'
WHERE NOT EXISTS (SELECT 1 FROM schema_versions WHERE version = 1);
