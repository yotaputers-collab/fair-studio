-- Migration 010: risk assessments (annual risk tracking)
-- One record per organisation per year, storing the residual risk score
-- UNIQUE(org_id, year) ensures only one assessment per year per organisation

CREATE TABLE IF NOT EXISTS risk_assessments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  year int NOT NULL,
  risk_score numeric(15,2) NOT NULL,
  scenario_id uuid REFERENCES scenarios ON DELETE SET NULL,
  created_at timestamptz DEFAULT now(),
  UNIQUE(org_id, year)
);

-- Row-level security policy (same pattern as all other tenant tables)
DO $$ DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['risk_assessments'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %I USING (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)', t);
  END LOOP;
END $$;