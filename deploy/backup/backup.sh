#!/bin/bash
# Saves what cannot be made again: forecasts, models and raw data. Run it with `make backup`.
source "$(dirname "$0")/common.sh"

mkdir -p "$BACKUP_DIR"
if [ "$(df -P "$BACKUP_DIR" | awk 'END {print $1}')" = "$(df -P . | awk 'END {print $1}')" ]; then
  echo "WARNING: $BACKUP_DIR is on the same disk as the project. That is only safe when a cloud" >&2
  echo "drive copies this folder. Otherwise, set BACKUP_DIR in .env to a folder on another disk." >&2
fi

name=$(date -u +%Y%m%dT%H%M%SZ)
folder=$BACKUP_DIR/$name.partial
mkdir "$folder"

# The rows are counted first, so a complete backup has at least this many.
compose exec -T postgres sh -c 'psql --username "$POSTGRES_USER" --dbname gridcast -At' \
  < deploy/backup/count.sql > "$folder/counts.txt"
# MLflow's database comes before its files, so every model in it also has its files.
for database in $DATABASES; do
  compose exec -T postgres sh -c "pg_dump --username \"\$POSTGRES_USER\" --format custom $database" \
    > "$folder/$database.dump"
done
compose exec -T mlflow tar -C /artifacts -czf - . > "$folder/mlflow-files.tar.gz"
if [ -d data/interim ]; then tar -czf "$folder/interim.tar.gz" data/interim; fi

# Raw files never change, so only new ones are copied. All backups share them.
if [ -d data/raw ]; then
  mkdir -p "$BACKUP_DIR/raw"
  rsync -a --ignore-existing data/raw/ "$BACKUP_DIR/raw/"
fi

# Only a finished backup gets its real name.
mv "$folder" "$BACKUP_DIR/$name"
echo "saved $BACKUP_DIR/$name ($(du -sh "$BACKUP_DIR/$name" | cut -f1)) and the raw data ($(du -sh "$BACKUP_DIR/raw" 2>/dev/null | cut -f1))"
