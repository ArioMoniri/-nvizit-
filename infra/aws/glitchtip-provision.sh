#!/usr/bin/env bash
# GlitchTip provisioning on every deploy (called by pod-userdata.sh bring_up, from the checkout, as root).
#
# Runs infra/glitchtip/provision.py in a one-off GlitchTip container (same image, env and network as
# glitchtip-web). It creates, if missing, the no-login service identity, the organisation `onvizit`, the
# projects api, metrics, inference, patient-web and ops-web, and a read-only API token, and writes the
# token straight into OpenBao (secret/onvizit/glitchtip#api_token). The OpenBao root token goes to the
# container on stdin only (never argv, environment or log). This script then:
#   - writes the per-service DSNs (internal host glitchtip-web:8000) and GLITCHTIP_ORG into .env (mode 600);
#   - recreates the app services whose env changed, and restarts metrics when a new token was stored
#     (exec_with_secrets.py reads OpenBao at start).
# Prints counts only: never a token or a DSN.
#
# Env: OPENBAO_KEYS_FILE (default /opt/onvizit/openbao-keys/init.txt), ENV_FILE (default .env).
set -Eeuo pipefail

keys="${OPENBAO_KEYS_FILE:-/opt/onvizit/openbao-keys/init.txt}"
env_file="${ENV_FILE:-.env}"
compose=(docker compose -f docker-compose.yml -f infra/compose/prod.yml --profile apps --profile prod)
apps=(api inference metrics patient-web ops-web)
say() { echo "glitchtip-provision: $*"; }

[[ -r $keys ]] || { say "OpenBao init output not readable"; exit 1; }

# The root token is held in a variable only and handed over on stdin (printf is a shell builtin).
result=$(
  root=$(awk -F': ' '/^Initial Root Token:/ {print $2}' "$keys")
  [[ -n $root ]] || exit 3
  printf '%s\n' "$root" \
    | "${compose[@]}" run --rm --no-deps -T -v "$PWD/infra/glitchtip:/provision:ro" \
        glitchtip-web python /provision/provision.py \
    | sed -n 's/^ONVIZIT_GLITCHTIP_PROVISIONED=//p' | tail -n 1
) || { say "provisioning container failed"; exit 1; }
[[ -n $result ]] || { say "no result from the provisioning container"; exit 1; }

# Only these keys and value shapes may reach the stack env (never the token).
dsn_re='^http://[0-9a-f]{32}@glitchtip-web:8000/[1-9][0-9]{0,9}$'
mapfile -t pairs < <(jq -r '.env | to_entries[] | "\(.key)=\(.value)"' <<< "$result")
(( ${#pairs[@]} == 6 )) || { say "unexpected result shape"; exit 1; }
for kv in "${pairs[@]}"; do
  k=${kv%%=*}; v=${kv#*=}
  case "$k" in
    GLITCHTIP_ORG) [[ $v =~ ^[a-z0-9-]{1,50}$ ]] || { say "unexpected organisation slug"; exit 1; } ;;
    GLITCHTIP_DSN_API|GLITCHTIP_DSN_METRICS|GLITCHTIP_DSN_INFERENCE|GLITCHTIP_DSN_PATIENT_WEB|GLITCHTIP_DSN_OPS_WEB)
      [[ $v =~ $dsn_re ]] || { say "unexpected DSN for $k"; exit 1; } ;;
    *) say "unexpected key $k"; exit 1 ;;
  esac
done

changed=0
touch "$env_file"; chmod 600 "$env_file"
for kv in "${pairs[@]}"; do
  k=${kv%%=*}
  if [[ "$(grep -E "^$k=" "$env_file" | tail -n 1)" != "$kv" ]]; then
    sed -i "/^$k=/d" "$env_file"
    printf '%s\n' "$kv" >> "$env_file"
    changed=1
  fi
done

token_written=$(jq -r '.token_written' <<< "$result")
say "projects=$(( ${#pairs[@]} - 1 )) env_changed=$changed token_stored=$token_written"
if (( changed )); then
  "${compose[@]}" up -d --no-deps --wait --wait-timeout 600 "${apps[@]}"
fi
if [[ $token_written == true ]]; then
  "${compose[@]}" restart metrics
fi
