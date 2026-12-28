# shellcheck shell=bash
# Turns an empty Ubuntu server into a running GridCast. Terraform puts this into the server, and it
# runs once, at the first start.
#   GIT_REF      the branch or tag to run
#   HOURS        switch off after this many hours, 0 means never
#   BACKUP_FROM  a backup in S3 or in a folder. Empty: download the data and train new models
set -euo pipefail
export HOME=/root DEBIAN_FRONTEND=noninteractive
trap 'echo "The setup FAILED in line $LINENO"' ERR

# First of all, so it also works when something below fails.
# A timer with a fixed date still works after the server was restarted. `shutdown -h +minutes` does not.
if [ "$HOURS" -gt 0 ]; then
  cat > /etc/systemd/system/gridcast-end.service <<'UNIT'
[Service]
Type=oneshot
ExecStart=/usr/sbin/poweroff
UNIT
  cat > /etc/systemd/system/gridcast-end.timer <<UNIT
[Timer]
OnCalendar=$(date --utc --date="+$HOURS hours" "+%Y-%m-%d %H:%M:%S UTC")
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  systemctl enable --now gridcast-end.timer
fi

apt-get -o DPkg::Lock::Timeout=300 update --quiet
apt-get -o DPkg::Lock::Timeout=300 install --yes --quiet \
  acl ca-certificates curl docker-buildx docker-compose-v2 docker.io git make openssl python3 rsync
curl --fail --silent --show-error --location https://astral.sh/uv/0.11.30/install.sh | sh
export PATH=$HOME/.local/bin:$PATH

git clone --quiet --depth 1 --branch "$GIT_REF" https://github.com/bunyamin-polat/GridCast.git /opt/gridcast
cd /opt/gridcast

# The password is made here, so it is in no file on your computer and in no Terraform state.
(umask 077 && sed "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env.example > .env)

# The jobs in the container run as user 10001 and must be able to write here.
share_data() {
  mkdir -p data
  setfacl --recursive --modify u:10001:rwX data
  find data -type d -exec setfacl --default --modify u:10001:rwX {} +
}

share_data
make up
if [ -n "$BACKUP_FROM" ]; then
  folder=data/backups/from-cloud
  mkdir -p "$folder"
  case $BACKUP_FROM in
    s3://*) uvx --from awscli aws s3 cp --recursive --only-show-errors "$BACKUP_FROM" "$folder" ;;
    *) cp "$BACKUP_FROM"/* "$folder" ;;
  esac
  make restore FROM="$folder"
else
  for file in configs/regions/*.yaml; do
    region=$(basename "$file" .yaml)
    make data REGION="$region"
    # Without a good enough model, this region uses the simple rule, and everything else still works.
    if make train REGION="$region"; then
      make promote REGION="$region"
    else
      echo "The model for $region did not pass. Its forecasts are the same hour in an earlier week."
      make forecast REGION="$region"
    fi
  done
fi
share_data
# The image that was tested after the merge. A branch has none, so it is built here.
make start-published || make start
make smoke-test
echo "GridCast is ready"
