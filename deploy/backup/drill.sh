#!/bin/bash
# For CI: makes a backup, loses the data on purpose and restores it. Never run this where the
# forecasts matter.
[ "${CI:-}" = true ] || { echo "this deletes forecasts, so it only runs in CI" >&2; exit 1; }
source "$(dirname "$0")/common.sh"
count() { compose exec -T postgres sh -c 'psql --username "$POSTGRES_USER" --dbname gridcast -At' \
  < deploy/backup/count.sql; }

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
