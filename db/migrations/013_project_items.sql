-- Migration 013: scenarios and controls belong to a project.
-- A project is one complete risk assessment. Its scenarios, its control library and its risk register
-- belong to that project, and stay apart from every other project.
-- No existing row is lost: each organisation gets one project, and all its old rows move into it.
-- The runner applies this file in one transaction. If any step fails, nothing is kept.

-- 0. These tables use FORCE row-level security. The runner may be their owner, and an owner
--    sees no rows while the policy is on. Turn the policy off for this transaction only.
--    Step 6 turns it back on. If any step fails, the runner rolls back and the policy stays as it was.
ALTER TABLE risk_projects DISABLE ROW LEVEL SECURITY;
ALTER TABLE controls      DISABLE ROW LEVEL SECURITY;
ALTER TABLE scenarios     DISABLE ROW LEVEL SECURITY;

-- 1. Give every organisation a project, so no existing row is left without one.
INSERT INTO risk_projects (org_id, name, year, risk_score, note)
SELECT o.id, 'Default assessment', EXTRACT(year FROM now())::int, 0,
       'Created when scenarios and controls moved inside a project.'
FROM organisations o
WHERE NOT EXISTS (SELECT 1 FROM risk_projects p WHERE p.org_id = o.id);

-- 2. Add the link. It starts empty, so the backfill can fill it.
ALTER TABLE controls  ADD COLUMN project_id uuid REFERENCES risk_projects;
ALTER TABLE scenarios ADD COLUMN project_id uuid REFERENCES risk_projects;

-- 3. Move existing rows into the newest project of their own organisation.
UPDATE controls c
   SET project_id = (SELECT p.id FROM risk_projects p WHERE p.org_id = c.org_id
                      ORDER BY p.year DESC, p.created_at DESC LIMIT 1)
 WHERE c.project_id IS NULL;
UPDATE scenarios s
   SET project_id = (SELECT p.id FROM risk_projects p WHERE p.org_id = s.org_id
                      ORDER BY p.year DESC, p.created_at DESC LIMIT 1)
 WHERE s.project_id IS NULL;

-- 4. No row may stay outside a project.
ALTER TABLE controls  ALTER COLUMN project_id SET NOT NULL;
ALTER TABLE scenarios ALTER COLUMN project_id SET NOT NULL;

-- 5. Codes are unique inside a project now, not across the organisation.
-- Old rows stay unique: the old key was (org_id, code), and every project is inside one organisation.
ALTER TABLE controls  DROP CONSTRAINT IF EXISTS controls_org_id_code_key;
ALTER TABLE scenarios DROP CONSTRAINT IF EXISTS scenarios_org_id_code_key;
ALTER TABLE controls  ADD CONSTRAINT controls_project_code_key UNIQUE (project_id, code);
ALTER TABLE scenarios ADD CONSTRAINT scenarios_project_code_key UNIQUE (project_id, code);

CREATE INDEX IF NOT EXISTS controls_project_idx ON controls (project_id, archived);
CREATE INDEX IF NOT EXISTS scenarios_project_idx ON scenarios (project_id, archived_at);

-- 6. Turn row-level security back on, so each organisation still sees only its own rows.
ALTER TABLE risk_projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE risk_projects FORCE ROW LEVEL SECURITY;
ALTER TABLE controls      ENABLE ROW LEVEL SECURITY;
ALTER TABLE controls      FORCE ROW LEVEL SECURITY;
ALTER TABLE scenarios     ENABLE ROW LEVEL SECURITY;
ALTER TABLE scenarios     FORCE ROW LEVEL SECURITY;
