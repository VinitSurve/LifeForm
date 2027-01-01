#!/usr/bin/env bash
set -euo pipefail

# Applies the LIFEFORM PostgreSQL schema migration to an explicitly configured PostgreSQL DATABASE_URL.
# Uses autocommit=True in the Python psycopg v3 fallback so explicit BEGIN; ... COMMIT; scripts work safely.
# Does NOT run automatically against production; verify DATABASE_URL before executing.

: "${DATABASE_URL:?Must supply DATABASE_URL (postgresql://user:pass@host:5432/lifeform?sslmode=require)}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
MIGRATION_FILE="$REPO_ROOT/infra/aws/migrations/001_lifeform_postgres_schema.sql"

if command -v psql >/dev/null 2>&1; then
  echo "Applying migration via psql..."
  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$MIGRATION_FILE"
else
  echo "psql not found; applying migration via backend/.venv Python psycopg..."
  "$REPO_ROOT/backend/.venv/bin/python" -c "
import os, pathlib, sys, psycopg
sql = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')
with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True) as conn:
    conn.execute(sql)
print('Migration applied successfully.')
" "$MIGRATION_FILE"
fi
