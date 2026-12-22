#!/usr/bin/env bash
# The kiosk's way to the booth, with no certificate: an SSH local forward from this computer's
# 127.0.0.1:8080 to the pod's 127.0.0.1:8080 (the booth's plain-HTTP loopback listener), kept up with
# reconnects and backoff, and the booth opened full screen at http://localhost:8080. Browsers treat
# http://localhost as a secure context, so the microphone works; SSH encrypts the way to the pod.
# setup-kiosk.sh installs this script, its key and its autostart. See docs/handoff/kiosk-access.md.
set -euo pipefail

usage() {
  cat <<'USAGE'
kiosk-tunnel.sh --host USER@POD [--key FILE] [--ssh-port N] [--port N] [--local-port N] [--open]
                [--profile DIR] [--max-tries N]
  --host USER@POD   the pod account and address the kiosk's restricted key logs in to
  --key FILE        the kiosk's private key (default ~/.ssh/onvizit_kiosk)
  --ssh-port N      the pod's SSH port (default 22)
  --port N          the booth's loopback port on the pod (default 8080)
  --local-port N    the port on this computer (default: the same as --port)
  --open            open http://localhost:<local port> in Chrome or Edge kiosk mode once the tunnel is
                    up; when another copy already keeps the tunnel up, only open it and exit
  --profile DIR     the browser profile of the kiosk (default ~/.onvizit-kiosk/browser)
  --max-tries N     give up after N connection attempts (default 0: never)
USAGE
}

need() { [[ $# -ge 2 && -n "$2" ]] || { echo "kiosk-tunnel: $1 needs a value" >&2; exit 2; }; }
HOST="" KEY="$HOME/.ssh/onvizit_kiosk" SSH_PORT=22 PORT=8080 LOCAL_PORT="" OPEN=0 MAX_TRIES=0
PROFILE="$HOME/.onvizit-kiosk/browser"
SSH_BIN=${KIOSK_SSH:-ssh}         # tests put a fake ssh here
SLEEP_BIN=${KIOSK_SLEEP:-sleep}   # and a fake sleep
BACKOFF_MAX=60 STABLE_S=60
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) need "$@"; HOST=$2; shift ;;
    --key) need "$@"; KEY=$2; shift ;;
    --ssh-port) need "$@"; SSH_PORT=$2; shift ;;
    --port) need "$@"; PORT=$2; shift ;;
    --local-port) need "$@"; LOCAL_PORT=$2; shift ;;
    --open) OPEN=1 ;;
    --profile) need "$@"; PROFILE=$2; shift ;;
    --max-tries) need "$@"; MAX_TRIES=$2; shift ;;
    -h | --help) usage; exit 0 ;;
    *) echo "kiosk-tunnel: unknown option $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done
LOCAL_PORT=${LOCAL_PORT:-$PORT}
[[ -n "$HOST" ]] || { usage >&2; exit 2; }
for number in "$SSH_PORT" "$PORT" "$LOCAL_PORT" "$MAX_TRIES"; do
  [[ "$number" =~ ^[0-9]+$ ]] || { echo "kiosk-tunnel: ports and counts are numbers" >&2; exit 2; }
done
URL="http://localhost:$LOCAL_PORT"

# accept-new: the pod's host key is learnt at the first connection (into a file of the kiosk's own) and
# checked at every later one; a changed key stops the tunnel.
args=(-N -i "$KEY" -p "$SSH_PORT"
  -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3
  -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new
  -o "UserKnownHostsFile=\"$HOME/.ssh/onvizit_known_hosts\""
  -L "127.0.0.1:$LOCAL_PORT:127.0.0.1:$PORT")

# --use-fake-ui-for-media-stream answers the microphone prompt: this profile only ever opens the booth.
BROWSER_FLAGS=(--kiosk --no-first-run --no-default-browser-check --autoplay-policy=no-user-gesture-required
  --use-fake-ui-for-media-stream --disable-session-crashed-bubble --disable-features=Translate
  "--user-data-dir=$PROFILE")

open_booth() {
  local browser app
  for browser in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge microsoft-edge-stable; do
    if command -v "$browser" >/dev/null 2>&1; then
      "$browser" "${BROWSER_FLAGS[@]}" "$URL" >/dev/null 2>&1 &
      return 0
    fi
  done
  for app in "Google Chrome" "Microsoft Edge"; do
    if [[ -d "/Applications/$app.app" ]]; then
      open -na "$app" --args "${BROWSER_FLAGS[@]}" "$URL"
      return 0
    fi
  done
  echo "kiosk-tunnel: no Chrome or Edge found; open $URL yourself" >&2
}

tunnel_up() { (exec 3<>"/dev/tcp/127.0.0.1/$LOCAL_PORT") 2>/dev/null; }

if [[ $OPEN -eq 1 ]] && tunnel_up; then
  open_booth # another copy (the autostart) keeps the tunnel: the desktop shortcut only shows the booth
  exit 0
fi

poller=""
if [[ $OPEN -eq 1 ]]; then
  # The browser opens once the forward answers, not before: no error page on the kiosk.
  (until tunnel_up; do sleep 2; done; open_booth) &
  poller=$!
  trap '[[ -n "$poller" ]] && kill "$poller" 2>/dev/null || true' EXIT
fi

tries=0 wait_s=1
while :; do
  tries=$((tries + 1))
  started=$SECONDS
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
