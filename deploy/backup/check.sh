#!/bin/bash
# Proves that a backup can be used: restores it into two temporary containers, counts the rows and
# loads the models in use. The running system is not touched. Run it with `make check-backup`.
source "$(dirname "$0")/common.sh"
folder=$(find_backup)
folder=$(cd "$folder" && pwd)
echo "checking $folder"

name=gridcast-check-$$
files=$(mktemp -d)
clean_up() {
  docker rm --force --volumes "$name-mlflow" "$name-postgres" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
  rm -rf "$files"
}
trap clean_up EXIT

# `config --images mlflow` also lists what MLflow depends on, in any order. So read the name itself.
image() {
  compose config --format json \
    | python3 -c "import json, sys; print(json.load(sys.stdin)['services']['$1']['image'])"
}
docker network create "$name" >/dev/null
docker run --detach --name "$name-postgres" --network "$name" --env POSTGRES_PASSWORD=check \
  "$(image postgres)" >/dev/null
# The server starts twice when it is new. Only the second one listens on the network.
for _ in $(seq 60); do
  docker exec "$name-postgres" pg_isready --quiet --host "$name-postgres" && break
  sleep 0.5
done
for database in $DATABASES; do
  docker exec "$name-postgres" createdb --username postgres "$database"
  docker exec -i "$name-postgres" pg_restore --username postgres --dbname "$database" \
    --no-owner --no-privileges --exit-on-error < "$folder/$database.dump"
done

docker exec -i "$name-postgres" psql --username postgres --dbname gridcast -At \
  < deploy/backup/count.sql > "$files/counts.txt"
while read -r table before; do
  now=$(awk -v table="$table" '$1 == table {print $2}' "$files/counts.txt")
  echo "$table: $now rows, $before when the backup started"
  [ "${now:-0}" -ge "$before" ] || { echo "rows are missing" >&2; exit 1; }
done < "$folder/counts.txt"

mkdir "$files/mlflow" && tar -C "$files/mlflow" -xzf "$folder/mlflow-files.tar.gz"
docker run --detach --name "$name-mlflow" --network "$name" --publish 127.0.0.1::5000 \
  --volume "$files/mlflow:/artifacts:ro" --env MLFLOW_DISABLE_TELEMETRY=true "$(image mlflow)" \
  mlflow server --host 0.0.0.0 --port 5000 --workers 1 --artifacts-destination /artifacts \
  --backend-store-uri "postgresql://postgres:check@$name-postgres:5432/mlflow" >/dev/null
address=http://$(docker port "$name-mlflow" 5000 | head -1)
for _ in $(seq 60); do
  curl --silent --fail --output /dev/null "$address/health" && break
  sleep 0.5
done
uv run python deploy/backup/load_models.py "$address"
echo "the backup is complete"
