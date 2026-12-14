#!/usr/bin/env bash
# Creates .env from .env.example, filling every empty secret with a fresh random value.
# Existing .env values are kept, so re-running only fills gaps. Values are never printed.
#   infra/scripts/gen-env.sh [target-file]
set -euo pipefail
cd "$(dirname "$0")/../.."
target="${1:-.env}"
example=".env.example"

# Variables that must stay empty unless the operator supplies them.
keep_empty='^(ONVIZIT_GIT_SHA|ELEVENLABS_API_KEY|LLM_API_KEY|LLM_PROVIDER|LAMBDA_API_KEY|ONVIZIT_LLM_BASE_URL|ONVIZIT_LLM_MODEL|BOOTH_DEPARTMENTS|OPS_BUILD_INFO_URL|GLITCHTIP_DSN|GLITCHTIP_DSN_API|GLITCHTIP_DSN_METRICS|GLITCHTIP_DSN_INFERENCE|GLITCHTIP_DSN_PATIENT_WEB|GLITCHTIP_DSN_OPS_WEB|GLITCHTIP_ORG|GLITCHTIP_PUBLIC_URL|GLITCHTIP_API_TOKEN|CLOUDFLARE_TUNNEL_TOKEN|ONVIZIT_RESEARCH_VOICE_ID|ONVIZIT_ETHICS_APPROVAL_REF|ONVIZIT_TSA_URL|TSA_USERNAME|TSA_PASSWORD)$'

rand() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "${1:-40}"; }

touch "$target"
chmod 600 "$target"

current() { grep -E "^$1=" "$target" | tail -n1 | cut -d= -f2- || true; }

while IFS= read -r line; do
  [[ "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]] || continue
  key="${BASH_REMATCH[1]}"; default="${BASH_REMATCH[2]}"
  if grep -qE "^${key}=" "$target"; then
    [[ -n "$(current "$key")" ]] && continue
    sed -i "/^${key}=/d" "$target"
  fi
  value="$default"
  if [[ -z "$value" && ! "$key" =~ $keep_empty ]]; then
    case "$key" in
      UNLEASH_ADMIN_TOKEN)   value="*:*.$(rand 48)" ;;
      UNLEASH_BACKEND_TOKEN) value="default:development.$(rand 48)" ;;
      GLITCHTIP_SECRET_KEY)  value="$(rand 64)" ;;
      *)                     value="$(rand 40)" ;;
    esac
  fi
  printf '%s=%s\n' "$key" "$value" >> "$target"
done < "$example"

echo "gen-env: wrote $target ($(grep -c '=' "$target") variables)"
