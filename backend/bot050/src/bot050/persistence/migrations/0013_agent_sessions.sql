-- 0013: agent_sessions + agent_messages — chat-with-graph state.
--
-- One agent_session per chat conversation, scoped to exactly one scene.
-- Each turn produces 1+ agent_messages (the assistant may emit multiple
-- assistant/tool_result message rows per user prompt as the model→tool
-- loop iterates).
--
-- `content` is the Anthropic Messages API content-block array verbatim:
--   [{type: "text", text: "..."}]
--   [{type: "tool_use", id: "tu_x", name: "find_entities", input: {...}}]
--   [{type: "tool_result", tool_use_id: "tu_x", content: "..."}]
-- Stored as JSON so we can replay any provider's wire format on reload
-- without re-parsing.
--
-- `settings` carries per-session knobs: chosen provider/model, global-
-- memory toggle, temperature. JSON so we can grow it without migrations.

CREATE TABLE agent_sessions (
  id              VARCHAR PRIMARY KEY,
  scene_id        VARCHAR NOT NULL REFERENCES scenes(id),
  title           VARCHAR,
  settings        JSON DEFAULT '{}',
  schema_version  INTEGER DEFAULT 1,
  attributes      JSON DEFAULT '{}',
  extra           JSON DEFAULT '{}',
  deleted_at      TIMESTAMP,
  created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_agent_sessions_scene ON agent_sessions(scene_id);

CREATE TABLE agent_messages (
  id              VARCHAR PRIMARY KEY,
  session_id      VARCHAR NOT NULL REFERENCES agent_sessions(id),
  role            VARCHAR NOT NULL,
  content         JSON NOT NULL,
  ts              TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_agent_messages_session ON agent_messages(session_id, ts);
