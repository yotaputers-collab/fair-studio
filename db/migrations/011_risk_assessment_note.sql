-- Migration 011: a short reason with each annual risk assessment.
-- A person writes it, so the trend can explain itself: what changed this year and why.

ALTER TABLE risk_assessments ADD COLUMN IF NOT EXISTS note text NOT NULL DEFAULT '';
