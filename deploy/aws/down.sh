#!/bin/bash
# Deletes everything, and then asks AWS itself whether something is left. Something that was made or
# changed by hand is not in the Terraform state, and it would go on costing money.
set -euo pipefail
cd "$(dirname "$0")"

region=$(terraform output -raw region)
export AWS_REGION=$region AWS_PAGER=""
terraform destroy "$@"

echo "Asking AWS what is left in $region ..."
tag=Name=tag:Project,Values=gridcast
left=$(
  aws ec2 describe-instances --output text --query 'Reservations[].Instances[].InstanceId' \
    --filters $tag Name=instance-state-name,Values=pending,running,stopping,stopped
  aws ec2 describe-volumes --output text --query 'Volumes[].VolumeId' --filters $tag
  aws ec2 describe-vpcs --output text --query 'Vpcs[].VpcId' --filters $tag
  aws s3api list-buckets --output text --query 'Buckets[?starts_with(Name, `gridcast-`)].Name'
  aws iam list-roles --output text --query 'Roles[?starts_with(RoleName, `gridcast-`)].RoleName'
)
if [ -n "$left" ]; then
  echo "This is still there:" >&2
  echo "$left" >&2
  exit 1
fi
echo "Nothing is left."
