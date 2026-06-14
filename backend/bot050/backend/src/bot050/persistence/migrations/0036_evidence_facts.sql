-- 0036: Evidence / Fact layer.
--
-- Relation extraction owns graph topology. Evidence facts are scene-scoped
-- trace cards for metrics, mechanisms, and cases that should remain
-- queryable without inflating the entity/relation graph.

CREATE TABLE evidence_facts (
  id                     VARCHAR PRIMARY KEY,
  scene_id               VARCHAR NOT NULL REFERENCES scenes(id),
  fact_type              VARCHAR NOT NULL,
  subject_label          VARCHAR NOT NULL,
  predicate              VARCHAR,
  object_text            VARCHAR NOT NULL,
  metric_key             VARCHAR,
  value                  DOUBLE,
  value_text             VARCHAR,
  unit                   VARCHAR,
  time_period            VARCHAR,
  geography              VARCHAR,
  material_type          VARCHAR,
  confidence             VARCHAR NOT NULL DEFAULT 'direct',
  description            VARCHAR,
  source_doc_ids         VARCHAR[] DEFAULT [],
  linked_entity_ids      VARCHAR[] DEFAULT [],
  linked_relation_ids    VARCHAR[] DEFAULT [],
  linked_issue_ids       VARCHAR[] DEFAULT [],
  linked_solution_ids    VARCHAR[] DEFAULT [],
  created_via            VARCHAR NOT NULL,
  schema_version         INTEGER DEFAULT 1,
  attributes             JSON DEFAULT '{}',
  tags                   VARCHAR[] DEFAULT [],
  extra                  JSON DEFAULT '{}',
  draft_session_id       VARCHAR,
  draft_replaces_id      VARCHAR,
  draft_pending_delete   BOOLEAN DEFAULT FALSE,
  deleted_at             TIMESTAMP,
  created_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  citations              JSON DEFAULT '[]'
);

CREATE INDEX idx_evidence_facts_scene      ON evidence_facts(scene_id);
CREATE INDEX idx_evidence_facts_draft      ON evidence_facts(draft_session_id);
CREATE INDEX idx_evidence_facts_fact_type  ON evidence_facts(fact_type);
CREATE INDEX idx_evidence_facts_metric_key ON evidence_facts(metric_key);
