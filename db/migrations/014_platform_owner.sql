-- Migration 014: platform owner accounts.
-- A platform owner manages organisations (create, delete) from a separate interface outside every organisation.
-- Organisation admins can no longer create organisations.
ALTER TABLE users ADD COLUMN is_platform_owner boolean NOT NULL DEFAULT false;
