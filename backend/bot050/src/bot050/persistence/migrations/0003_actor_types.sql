-- 0003: actor_types — controlled + extensible vocabulary.
-- Built-ins seeded in migration 0011; user-defined types use the
-- "custom:xxx" prefix and is_builtin = FALSE.

CREATE TABLE actor_types (
  type_key       VARCHAR PRIMARY KEY,
  display_name   VARCHAR NOT NULL,
  default_color  VARCHAR,
  default_shape  VARCHAR DEFAULT 'rect',
  is_builtin     BOOLEAN DEFAULT TRUE,
  attributes     JSON DEFAULT '{}',
  extra          JSON DEFAULT '{}',
  created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
