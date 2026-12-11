-- Migration 009: workbook import jobs and their preview rows.
-- A job starts as a preview. Nothing in the register or the library changes until a person presses "Import and continue".
-- The preview is kept, so the page can show what was found and what was skipped, and resume at the saved step.

CREATE TABLE import_jobs (
  id bigserial PRIMARY KEY,
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  filename text NOT NULL,
  status text NOT NULL DEFAULT 'preview' CHECK (status IN ('preview', 'imported', 'failed')),
  step int NOT NULL DEFAULT 1 CHECK (step BETWEEN 1 AND 6),
  preview jsonb NOT NULL DEFAULT '{}',
  report jsonb NOT NULL DEFAULT '{}',
  created_by uuid REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  imported_at timestamptz
);

ALTER TABLE import_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE import_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON import_jobs USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
CREATE INDEX import_jobs_org_idx ON import_jobs (org_id, created_at DESC);

CREATE TABLE import_rows (
  id bigserial PRIMARY KEY,
  job_id bigint NOT NULL REFERENCES import_jobs ON DELETE CASCADE,
  org_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
  sheet text NOT NULL DEFAULT '',
  row_no int,
  kind text NOT NULL DEFAULT '',                   -- setting | control | scenario | sheet
  status text NOT NULL CHECK (status IN ('ok', 'check', 'skipped', 'created')),
  message text NOT NULL DEFAULT '',
  payload jsonb NOT NULL DEFAULT '{}'
);

ALTER TABLE import_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE import_rows FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON import_rows USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
CREATE INDEX import_rows_job_idx ON import_rows (job_id, id);
