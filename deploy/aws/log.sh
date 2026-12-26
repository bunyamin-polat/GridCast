#!/bin/bash
# Shows what the server does while it installs everything.
set -euo pipefail
cd "$(dirname "$0")"
aws ssm start-session --region "$(terraform output -raw region)" \
  --target "$(terraform output -raw instance_id)" \
  --document-name AWS-StartInteractiveCommand \
  --parameters 'command=["sudo tail --lines 40 --follow /var/log/cloud-init-output.log"]'
