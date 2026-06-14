-- 0016: attachments — files uploaded via the chat panel for the agent
-- to read. Distinct from `documents` (which feeds DocumentIngest's
-- extraction pipeline) because the lifecycle is different:
--   - documents: extracted to text once, never read again at runtime
--   - attachments: agent calls `read_attachment` on demand, may parse
--     pdf/docx/audio later via skills
-- On-disk layout: <data_root>/scenes/<scene_id>/attachments/<id><ext>
-- The path is stored relative to data_root so the data dir can move.

CREATE TABLE attachments (
  id              VARCHAR PRIMARY KEY,
  scene_id        VARCHAR NOT NULL REFERENCES scenes(id),
  filename        VARCHAR NOT NULL,
  mime_type       VARCHAR,
  size_bytes      BIGINT NOT NULL,
  sha256          VARCHAR NOT NULL,
  storage_path    VARCHAR NOT NULL,
  uploaded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  deleted_at      TIMESTAMP
);

CREATE INDEX idx_attachments_scene ON attachments(scene_id);
