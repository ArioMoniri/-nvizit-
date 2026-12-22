#!/usr/bin/env bash
# Fallback for a kiosk that cannot reach the pod's booth port on the hospital network: keeps an SSH
# local forward to the booth up (reconnecting with backoff) and optionally opens the booth full screen.
# The kiosk then uses https://localhost:8443 (the kit certificate names localhost). See
# docs/handoff/kiosk-access.md for the restricted key this script expects.
set -euo pipefail

usage() {
  cat <<'USAGE'
kiosk-tunnel.sh --host USER@POD [--key FILE] [--ssh-port N] [--admin] [--open] [--max-tries N]
  --host USER@POD   the account and address the kiosk's restricted key may forward through
  --key FILE        the kiosk's private key (default ~/.ssh/onvizit_kiosk)
  --ssh-port N      the pod's SSH port (default 22)
  --admin           also forward the admin panel (127.0.0.1:8444); only on the owner's or IT device
  --open            open https://localhost:8443 in Chrome kiosk mode once the tunnel is up
  --max-tries N     give up after N connection attempts (default 0: never)
USAGE
}

need() { [[ $# -ge 2 && -n "$2" ]] || { echo "kiosk-tunnel: $1 needs a value" >&2; exit 2; }; }
HOST="" KEY="$HOME/.ssh/onvizit_kiosk" SSH_PORT=22 ADMIN=0 OPEN=0 MAX_TRIES=0
SSH_BIN=${KIOSK_SSH:-ssh}         # tests put a fake ssh here
SLEEP_BIN=${KIOSK_SLEEP:-sleep}   # and a fake sleep
BACKOFF_MAX=60 STABLE_S=60
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) need "$@"; HOST=$2; shift ;;
    --key) need "$@"; KEY=$2; shift ;;
    --ssh-port) need "$@"; SSH_PORT=$2; shift ;;
    --admin) ADMIN=1 ;;
    --open) OPEN=1 ;;
    --max-tries) need "$@"; MAX_TRIES=$2; shift ;;
    -h | --help) usage; exit 0 ;;
    *) echo "kiosk-tunnel: unknown option $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done
[[ -n "$HOST" ]] || { usage >&2; exit 2; }
[[ "$SSH_PORT" =~ ^[0-9]+$ && "$MAX_TRIES" =~ ^[0-9]+$ ]] || { echo "kiosk-tunnel: ports and counts are numbers" >&2; exit 2; }

args=(-N -i "$KEY" -p "$SSH_PORT"
  -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3
  -o ConnectTimeout=10 -L 127.0.0.1:8443:127.0.0.1:8443)
[[ $ADMIN -eq 1 ]] && args+=(-L 127.0.0.1:8444:127.0.0.1:8444)

open_booth() {
  local url=https://localhost:8443 browser
  for browser in google-chrome chromium chromium-browser; do
    if command -v "$browser" >/dev/null 2>&1; then
      "$browser" --kiosk --autoplay-policy=no-user-gesture-required "$url" >/dev/null 2>&1 &
      return 0
    fi
  done
  if [[ -d "/Applications/Google Chrome.app" ]]; then
    open -na "Google Chrome" --args --kiosk --autoplay-policy=no-user-gesture-required "$url"
  else
    echo "kiosk-tunnel: no Chrome found; open $url yourself" >&2
  fi
}

tries=0 wait_s=1 opened=0
while :; do
  tries=$((tries + 1))
  started=$SECONDS
  if [[ $OPEN -eq 1 && $opened -eq 0 ]]; then
    # The browser retries by itself; give ssh a moment to bind the local port first.
    (sleep 3; open_booth) &
    opened=1
  fi
  status=0
  "$SSH_BIN" "${args[@]}" "$HOST" || status=$?
  if ((SECONDS - started >= STABLE_S)); then wait_s=1; fi # it was up for a while: start the backoff again
  echo "kiosk-tunnel: connection ended (exit $status, attempt $tries); retrying in ${wait_s}s" >&2
  if ((MAX_TRIES > 0 && tries >= MAX_TRIES)); then
    echo "kiosk-tunnel: giving up after $tries attempts" >&2
    exit 1
  fi
  "$SLEEP_BIN" "$wait_s"
  wait_s=$((wait_s * 2 > BACKOFF_MAX ? BACKOFF_MAX : wait_s * 2))
done
