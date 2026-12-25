#!/bin/sh
# Creates the database user for Grafana. It can read the tables of GridCast and change nothing.
# Safe to run again.
set -e
psql --quiet --username "$POSTGRES_USER" --dbname gridcast --set password="$READER_PASSWORD" --set ON_ERROR_STOP=1 <<'SQL'
SELECT 'CREATE ROLE grafana_reader LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_reader') \gexec
ALTER ROLE grafana_reader PASSWORD :'password';
ALTER ROLE grafana_reader SET default_transaction_read_only = on;
ALTER ROLE grafana_reader SET statement_timeout = '10s';
GRANT SELECT ON ALL TABLES IN SCHEMA public TO grafana_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO grafana_reader;
SQL
