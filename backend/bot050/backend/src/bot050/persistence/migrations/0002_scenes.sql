-- 0002: scenes — top-level grouping for relations and ingestion contexts.
-- Refinement vs spec: tags is VARCHAR[] (not JSON) so future tag filters can
-- use list_contains directly.

CREATE TABLE scenes (
  id              VARCHAR PRIMARY KEY,
  name            VARCHAR NOT NULL UNIQUE,
  description     VARCHAR,
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  tags            VARCHAR[] DEFAULT [],
  extra           JSON DEFAULT '{}',
  deleted_at      TIMESTAMP,
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
