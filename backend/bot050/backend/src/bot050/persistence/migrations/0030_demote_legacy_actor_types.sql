-- 0030: demote legacy `instrument` and `platform` actor_types to non-builtin.
--
-- Per NODEKIND_REFACTOR §9 Q3: keep the rows so user-imported data using
-- the old vocabulary still resolves cleanly, but flip `is_builtin` to
-- FALSE so:
--   1. The frontend type picker can hide them (filter is_builtin)
--   2. The agent / LLM literal types in `tools/write.py` and
--      `llm/schemas.py` no longer expose them as choices
--   3. New entities that need these semantics use NodeKind instead
--
-- The rows themselves stay with their original colors so any legacy
-- entity still rendering with these actor_types keeps its visual
-- identity until manually re-classified.

UPDATE actor_types
SET is_builtin = FALSE
WHERE type_key IN ('instrument', 'platform');
