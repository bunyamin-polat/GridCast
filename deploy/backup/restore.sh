#!/bin/bash
# Puts a backup into the running services. Run it with `make restore`, on a new computer after
# `make up`. Everything that is in the databases now is replaced.
source "$(dirname "$0")/common.sh"
folder=$(find_backup)

rows=$(compose exec -T postgres sh -c 'psql --username "$POSTGRES_USER" --dbname gridcast -At' \
  < deploy/backup/count.sql 2>/dev/null | awk '{sum += $2} END {print sum + 0}')
if [ "$rows" -gt 0 ] && [ "${REPLACE:-no}" != yes ]; then
  echo "The database already has $rows rows. They would be lost." >&2
  echo "Make a backup first, then run: make restore FROM=$folder REPLACE=yes" >&2
  exit 1
fi
echo "restoring $folder"

# Nobody may write while the databases are replaced.
running=$(compose --profile app ps --services --status running | grep -xE 'api|scheduler|mlflow' || true)
# shellcheck disable=SC2086 # one word per service
[ -z "$running" ] || compose --profile app stop $running

for database in $DATABASES; do
  compose exec -T postgres sh -c "dropdb --username \"\$POSTGRES_USER\" --force --if-exists $database \
    && createdb --username \"\$POSTGRES_USER\" $database"
  compose exec -T postgres sh -c "pg_restore --username \"\$POSTGRES_USER\" --dbname $database \
    --no-owner --no-privileges --exit-on-error" < "$folder/$database.dump"
done
compose run --rm --no-deps -T --entrypoint sh mlflow -c \
  'find /artifacts -mindepth 1 -delete && tar -C /artifacts -xzf -' < "$folder/mlflow-files.tar.gz"

# Files that are already here stay as they are.
mkdir -p data
if [ -f "$folder/interim.tar.gz" ] && [ ! -e data/interim/new_york/demand.parquet ]; then
  tar -xzf "$folder/interim.tar.gz"
fi
if [ -d "$BACKUP_DIR/raw" ]; then rsync -a --ignore-existing "$BACKUP_DIR/raw/" data/raw/; fi

compose exec -T postgres sh < deploy/compose/postgres/create-reader.sh
# The backup can be older than the code, and its tables and views too. So this comes first.
make views
# shellcheck disable=SC2086
[ -z "$running" ] || compose --profile app up --detach --wait $running
echo "restored $folder"
