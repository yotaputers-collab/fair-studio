-- Migration 012: risk projects.
-- A project is one complete risk assessment, with a name, for one year.
-- An organisation can keep many projects. The trends report groups them by year.
-- This replaces the old one-per-year risk_assessments table.
--
-- The runner applies this file in one transaction. If any step fails, nothing is kept
-- and the old table stays as it was. The old rows are copied before the table is dropped.

CREATE TABLE IF NOT EXISTS risk_projects (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  name text NOT NULL,
  year int NOT NULL,
  risk_score numeric(15,2) NOT NULL,
  note text NOT NULL DEFAULT '',
  created_by uuid REFERENCES users ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS risk_projects_org_year ON risk_projects (org_id, year DESC);

-- Keep every assessment that was already saved: each one becomes a project named after its year.
-- The table is only read if it is there, so a database without it still migrates.
DO $$
BEGIN
  IF to_regclass('public.risk_assessments') IS NOT NULL THEN
    INSERT INTO risk_projects (org_id, name, year, risk_score, note, created_at, updated_at)
    SELECT org_id, 'Assessment ' || year, year, risk_score, coalesce(note, ''),
           coalesce(created_at, now()), coalesce(created_at, now())
    FROM risk_assessments;
    DROP TABLE risk_assessments;
  END IF;
END $$;

-- Row-level security policy (same pattern as all other tenant tables)
DO $$ DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['risk_projects'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %I USING (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)', t);
  END LOOP;
END $$;
