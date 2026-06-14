-- 0017: scene_memory — agent's per-scene rules / glossary / facts.
-- Phase C Slice C.5 (memory MVP).
--
-- Goal: give the agent a per-scene context layer so it stops drifting
-- away from the user's preferred entity granularity (e.g. role-level
-- vs company-level) across sessions. The system prompt builder reads
-- scope='scene' rows for the active scene_id and injects them after
-- the base identity prompt.
--
-- Scopes:
--   'global' — template rules that get FORKED into every NEW scene at
--              scene-creation time. Existing scenes are NOT updated
--              when a global rule changes (snapshot-fork semantics).
--   'scene'  — live rules for one scene, scene_id required.
--
-- Kinds:
--   'rule'     — behavioural directive ("具体公司归到大颗粒度角色")
--   'glossary' — domain term ("TPA = 第三方管理服务,中国语境下不要用 PBM")
--   'fact'     — sticky fact learned mid-conversation
--
-- We don't FK scene_id with ON DELETE CASCADE because scenes are
-- soft-deleted; the row just becomes orphaned and stops being
-- injected (the lookup is filtered by scene_id + deleted_at IS NULL).

CREATE TABLE scene_memory (
  id              VARCHAR PRIMARY KEY,
  scope           VARCHAR NOT NULL,
  scene_id        VARCHAR REFERENCES scenes(id),
  kind            VARCHAR NOT NULL,
  text            VARCHAR NOT NULL,
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at      TIMESTAMP
);

CREATE INDEX idx_scene_memory_scope_scene ON scene_memory(scope, scene_id);
