-- 0018: agent_sessions cumulative token counters — Phase C Slice 3b.
--
-- The chat panel surfaces a "context usage" indicator so users know
-- when to spawn a fresh session. We store cumulative counts on the
-- session row rather than re-summing per-message every load. Both
-- counters monotonically grow per turn; resets only happen via a new
-- agent_sessions row (the new-session button creates one).
--
-- input_tokens dominates the budget — it's the cumulative prompt size
-- the gateway sees on every turn, including the entire prior history
-- replayed plus tool results. output_tokens we still track for
-- billing/diagnostic reasons. Both come from Anthropic's `usage` block
-- in the message_delta SSE event.

ALTER TABLE agent_sessions
  ADD COLUMN cumulative_input_tokens  INTEGER DEFAULT 0;
ALTER TABLE agent_sessions
  ADD COLUMN cumulative_output_tokens INTEGER DEFAULT 0;
