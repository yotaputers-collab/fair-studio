-- Migration 002: sign-in, sessions and membership state.
ALTER TABLE users
  ADD COLUMN password_hash text,
  ADD COLUMN must_change_password boolean NOT NULL DEFAULT false,
  ADD COLUMN is_active boolean NOT NULL DEFAULT true;
ALTER TABLE users ADD CONSTRAINT users_email_lower CHECK (email = lower(email));
ALTER TABLE memberships
  ADD COLUMN is_active boolean NOT NULL DEFAULT true,
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();

-- Server-side sessions. Only a hash of the session token is stored, so a database leak cannot be replayed as logins.
CREATE TABLE sessions (
  token_hash text PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  org_id uuid REFERENCES organisations ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  last_seen timestamptz NOT NULL DEFAULT now());
CREATE INDEX sessions_user_idx ON sessions (user_id);

-- Sign-in events (not organisation-scoped: a failed login has no organisation). Append-only for the app role.
CREATE TABLE auth_events (
  id bigserial PRIMARY KEY, user_id uuid, email text, type text NOT NULL, ip text, ts timestamptz NOT NULL DEFAULT now());
