#!/bin/bash
# For CI: makes a backup, loses the data on purpose and restores it. Never run this where the
# forecasts matter.
[ "${CI:-}" = true ] || { echo "this deletes forecasts, so it only runs in CI" >&2; exit 1; }
source "$(dirname "$0")/common.sh"
count() { compose exec -T postgres sh -c 'psql --username "$POSTGRES_USER" --dbname gridcast -At' \
  < deploy/backup/count.sql; }

# The first job normally creates the tables.
uv run --env-file .env python - <<'PYTHON'
from gridcast.adapters.forecast_store import open_store
from gridcast.config import load_config

with open_store("new_york", **load_config("new_york").database.model_dump()):
    pass
PYTHON
make drill
before=$(count)
echo "$before"
deploy/backup/backup.sh
deploy/backup/check.sh

if deploy/backup/restore.sh; then
  echo "it must never replace forecasts without REPLACE=yes" >&2
  exit 1
fi
make drill-end
[ "$(count)" != "$before" ] || { echo "nothing was lost, so this proves nothing" >&2; exit 1; }
deploy/backup/restore.sh
[ "$(count)" = "$before" ] || { echo "the restored data is different" >&2; exit 1; }
make smoke-test
