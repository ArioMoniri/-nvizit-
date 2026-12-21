#!/usr/bin/env bash
# Copy the simulation server and CLI into the cloud pod's api container (/tmp/sim), make a fresh
# per-run token if none, and (re)start the loopback sim server. Run after every deploy: a deploy
# recreates the container and /tmp/sim with it. Usage: bash scripts/ops/sim/sim-install.sh
set -euo pipefail
cd "$(dirname "$0")"
POD=i-0269f8a97b02b552b; R=eu-central-1
run() {  # run one shell line on the pod, wait, print stdout
  local params id st
  params=$(python3 -c 'import json,sys;print(json.dumps({"commands":[sys.argv[1]],"executionTimeout":["600"]}))' "$1")
  id=$(aws ssm send-command --region $R --instance-ids $POD --document-name AWS-RunShellScript \
    --parameters "$params" --timeout-seconds 600 --query Command.CommandId --output text)
  for _ in $(seq 1 200); do
    sleep 2
    st=$(aws ssm get-command-invocation --region $R --command-id "$id" --instance-id $POD --query Status --output text 2>/dev/null || echo Pending)
    case "$st" in Pending|InProgress|Delayed) ;; *) break ;; esac
  done
  aws ssm get-command-invocation --region $R --command-id "$id" --instance-id $POD --query StandardOutputContent --output text
  [ "$st" = Success ] || {
    echo "sim-install: step failed ($st): ${1:0:120}" >&2
    aws ssm get-command-invocation --region $R --command-id "$id" --instance-id $POD \
      --query StandardErrorContent --output text | grep -vi token | tail -5 >&2
    exit 1
  }
}
run "docker exec onvizit-api-1 sh -c 'mkdir -p /tmp/sim && rm -f /tmp/sim/*.b64'"
for f in sim_server.py sim_cli.py; do
  b=$(base64 -w0 "$f"); s=0
  while [ $s -lt ${#b} ]; do
    run "docker exec onvizit-api-1 sh -c 'printf %s ${b:$s:20000} >> /tmp/sim/$f.b64'" > /dev/null
    s=$((s + 20000))
  done
  run "docker exec onvizit-api-1 sh -c 'base64 -d /tmp/sim/$f.b64 > /tmp/sim/$f && rm /tmp/sim/$f.b64 && wc -c /tmp/sim/$f'"
done
run "docker exec onvizit-api-1 sh -c 'test -s /tmp/sim/token || python -c \"import secrets;print(secrets.token_urlsafe(32))\" > /tmp/sim/token; chmod 600 /tmp/sim/token'"
run "$(python3 -c 'import json;print(" && ".join(json.load(open("sim-restart.ssm.json"))["commands"]))')"
