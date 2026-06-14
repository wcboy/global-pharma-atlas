-- 0022: seed 4 additional built-in actor types (Slice J).
--
-- Added 2026-04-28 after analysing 商业保险支付场景2: 31% of entities had
-- fallen into `other` because the original 7-type vocab couldn't express
-- digital platforms, industry associations, charity orgs, or policy
-- instruments / insurance products. Existing rows on `other` are NOT
-- back-fixed here — that's an explicit user decision (data migration
-- requires per-row judgement).
--
-- Colors mirror frontend tokens (canvas/visuals.ts) so the SVG export
-- and any no-frontend dashboard agree with what the user sees.

INSERT INTO actor_types(type_key, display_name, default_color, default_shape, is_builtin) VALUES
  ('platform',    '数字平台',    '#06b6d4', 'rect',    TRUE),
  ('association', '行业协会',    '#b45309', 'hexagon', TRUE),
  ('charity',     '慈善公益',    '#ec4899', 'circle',  TRUE),
  ('instrument',  '政策工具',    '#0d9488', 'rect',    TRUE);
