"""Apply db/migrations/*.sql in order, once each, then (re)grant table permissions to the application role.
Run as the database OWNER:   DATABASE_URL=postgresql://owner:...@db/fairstudio python -m fairstudio.migrate"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

from .dbhelp import explain_db_error

POST_SQL = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fairstudio_app') THEN
    GRANT USAGE ON SCHEMA public TO fairstudio_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fairstudio_app;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO fairstudio_app;
    REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM fairstudio_app;
    REVOKE UPDATE, DELETE, TRUNCATE ON auth_events FROM fairstudio_app;
    REVOKE ALL ON schema_migrations FROM fairstudio_app;
  END IF;
END $$;
"""


def apply(url: str, directory: str | Path | None = None) -> list[str]:
    folder = Path(directory or os.environ.get("MIGRATIONS_DIR", "migrations"))
    files = sorted(folder.glob("*.sql"))
    if not files:
        raise SystemExit(f"no migrations found in {folder}")
    applied: list[str] = []
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("SELECT pg_advisory_lock(727001)")  # one runner at a time
        try:
            c.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
            done = {r[0] for r in c.execute("SELECT version FROM schema_migrations").fetchall()}
            # A database made before migrations existed already has the initial schema: record it instead of re-running it.
            if not done and c.execute("SELECT to_regclass('public.organisations')").fetchone()[0]:
                c.execute("INSERT INTO schema_migrations (version) VALUES ('001_initial')")
                done.add("001_initial")
            for f in files:
                if f.stem in done:
                    continue
                with c.transaction():
                    c.execute(f.read_text())
                    c.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (f.stem,))
                applied.append(f.stem)
            c.execute(POST_SQL)
        finally:
            c.execute("SELECT pg_advisory_unlock(727001)")
    return applied


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    try:
        done = apply(url)
    except psycopg.OperationalError as e:
        sys.exit(f"migrate: could not connect or the connection was lost.\n{explain_db_error(e)}")
    except psycopg.Error as e:
        sys.exit(f"migrate: a migration failed and was rolled back (nothing from it was kept).\n{explain_db_error(e)}")
    print("applied:", ", ".join(done) if done else "nothing to do (already up to date)")


if __name__ == "__main__":
    main()
