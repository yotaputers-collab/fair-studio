-- Migration 008: risks the AI suggests for the register.
-- A candidate is a proposal only. A person drafts it into a scenario, or dismisses it.
-- The four ranges start as ai_unreviewed, so the Review step asks for a person to look at them.

CREATE TABLE risk_candidates (
  id bigserial PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  asset text NOT NULL DEFAULT '',
  actor text NOT NULL DEFAULT '',                     -- the threat actor, in plain words
  relevance text NOT NULL DEFAULT 'medium' CHECK (relevance IN ('high', 'medium', 'low')),
  control_gap text NOT NULL DEFAULT '',               -- what protection is missing today
  regulator text NOT NULL DEFAULT '',                 -- the rule or regulator that makes this matter
  overlap text NOT NULL DEFAULT '',                   -- the AI's note about a scenario already in the register
  fills jsonb NOT NULL DEFAULT '[]',                  -- what the AI filled in
  needs jsonb NOT NULL DEFAULT '[]',                  -- what data is still missing
  ranges jsonb NOT NULL DEFAULT '{}',                 -- {tef: [min, likely, max], vuln: ..., primary: ..., secondary: ...}
  status text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'drafted', 'dismissed')),
  scenario_id uuid REFERENCES scenarios ON DELETE SET NULL,          -- the draft this candidate became
  overlap_scenario_id uuid REFERENCES scenarios ON DELETE SET NULL,  -- the register entry it may repeat
  created_by uuid REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  decided_by uuid REFERENCES users
);

ALTER TABLE risk_candidates ENABLE ROW LEVEL SECURITY;
ALTER TABLE risk_candidates FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON risk_candidates USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

CREATE INDEX risk_candidates_org_idx ON risk_candidates (org_id, status, created_at DESC);
