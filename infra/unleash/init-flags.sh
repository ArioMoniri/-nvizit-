#!/bin/sh
# Creates the server-side feature flags in the default project. Idempotent: an existing flag
# (HTTP 409) is left untouched, so operator changes made in Unleash survive restarts.
# New flags start disabled in every environment.
#
#   research_enabled  research consent step (P10 research screen). Must stay off until the
#                     ethics approval is recorded.
#   voice_mode        voice input/output on the booth; typed mode is always available.
#   ranker_enabled    model-ranked question order; off = static pack order.
set -eu
: "${UNLEASH_URL:?}" "${UNLEASH_ADMIN_TOKEN:?}"

create_flag() {
  name="$1"; desc="$2"
  body=$(printf '{"name":"%s","type":"kill-switch","description":"%s","impressionData":false}' "$name" "$desc")
  if wget -q -O /dev/null \
      --header "Authorization: $UNLEASH_ADMIN_TOKEN" \
      --header "Content-Type: application/json" \
      --post-data "$body" \
      "$UNLEASH_URL/api/admin/projects/default/features" 2>/tmp/err; then
    echo "unleash-init: created $name"
  elif grep -q "409" /tmp/err; then
    echo "unleash-init: $name exists"
  else
    cat /tmp/err; exit 1
  fi
}

create_flag research_enabled "Research consent step. Off until ethics approval is recorded."
create_flag voice_mode "Voice input and spoken prompts on the booth."
create_flag ranker_enabled "Model-ranked question order; off uses static pack order."
