-- 0001: schema_versions — bootstrap audit table for the migration runner.
-- This file is special: it both creates the table and records its own version,
-- because no other table exists yet that the runner could write to.

CREATE TABLE schema_versions (
  version     INTEGER PRIMARY KEY,
  applied_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  description VARCHAR
);

INSERT INTO schema_versions(version, description) VALUES (1, '0001_schema_versions');
