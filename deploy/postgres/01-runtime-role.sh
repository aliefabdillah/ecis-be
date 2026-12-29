#!/bin/sh
set -eu

# Runs once on first database initialization. Table/column grants are applied by
# `python scripts/provision_runtime.py` after migrations (see the migrate service).
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v runtime_role="$RUNTIME_DB_ROLE" -v runtime_password="$RUNTIME_DB_PASSWORD" <<'SQL'
CREATE ROLE :"runtime_role" LOGIN PASSWORD :'runtime_password';
SQL
