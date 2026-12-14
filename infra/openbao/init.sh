#!/bin/sh
# OpenBao provisioning for Önvizit. Idempotent; runs on every `compose up`.
#
# OPENBAO_MODE=dev     the server runs with -dev; root token comes from OPENBAO_DEV_ROOT_TOKEN.
# OPENBAO_MODE=server  the server runs with file storage (infra/openbao/server.hcl). On first start
#                      this script initialises it (1 key share; see infra/aws/README.md for the
#                      trade-off) and writes the unseal key + root token to /keys/init.txt (a
#                      host directory readable by root only). Every later start unseals from it.
#
# Provisions:
#   transit/keys/pii-data     aes256-gcm96, column-level encryption of patient identifiers
#   transit/keys/doc-signing  ed25519, signs canonical summary documents
#   transit/keys/withdrawal-codes  keyed hashes (HMAC, key version 1) of research withdrawal codes; never
#                             rotated for HMAC (the api pins version 1 so stored hashes stay findable)
#   secret/onvizit/elevenlabs api_key       (kv v2; written only when ELEVENLABS_API_KEY is given)
#   secret/onvizit/llm        api_key, provider (written only when LLM_API_KEY is given)
#   secret/onvizit/lambda     api_key (GPU lifecycle; written only when LAMBDA_API_KEY is given)
#   secret/onvizit/tsa        username, password (qualified time-stamp authority basic auth; written
#                             only when TSA_USERNAME is given; the api reads it at start via the shim)
#   secret/onvizit/glitchtip  api_token (ops "Hatalar" screen reads issues; written here only when
#                             GLITCHTIP_API_TOKEN is given; on the pod infra/aws/glitchtip-provision.sh
#                             writes a read-only token there on every deploy; or set from the ops panel)
#   The ops panel ("API ayarları") sets or rotates these keys with a four-eyes action: services/api
#   stages the new value at secret/onvizit/pending/<action_id>, writes it to the provider path on
#   approval and destroys the staged copy. inference re-reads keys with a short cache (no redeploy).
#   policies onvizit-api, onvizit-inference, onvizit-metrics and one periodic token each in
#   /tokens/<svc>/token (metrics only when its token volume is mounted)
#
# Service tokens are periodic (72 h): valid only while renewed at least once per period. They are
# renewed by the api itself (renew-self every ~12 h), by exec_with_secrets.py at every service start
# and, in the prod overlay, by openbao-unsealer every OPENBAO_TOKEN_CHECK_S (default 1 h), which also
# re-issues a token that is no longer valid; the api re-reads its token file on the next 403.
# Expired anyway? Run openbao-init again (infra/aws/README.md, "OpenBao service tokens").
set -eu

: "${BAO_ADDR:?}"
mode="${OPENBAO_MODE:-dev}"
keys_file=/keys/init.txt

log() { echo "openbao-init: $*"; }

wait_for_server() {
  i=0
  until wget -q -O /dev/null "$BAO_ADDR/v1/sys/seal-status"; do
    i=$((i + 1)); [ "$i" -gt 60 ] && { log "server not reachable"; exit 1; }
    sleep 1
  done
}

wait_for_server

unseal_if_sealed() {
  if bao status 2>/dev/null | grep -Eq '^Sealed[[:space:]]+true'; then
    log "unsealing"
    bao operator unseal "$(awk -F': ' '/^Unseal Key 1:/ {print $2}' "$keys_file")" > /dev/null
  fi
}

# The root token (server mode: from the init output; dev: from the environment). Never logged.
root_token() {
  if [ "$mode" = "server" ]; then
    [ -s "$keys_file" ] || return 1
    awk -F': ' '/^Initial Root Token:/ {print $2}' "$keys_file"
  else
    printf '%s\n' "${OPENBAO_DEV_ROOT_TOKEN:?}"
  fi
}

# Keep /tokens/<svc>/token valid: renew it while OpenBao still accepts it, otherwise issue a new one
# (needs BAO_TOKEN = root). Written so that it is safe without `set -e` (it runs in `||` contexts):
# a failed create never replaces the file. Token values go to files only, never to stdout or logs.
issue_token() {
  svc="$1"; out="/tokens/$svc/token"
  if [ -s "$out" ] && BAO_TOKEN="$(cat "$out")" bao token lookup > /dev/null 2>&1; then
    BAO_TOKEN="$(cat "$out")" bao token renew > /dev/null 2>&1 || log "renew failed for $svc"
    return 0
  fi
  umask 022
  if ! bao token create -orphan -policy="onvizit-$svc" -period=72h \
    -display-name="onvizit-$svc" -field=token > "$out.tmp" 2> /dev/null || [ ! -s "$out.tmp" ]; then
    rm -f "$out.tmp"
    log "could not issue token for $svc"
    return 1
  fi
  mv "$out.tmp" "$out" && chmod 0444 "$out" || return 1
  log "issued token for $svc"
}

# Renew (or re-issue) every service token whose volume is mounted here. Subshell: BAO_TOKEN stays local.
maintain_tokens() (
  BAO_TOKEN="$(root_token)" && [ -n "$BAO_TOKEN" ] || { log "no root token for token maintenance"; exit 1; }
  export BAO_TOKEN
  rc=0
  for svc in api inference metrics; do
    [ -d "/tokens/$svc" ] || continue
    issue_token "$svc" || rc=1
  done
  exit "$rc"
)

# Watcher mode (prod overlay service openbao-unsealer): re-unseal after an OpenBao container restart,
# and keep the service tokens alive every OPENBAO_TOKEN_CHECK_S seconds (retry after 5 min on failure)
# even while a service is down (incident 2026-12-13: nothing renewed them and both expired after 72 h).
if [ "${OPENBAO_UNSEAL_LOOP:-0}" = "1" ]; then
  check_every="${OPENBAO_TOKEN_CHECK_S:-3600}"
  next_check=0
  while true; do
    [ -s "$keys_file" ] && unseal_if_sealed || true
    now="$(date +%s)"
    if [ "$now" -ge "$next_check" ]; then
      if maintain_tokens; then
        next_check=$((now + check_every))
      else
        log "token maintenance failed; retrying in 300 s"
        next_check=$((now + 300))
      fi
    fi
    sleep 15
  done
fi

if [ "$mode" = "server" ]; then
  if bao status 2>/dev/null | grep -Eq '^Initialized[[:space:]]+false'; then
    log "initialising"
    umask 077
    bao operator init -key-shares=1 -key-threshold=1 > "$keys_file"
  fi
  [ -s "$keys_file" ] || { log "server is initialised but $keys_file is missing"; exit 1; }
  unseal_if_sealed
fi
BAO_TOKEN="$(root_token)"
export BAO_TOKEN

mounted() { bao secrets list | awk '{print $1}' | grep -qx "$1"; }

mounted transit/ || bao secrets enable transit
mounted secret/ || bao secrets enable -path=secret -version=2 kv

bao read transit/keys/pii-data > /dev/null 2>&1 \
  || bao write -f transit/keys/pii-data type=aes256-gcm96 exportable=false allow_plaintext_backup=false
bao read transit/keys/doc-signing > /dev/null 2>&1 \
  || bao write -f transit/keys/doc-signing type=ed25519 exportable=false allow_plaintext_backup=false
bao read transit/keys/withdrawal-codes > /dev/null 2>&1 \
  || bao write -f transit/keys/withdrawal-codes type=aes256-gcm96 exportable=false allow_plaintext_backup=false
# Keys are never deleted by accident.
bao write transit/keys/pii-data/config deletion_allowed=false > /dev/null
bao write transit/keys/doc-signing/config deletion_allowed=false > /dev/null
bao write transit/keys/withdrawal-codes/config deletion_allowed=false > /dev/null

if [ -n "${ELEVENLABS_API_KEY:-}" ]; then
  bao kv put -mount=secret onvizit/elevenlabs api_key="$ELEVENLABS_API_KEY" > /dev/null
  log "stored elevenlabs key"
fi
if [ -n "${LLM_API_KEY:-}" ]; then
  bao kv put -mount=secret onvizit/llm api_key="$LLM_API_KEY" provider="${LLM_PROVIDER:-}" > /dev/null
  log "stored llm key"
fi
if [ -n "${LAMBDA_API_KEY:-}" ]; then
  bao kv put -mount=secret onvizit/lambda api_key="$LAMBDA_API_KEY" > /dev/null
  log "stored lambda key"
fi
if [ -n "${TSA_USERNAME:-}" ]; then
  bao kv put -mount=secret onvizit/tsa username="$TSA_USERNAME" password="${TSA_PASSWORD:-}" > /dev/null
  log "stored time-stamp authority credentials"
fi
if [ -n "${GLITCHTIP_API_TOKEN:-}" ]; then
  bao kv put -mount=secret onvizit/glitchtip api_token="$GLITCHTIP_API_TOKEN" > /dev/null
  log "stored glitchtip api token"
fi

bao policy write onvizit-api - <<'HCL'
path "transit/datakey/plaintext/pii-data" { capabilities = ["update"] }
path "transit/encrypt/pii-data" { capabilities = ["update"] }
path "transit/decrypt/pii-data" { capabilities = ["update"] }
path "transit/hmac/pii-data"    { capabilities = ["update"] }
# Keyed withdrawal-code hashes (G6); the key never leaves OpenBao.
path "transit/hmac/withdrawal-codes" { capabilities = ["update"] }
path "transit/sign/doc-signing"   { capabilities = ["update"] }
path "transit/verify/doc-signing" { capabilities = ["update"] }
path "transit/keys/doc-signing"   { capabilities = ["read"] }
# Write-only provider keys from the ops panel (four-eyes); the api never reads a provider key back.
path "secret/data/onvizit/elevenlabs" { capabilities = ["create", "update"] }
path "secret/data/onvizit/llm"        { capabilities = ["create", "update"] }
path "secret/data/onvizit/lambda"     { capabilities = ["create", "update"] }
path "secret/data/onvizit/glitchtip"  { capabilities = ["create", "update"] }
path "secret/metadata/onvizit/elevenlabs" { capabilities = ["read", "update"] }
path "secret/metadata/onvizit/llm"        { capabilities = ["read", "update"] }
path "secret/metadata/onvizit/lambda"     { capabilities = ["read", "update"] }
path "secret/metadata/onvizit/glitchtip"  { capabilities = ["read", "update"] }
# Qualified time-stamp authority credentials, read once at start by exec_with_secrets.py.
path "secret/data/onvizit/tsa" { capabilities = ["read"] }
# Staged keys awaiting the second approver; destroyed on approval or expiry.
path "secret/data/onvizit/pending/*"     { capabilities = ["create", "update", "read"] }
path "secret/metadata/onvizit/pending/*" { capabilities = ["delete"] }
path "auth/token/renew-self"  { capabilities = ["update"] }
path "auth/token/lookup-self" { capabilities = ["read"] }
HCL

bao policy write onvizit-inference - <<'HCL'
path "secret/data/onvizit/elevenlabs" { capabilities = ["read"] }
path "secret/data/onvizit/llm"        { capabilities = ["read"] }
path "secret/data/onvizit/lambda"     { capabilities = ["read"] }
path "auth/token/renew-self"  { capabilities = ["update"] }
path "auth/token/lookup-self" { capabilities = ["read"] }
HCL

bao policy write onvizit-metrics - <<'HCL'
path "secret/data/onvizit/glitchtip" { capabilities = ["read"] }
path "auth/token/renew-self"  { capabilities = ["update"] }
path "auth/token/lookup-self" { capabilities = ["read"] }
HCL

issue_token api
issue_token inference
if [ -d /tokens/metrics ]; then
  issue_token metrics
fi

log "done (mode=$mode)"
