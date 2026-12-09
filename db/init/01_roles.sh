#!/bin/sh
# Runs once, on first start of an empty database (Postgres image init hook).
# Creates the role the application uses. It cannot bypass row-level security. Table permissions are granted by the
# migration runner (python -m fairstudio.migrate) after the tables exist.
set -e
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set}"
psql -v ON_ERROR_STOP=1 -v app_pw="$APP_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE fairstudio_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO fairstudio_app;
SQL
