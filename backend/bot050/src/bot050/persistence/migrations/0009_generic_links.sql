-- 0009: generic_links — reserved for D/E phase (problem layer, solution
-- linking, composite-of). Built but unused in MVP. The polymorphic
-- (src_type, src_id) pair lets it bridge any two domain rows.

CREATE TABLE generic_links (
  id          VARCHAR PRIMARY KEY,
  src_type    VARCHAR NOT NULL,
  src_id      VARCHAR NOT NULL,
  dst_type    VARCHAR NOT NULL,
  dst_id      VARCHAR NOT NULL,
  link_kind   VARCHAR NOT NULL,
  scene_id    VARCHAR REFERENCES scenes(id),
  attributes  JSON DEFAULT '{}',
  extra       JSON DEFAULT '{}',
  created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at  TIMESTAMP
);
CREATE INDEX idx_glinks_src  ON generic_links(src_type, src_id);
CREATE INDEX idx_glinks_dst  ON generic_links(dst_type, dst_id);
CREATE INDEX idx_glinks_kind ON generic_links(link_kind);
