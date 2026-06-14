-- 0021: agent_messages.superseded_at — auto-compact support (Slice G.2).
--
-- When a session's input_tokens crosses agent_compact_threshold_tokens,
-- the runner summarizes everything except the most recent N messages,
-- inserts a synthetic assistant message containing the summary, and
-- marks the older messages as superseded.
--
-- Both the runner's prompt-builder and the /sessions/{id} API filter
-- superseded rows out, so the next turn fits comfortably under the
-- threshold and the UI shows the compact marker in place of the
-- collapsed history.
--
-- A NULL `superseded_at` means the message is still live. NOT NULL
-- means it was rolled into a summary at that timestamp; we keep the
-- row for audit / debug — the user can still inspect old turns by
-- toggling a "show full history" affordance later (out of scope here).

-- Existing idx_agent_messages_session(session_id, ts) covers the alive
-- filter (the WHERE clause adds `superseded_at IS NULL`). DuckDB
-- doesn't support partial indexes (0016) so we don't create a new one.

ALTER TABLE agent_messages ADD COLUMN superseded_at TIMESTAMP;
