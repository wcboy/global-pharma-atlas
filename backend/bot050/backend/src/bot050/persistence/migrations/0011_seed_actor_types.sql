-- 0011: seed 7 built-in actor types.
-- Colors mirror the frontend tokens in tailwind.config.ts so a no-frontend
-- backend request still has color metadata for SVG export and dashboards.
-- Display names are Chinese because the primary research locale is China.

INSERT INTO actor_types(type_key, display_name, default_color, default_shape, is_builtin) VALUES
  ('government',   '政府/监管',     '#a83b9a', 'rect',    TRUE),
  ('payer',        '支付方',        '#a8633b', 'rect',    TRUE),
  ('provider',     '服务提供方',    '#3ba87a', 'rect',    TRUE),
  ('supplier',     '供应方',        '#a89c3b', 'rect',    TRUE),
  ('patient',      '患者/用户',     '#3b6ea8', 'circle',  TRUE),
  ('intermediary', '中介/TPA/协会', '#888888', 'hexagon', TRUE),
  ('other',        '其他',          '#666666', 'rect',    TRUE);
