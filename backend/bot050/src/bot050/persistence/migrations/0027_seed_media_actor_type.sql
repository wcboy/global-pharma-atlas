-- 0027: seed `media` actor type (Slice O).
--
-- Added 2026-04-28 after the M.5 audit of 商业保险支付场景2 surfaced
-- 新闻媒体 entities being shoehorned into `intermediary` for lack of a
-- better slot. Media (newspapers, broadcasters, online journalism,
-- 舆论监督) is conceptually distinct from pure-channel intermediaries
-- (TPA / brokers): they shape information flow and public opinion
-- rather than relay transactions.
--
-- Color #dc2626 (red-600) chosen to stand apart from the existing
-- palette and to read as "信息广播 / 公众发声"; the same hex appears in
-- frontend canvas/visuals.ts ACTOR_VISUAL.

INSERT INTO actor_types(type_key, display_name, default_color, default_shape, is_builtin) VALUES
  ('media',        '新闻媒体',      '#dc2626', 'rect',    TRUE);
