-- Migration 004: AI-proposed changes. The table exists since 001; it now keeps a reason, the time proposed
-- and the result of applying the change, so a person can review each proposal and the audit trail shows what happened.

ALTER TABLE ai_changes
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN reason text NOT NULL DEFAULT '',
  ADD COLUMN result jsonb;

CREATE INDEX ai_changes_org_idx ON ai_changes (org_id, status, created_at DESC);
