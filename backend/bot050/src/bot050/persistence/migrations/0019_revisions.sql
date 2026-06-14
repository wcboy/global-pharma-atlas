-- 0019: revisions — node/relation/group history audit log (Phase C Slice F).
--
-- Every meaningful write to entities/relations/groups produces a revision
-- row so the UI can render a 'History' timeline per item AND a per-scene
-- recent-changes feed.
--
-- Design choices:
--   * `op` is a free-form VARCHAR rather than an enum so the same table
--     can host future row types (issues, solutions, scene_memory) without
--     a migration. Tests pin the canonical set: 'insert' | 'update' |
--     'soft_delete' | 'restore' | 'commit_replace'.
--   * `before_json` is null on insert; `after_json` is null on
--     soft_delete. UPDATE captures both so the UI can diff.
--   * `actor` is a free-form string. Conventions:
--       'user'                      — manual edit via PropertyEditor / API
--       'agent:<session_id>'        — chat-driven edit (committed draft)
--       'system'                    — server-side cleanup (e.g. cascade)
--     We DON'T enforce this at the schema layer — leaving it free-form
--     means future actor categories (e.g. import jobs) don't migrate.
--   * `scene_id` is denormalised onto the revision so we can index per-
--     scene recent feed without joining back to the original table.
--     For tables that aren't scene-scoped (entities are global), the
--     producer fills this from the row's natural scene context (e.g.
--     the active scene at edit time). NULL is allowed for entity
--     edits where no scene context exists.
--
-- DuckDB partial indexes are unsupported (we hit this in 0016); the
-- (table_name, row_id, at) index serves both the per-row history view
-- and the per-table recent-feed query.

CREATE TABLE revisions (
  id              VARCHAR PRIMARY KEY,
  table_name      VARCHAR NOT NULL,
  row_id          VARCHAR NOT NULL,
  op              VARCHAR NOT NULL,
  before_json     JSON,
  after_json      JSON,
  actor           VARCHAR NOT NULL,
  scene_id        VARCHAR,
  recorded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_revisions_row   ON revisions(table_name, row_id, recorded_at);
CREATE INDEX idx_revisions_scene ON revisions(scene_id, recorded_at);
