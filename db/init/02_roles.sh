#!/bin/sh
# Runs once, on first start of an empty database (Postgres image init hook).
# Creates the role the application uses. It cannot bypass row-level security and cannot edit or delete the audit log.
set -e
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set}"
psql -v ON_ERROR_STOP=1 -v app_pw="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE fairstudio_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO fairstudio_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fairstudio_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO fairstudio_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM fairstudio_app;
SQL
