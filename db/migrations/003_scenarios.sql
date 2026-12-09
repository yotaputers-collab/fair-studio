-- Migration 003: saved scenarios (versioned), organisation-wide control library, saved simulation runs, settings.

-- Settings (defaults match the workbook: appetite 50M; Critical > 400M, High > 200M, Medium > 50M)
ALTER TABLE org_settings
  ADD COLUMN level_medium   numeric NOT NULL DEFAULT 50000000  CHECK (level_medium >= 0),
  ADD COLUMN level_high     numeric NOT NULL DEFAULT 200000000 CHECK (level_high >= 0),
  ADD COLUMN level_critical numeric NOT NULL DEFAULT 400000000 CHECK (level_critical >= 0),
  ADD COLUMN partial_coverage numeric NOT NULL DEFAULT 0.5 CHECK (partial_coverage BETWEEN 0 AND 1),
  ADD COLUMN include_drafts boolean NOT NULL DEFAULT true,
  ADD CONSTRAINT level_order CHECK (level_medium <= level_high AND level_high <= level_critical);

-- Control library: one status per control for the whole organisation; reductions are the default effect.
UPDATE controls SET tef_red = 0 WHERE tef_red IS NULL;
UPDATE controls SET vuln_red = 0 WHERE vuln_red IS NULL;
UPDATE controls SET lm_red = 0 WHERE lm_red IS NULL;
UPDATE controls SET status = 'not_implemented' WHERE status IS NULL;
-- Earlier versions defaulted coverage to 1 (100%). NULL now means "use the organisation's partly-implemented share".
UPDATE controls SET coverage = NULL WHERE coverage = 1;
ALTER TABLE controls
  ALTER COLUMN tef_red SET NOT NULL, ALTER COLUMN tef_red SET DEFAULT 0,
  ALTER COLUMN vuln_red SET NOT NULL, ALTER COLUMN vuln_red SET DEFAULT 0,
  ALTER COLUMN lm_red SET NOT NULL, ALTER COLUMN lm_red SET DEFAULT 0,
  ALTER COLUMN status SET NOT NULL, ALTER COLUMN status SET DEFAULT 'not_implemented',
  ALTER COLUMN coverage DROP DEFAULT,                 -- NULL = use the organisation's "partly implemented" share
  ADD COLUMN description text NOT NULL DEFAULT '',
  ADD COLUMN archived boolean NOT NULL DEFAULT false,
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now(),
  ADD CONSTRAINT controls_coverage_range CHECK (coverage IS NULL OR coverage BETWEEN 0 AND 1),
  ADD CONSTRAINT controls_cost_positive CHECK (cost IS NULL OR cost >= 0);

-- Scenarios
ALTER TABLE scenarios
  ADD COLUMN description text NOT NULL DEFAULT '',
  ADD COLUMN archived_at timestamptz,
  ADD COLUMN created_by uuid REFERENCES users,
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX scenarios_org_idx ON scenarios (org_id, archived_at);

-- Which library controls apply to which scenario VERSION, with an optional per-scenario effect (NULL = library default)
ALTER TABLE scenario_controls
  ADD COLUMN version int NOT NULL DEFAULT 1,
  ADD COLUMN tef_red numeric CHECK (tef_red BETWEEN 0 AND 1),
  ADD COLUMN vuln_red numeric CHECK (vuln_red BETWEEN 0 AND 1),
  ADD COLUMN lm_red numeric CHECK (lm_red BETWEEN 0 AND 1),
  ADD COLUMN note text NOT NULL DEFAULT '';
ALTER TABLE scenario_controls DROP CONSTRAINT scenario_controls_pkey;
ALTER TABLE scenario_controls ADD PRIMARY KEY (scenario_id, version, control_id);

-- Saved runs keep the exact request (inputs, effective control effects, seed) so any number can be reproduced.
ALTER TABLE simulations
  DROP COLUMN case_name, DROP COLUMN summary,
  ADD COLUMN request jsonb NOT NULL DEFAULT '{}',
  ADD COLUMN result jsonb NOT NULL DEFAULT '{}',
  ADD COLUMN run_by uuid REFERENCES users;
CREATE INDEX simulations_scenario_idx ON simulations (scenario_id, created_at DESC);
