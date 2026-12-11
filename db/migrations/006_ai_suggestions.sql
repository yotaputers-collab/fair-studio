-- Migration 006: AI suggestions for the four scenario inputs.
-- One row per factor: the suggested range, its confidence, its sources, the gap and the method.
-- Nothing here is applied by itself: a person accepts or rejects each suggestion.

CREATE TABLE ai_suggestions (
  id bigserial PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  scenario_id uuid NOT NULL REFERENCES scenarios ON DELETE CASCADE,
  version int NOT NULL,
  factor text NOT NULL CHECK (factor IN ('tef', 'vuln', 'primary', 'secondary')),
  min_v numeric NOT NULL,
  likely_v numeric NOT NULL,
  max_v numeric NOT NULL,
  confidence text NOT NULL DEFAULT 'low' CHECK (confidence IN ('high', 'medium', 'low')),
  sources jsonb NOT NULL DEFAULT '[]',            -- list of {source_type, reference, note, url, retrieved_at}
  gap text NOT NULL DEFAULT '',                   -- what data is still missing; empty means none found
  method text NOT NULL DEFAULT '',                -- how the AI reached the range, in plain words
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected', 'superseded')),
  change_id bigint REFERENCES ai_changes ON DELETE SET NULL,  -- the proposal a person decides on, when there is one
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  decided_by uuid REFERENCES users
);

ALTER TABLE ai_suggestions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_suggestions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON ai_suggestions USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

CREATE INDEX ai_suggestions_scenario_idx ON ai_suggestions (scenario_id, created_at DESC);
-- At most one pending suggestion per factor, so the table never shows two competing rows.
CREATE UNIQUE INDEX ai_suggestions_one_pending ON ai_suggestions (scenario_id, factor) WHERE status = 'pending';
