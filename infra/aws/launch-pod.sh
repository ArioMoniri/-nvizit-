#!/usr/bin/env bash
# Launch the Önvizit pod through the only path the deploy user is allowed: launch template
# lt-0762dc1e31cc67007 (eu-central-1). The template's AMI and user-data are overridden with a clean
# Ubuntu 24.04 LTS image and infra/aws/pod-userdata.sh, rendered with the parameters below.
#
#   infra/aws/launch-pod.sh [--ref <git ref>] [--name onvizit-staging] [--env staging]
#                           [--tunnel-token-file <file>] [--domain <domain>] [--dry-run]
#
# --dry-run asks EC2 to validate permissions without launching (DryRunOperation = success).
# Status after boot (no inbound, no console): read the instance tags onvizit:tunnel / onvizit:status,
#   aws ec2 describe-instances --filters Name=tag:t3:pod,Values=onvizit \
#     --query 'Reservations[].Instances[].[InstanceId,State.Name,Tags[?Key==`onvizit:tunnel`].Value|[0],Tags[?Key==`onvizit:status`].Value|[0]]'
# or s3://intake-clips/onvizit/pod-status.json when the instance role may write there.
set -euo pipefail
cd "$(dirname "$0")"

REGION=eu-central-1
TEMPLATE_ID=lt-0762dc1e31cc67007
INSTANCE_TYPE=m7i.2xlarge
POD_TAG=onvizit
UBUNTU_OWNER=099720109477 # Canonical

ref=main name=onvizit-staging env=staging token_file="" domain="" dry=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ref) ref="$2"; shift 2 ;;
    --name) name="$2"; shift 2 ;;
    --env) env="$2"; shift 2 ;;
    --tunnel-token-file) token_file="$2"; shift 2 ;;
    --domain) domain="$2"; shift 2 ;;
    --dry-run) dry=(--dry-run); shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
for v in ref name env domain; do
  [[ "${!v}" =~ ^[A-Za-z0-9._/-]*$ ]] || { echo "invalid --$v" >&2; exit 2; }
done

ami=$(aws ec2 describe-images --region "$REGION" --owners "$UBUNTU_OWNER" \
  --filters 'Name=name,Values=ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*' 'Name=state,Values=available' \
  --query 'sort_by(Images,&CreationDate)[-1].ImageId' --output text)
[[ "$ami" == ami-* ]] || { echo "could not resolve the Ubuntu 24.04 AMI" >&2; exit 1; }
echo "launch-pod: AMI $ami (Ubuntu 24.04 LTS amd64, latest), ref $ref, name $name"

token=""
if [[ -n "$token_file" ]]; then
  token=$(tr -d '[:space:]' < "$token_file")
  [[ -n "$domain" ]] || { echo "--domain is required with a named tunnel token" >&2; exit 2; }
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
params="$work/params"
{
  printf 'ONVIZIT_REF=%q\n' "$ref"
  printf 'ONVIZIT_ENV=%q\n' "$env"
  printf 'ONVIZIT_DOMAIN=%q\n' "$domain"
  printf 'CLOUDFLARE_TUNNEL_TOKEN=%q\n' "$token"
} > "$params"
# Insert the parameter block at the marker line; cloud-init accepts gzip-compressed user-data.
sed -e "/^# @@ONVIZIT_PARAMS@@$/r $params" pod-userdata.sh > "$work/user-data.sh"
gzip -9 -n -c "$work/user-data.sh" > "$work/user-data.gz"
size=$(stat -c %s "$work/user-data.gz")
(( size < 16384 )) || { echo "user-data too large ($size bytes)" >&2; exit 1; }

aws ec2 run-instances "${dry[@]}" --region "$REGION" \
  --launch-template "LaunchTemplateId=$TEMPLATE_ID" \
  --image-id "$ami" \
  --instance-type "$INSTANCE_TYPE" \
  --user-data "fileb://$work/user-data.gz" \
  --metadata-options 'HttpTokens=required,HttpEndpoint=enabled,HttpPutResponseHopLimit=2' \
  --tag-specifications \
    "ResourceType=instance,Tags=[{Key=t3:pod,Value=$POD_TAG},{Key=Name,Value=$name},{Key=onvizit:ref,Value=$ref}]" \
  --query 'Instances[].[InstanceId,PrivateIpAddress]' --output text
