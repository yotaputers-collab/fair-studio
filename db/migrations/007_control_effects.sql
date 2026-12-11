-- Migration 007: AI suggestions for the effect of one linked control, and the sources attached to that link.
-- Nothing here is applied by itself: a person accepts or rejects each effect.
-- An accepted effect changes the scenario link only, so it never changes the library for other scenarios.

CREATE TABLE control_suggestions (
  id bigserial PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  scenario_id uuid NOT NULL REFERENCES scenarios ON DELETE CASCADE,
  version int NOT NULL,
  control_id uuid NOT NULL REFERENCES controls ON DELETE CASCADE,
  tef_red numeric NOT NULL CHECK (tef_red >= 0 AND tef_red <= 1),   -- share of event frequency removed
  vuln_red numeric NOT NULL CHECK (vuln_red >= 0 AND vuln_red <= 1), -- share of successful attempts removed
  lm_red numeric NOT NULL CHECK (lm_red >= 0 AND lm_red <= 1),       -- share of loss removed
  confidence text NOT NULL DEFAULT 'low' CHECK (confidence IN ('high', 'medium', 'low')),
  sources jsonb NOT NULL DEFAULT '[]',            -- list of {source_type, reference, note, url, retrieved_at}
  gap text NOT NULL DEFAULT '',                   -- what data is still missing; empty means none found
  method text NOT NULL DEFAULT '',                -- how the AI reached the effect, in plain words
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected', 'superseded')),
  change_id bigint REFERENCES ai_changes ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  decided_by uuid REFERENCES users
);

ALTER TABLE control_suggestions ENABLE ROW LEVEL SECURITY;
ALTER TABLE control_suggestions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON control_suggestions USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

CREATE INDEX control_suggestions_scenario_idx ON control_suggestions (scenario_id, created_at DESC);
CREATE UNIQUE INDEX control_suggestions_one_pending ON control_suggestions (scenario_id, control_id) WHERE status = 'pending';

-- Where a linked control's effect came from: the person typed it, or a person accepted the AI's value.
ALTER TABLE scenario_controls ADD COLUMN origin text NOT NULL DEFAULT 'analyst'
  CHECK (origin IN ('analyst', 'ai_accepted'));

-- A source from the evidence library, attached to one control link in one scenario.
CREATE TABLE scenario_control_evidence (
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  scenario_id uuid NOT NULL REFERENCES scenarios ON DELETE CASCADE,
  control_id uuid NOT NULL REFERENCES controls ON DELETE CASCADE,
  evidence_id uuid NOT NULL REFERENCES evidence ON DELETE CASCADE,
  added_by uuid REFERENCES users,
  added_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (scenario_id, control_id, evidence_id)
);

ALTER TABLE scenario_control_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE scenario_control_evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON scenario_control_evidence USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
