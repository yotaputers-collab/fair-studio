-- Migration 001: initial schema (PostgreSQL 14+). Multi-organisation by design:
-- every business table has org_id and row-level security keyed on the session setting app.org_id,
-- so one organisation can never read another's rows even if application code has a bug.
-- The application connects as a NON-owner role (see db/init/01_roles.sh) so these policies always apply.
-- The API sets it per request:  SELECT set_config('app.org_id', '<uuid>', true);
-- If it is not set, no rows are visible or writable (fail closed).

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE organisations (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, created_at timestamptz DEFAULT now());
CREATE TABLE users (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email text UNIQUE NOT NULL, name text, created_at timestamptz DEFAULT now());
CREATE TABLE memberships (
  org_id uuid REFERENCES organisations ON DELETE CASCADE, user_id uuid REFERENCES users ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('admin','analyst','reviewer','viewer')), PRIMARY KEY (org_id, user_id));
CREATE TABLE org_settings (
  org_id uuid PRIMARY KEY REFERENCES organisations, appetite_annual numeric, iterations int DEFAULT 10000,
  distribution text DEFAULT 'triangular' CHECK (distribution IN ('uniform','triangular','pert')),
  approval_valid_months int DEFAULT 12);

-- Context and assets (feed scenario suggestions)
CREATE TABLE assets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organisations, name text NOT NULL,
  criticality text, data_held text, exposure text CHECK (exposure IN ('internal','internet_facing','vendor_hosted')),
  source text DEFAULT 'manual');

-- Evidence library
CREATE TABLE evidence (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organisations, title text NOT NULL,
  type text CHECK (type IN ('public_report','regulator','standard','your_data','expert_estimate')),
  publisher text, year int, url text, file_ref text, reliability text, added_by uuid REFERENCES users, added_at timestamptz DEFAULT now());

-- Controls (per-organisation library)
CREATE TABLE controls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organisations, code text NOT NULL, name text NOT NULL,
  tef_red numeric CHECK (tef_red BETWEEN 0 AND 1), vuln_red numeric CHECK (vuln_red BETWEEN 0 AND 1), lm_red numeric CHECK (lm_red BETWEEN 0 AND 1),
  status text CHECK (status IN ('implemented','partial','not_implemented')), coverage numeric DEFAULT 1, cost numeric, UNIQUE (org_id, code));

-- Scenarios, with a version per change so approvals refer to exactly what was reviewed
CREATE TABLE scenarios (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organisations, code text NOT NULL, name text NOT NULL,
  asset_id uuid REFERENCES assets, threat_actor text, status text NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','in_review','changes_requested','approved','rejected','archived')),
  owner_id uuid REFERENCES users, current_version int DEFAULT 1, UNIQUE (org_id, code));
CREATE TABLE scenario_inputs (
  org_id uuid NOT NULL REFERENCES organisations,
  scenario_id uuid REFERENCES scenarios ON DELETE CASCADE, version int, factor text CHECK (factor IN ('tef','vuln','primary','secondary')),
  min_v numeric NOT NULL, likely_v numeric NOT NULL, max_v numeric NOT NULL, CHECK (min_v <= likely_v AND likely_v <= max_v),
  origin text NOT NULL CHECK (origin IN ('analyst','ai_accepted','ai_unreviewed')), confidence text CHECK (confidence IN ('high','medium','low')),
  PRIMARY KEY (scenario_id, version, factor));
CREATE TABLE input_evidence (org_id uuid NOT NULL REFERENCES organisations, scenario_id uuid, version int, factor text, evidence_id uuid REFERENCES evidence, note text,
  FOREIGN KEY (scenario_id, version, factor) REFERENCES scenario_inputs ON DELETE CASCADE);
CREATE TABLE scenario_controls (org_id uuid NOT NULL REFERENCES organisations, scenario_id uuid REFERENCES scenarios ON DELETE CASCADE, control_id uuid REFERENCES controls, PRIMARY KEY (scenario_id, control_id));

-- Results are reproducible: store seed, distribution and engine version with the numbers
CREATE TABLE simulations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organisations, scenario_id uuid REFERENCES scenarios,
  version int, case_name text, n int, seed bigint, distribution text, engine_version text, summary jsonb, created_at timestamptz DEFAULT now());

-- Review and approval
CREATE TABLE reviews (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES organisations, scenario_id uuid REFERENCES scenarios, version int,
  submitted_by uuid REFERENCES users, reviewer_id uuid REFERENCES users, decision text CHECK (decision IN ('approved','changes_requested','rejected')),
  comment text, decided_at timestamptz, valid_until date,
  CHECK (reviewer_id IS NULL OR reviewer_id <> submitted_by));  -- no self-approval

-- Agent harness
CREATE TABLE skills (name text PRIMARY KEY, description text, instructions text, source text CHECK (source IN ('built_in','custom')), version int DEFAULT 1, active bool DEFAULT true);
CREATE TABLE org_skills (org_id uuid REFERENCES organisations, skill_name text REFERENCES skills, enabled bool DEFAULT true, PRIMARY KEY (org_id, skill_name));
CREATE TABLE ai_changes (
  id bigserial PRIMARY KEY, org_id uuid NOT NULL REFERENCES organisations, tool text, args jsonb, proposed_by uuid REFERENCES users,
  status text DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')), decided_by uuid REFERENCES users, decided_at timestamptz);

-- Append-only audit log
CREATE TABLE audit_log (id bigserial PRIMARY KEY, org_id uuid NOT NULL, user_id uuid, type text NOT NULL, detail jsonb, ts timestamptz DEFAULT now());
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM PUBLIC;

-- Row-level security on every tenant table
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['org_settings','assets','evidence','controls','scenarios','scenario_inputs','input_evidence','scenario_controls','simulations','reviews','org_skills','ai_changes','audit_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %I USING (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)', t);
  END LOOP; END $$;
