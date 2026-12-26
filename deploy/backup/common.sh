# shellcheck shell=bash
# Shared by the scripts in this folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

compose() { docker compose --env-file .env --file deploy/compose/compose.yaml "$@"; }

BACKUP_DIR=${BACKUP_DIR:-$(sed -n 's/^BACKUP_DIR=//p' .env)}
BACKUP_DIR=${BACKUP_DIR:-data/backups}
DATABASES="gridcast mlflow"

# The folder in FROM, or the newest finished backup.
find_backup() {
  local folder=${FROM:-$(find "$BACKUP_DIR" -maxdepth 1 -type d -name '20*Z' | sort | tail -1)}
  [ -f "$folder/gridcast.dump" ] || { echo "there is no backup in ${FROM:-$BACKUP_DIR}" >&2; exit 1; }
  echo "$folder"
}
