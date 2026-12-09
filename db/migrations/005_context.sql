-- Migration 005: organisation context and the asset inventory.
-- These are the basis for most AI suggestions, so the agent reads both with every run.

-- One profile per organisation: who you are, what rules apply, and what matters most.
CREATE TABLE org_context (
  org_id uuid PRIMARY KEY REFERENCES organisations ON DELETE CASCADE,
  sector text NOT NULL DEFAULT '',
  size_band text NOT NULL DEFAULT '',          -- micro | small | medium | large | enterprise, or empty
  countries text NOT NULL DEFAULT '',
  regulations text NOT NULL DEFAULT '',
  crown_jewels text NOT NULL DEFAULT '',       -- the systems and data the organisation cannot lose
  notes text NOT NULL DEFAULT '',
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by uuid REFERENCES users
);

ALTER TABLE org_context ENABLE ROW LEVEL SECURITY;
ALTER TABLE org_context FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON org_context USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

-- The asset inventory already existed but nothing used it. It now needs notes and an archive flag.
ALTER TABLE assets
  ADD COLUMN notes text NOT NULL DEFAULT '',
  ADD COLUMN archived boolean NOT NULL DEFAULT false,
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX assets_org_idx ON assets (org_id, archived);
