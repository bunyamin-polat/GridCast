#!/bin/bash
# Opens private tunnels to the server, until you press Ctrl+C. Other ports than at home, so the
# project can run on your computer at the same time.
set -euo pipefail
cd "$(dirname "$0")"
command -v session-manager-plugin >/dev/null || {
  echo "Install the Session Manager plugin first: https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html" >&2
  exit 1
}
server=$(terraform output -raw instance_id)
region=$(terraform output -raw region)

trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
tunnel() { # port on the server, port here
  aws ssm start-session --region "$region" --target "$server" \
    --document-name AWS-StartPortForwardingSession \
    --parameters "portNumber=$1,localPortNumber=$2" >/dev/null &
}
tunnel 8000 18000
tunnel 5001 15001
tunnel 4200 14200
tunnel 3000 13000
cat <<TEXT
Web page  http://localhost:18000
MLflow    http://localhost:15001
Prefect   http://localhost:14200
Grafana   http://localhost:13000/d/gridcast
Press Ctrl+C to close.
TEXT
wait
