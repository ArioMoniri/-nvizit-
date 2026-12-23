#!/usr/bin/env bash
# One-time setup of a macOS or Linux kiosk for the booth, with no certificate:
#   1. makes this kiosk's own SSH key (~/.ssh/onvizit_kiosk) unless it has one,
#   2. copies kiosk-tunnel.sh to ~/.onvizit-kiosk,
#   3. starts the tunnel and the booth at every login (launchd on macOS, the desktop's autostart on Linux),
#   4. puts an "Önvizit Kiosk" shortcut on the desktop,
#   5. prints the one line to add on the pod: onvizitctl kiosk add <name> --pubkey '<public key>'.
# Running it again changes nothing but the autostart and the shortcut. See docs/handoff/kiosk-access.md.
set -euo pipefail

usage() {
  cat <<'USAGE'
setup-kiosk.sh --host ACCOUNT@POD [--name NAME] [--ssh-port N] [--port N] [--local-port N]
               [--no-autostart] [--no-shortcut]
  --host ACCOUNT@POD  the account `onvizitctl kiosk add` names and the address you reach the pod's SSH on
  --name NAME         this kiosk's name on the pod: a-z, 0-9 and - (default: from the computer's name)
  --ssh-port N        the pod's SSH port (default 22)
  --port N            the booth's loopback port on the pod (default 8080)
  --local-port N      the port on this computer (default: the same as --port)
  --no-autostart      do not start the tunnel and the booth at login
  --no-shortcut       no desktop shortcut
USAGE
}

need() { [[ $# -ge 2 && -n "$2" ]] || { echo "setup-kiosk: $1 needs a value" >&2; exit 2; }; }
HOST="" NAME="" SSH_PORT=22 PORT=8080 LOCAL_PORT="" AUTOSTART=1 SHORTCUT=1
KEYGEN=${KIOSK_KEYGEN:-ssh-keygen}       # tests put fakes here
LAUNCHCTL=${KIOSK_LAUNCHCTL:-launchctl}
SYSTEM=${KIOSK_OS:-$(uname -s)}
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) need "$@"; HOST=$2; shift ;;
    --name) need "$@"; NAME=$2; shift ;;
    --ssh-port) need "$@"; SSH_PORT=$2; shift ;;
    --port) need "$@"; PORT=$2; shift ;;
    --local-port) need "$@"; LOCAL_PORT=$2; shift ;;
    --no-autostart) AUTOSTART=0 ;;
    --no-shortcut) SHORTCUT=0 ;;
    -h | --help) usage; exit 0 ;;
    *) echo "setup-kiosk: unknown option $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done
LOCAL_PORT=${LOCAL_PORT:-$PORT}
[[ "$HOST" =~ ^[A-Za-z0-9._-]+@[A-Za-z0-9.:-]+$ ]] || { echo "setup-kiosk: --host ACCOUNT@POD is needed" >&2; usage >&2; exit 2; }
for number in "$SSH_PORT" "$PORT" "$LOCAL_PORT"; do
  [[ "$number" =~ ^[0-9]+$ ]] || { echo "setup-kiosk: ports are numbers" >&2; exit 2; }
done
if [[ -z "$NAME" ]]; then
  NAME=$(hostname 2>/dev/null | cut -d. -f1 | tr 'A-Z_' 'a-z-' | tr -cd 'a-z0-9-' | cut -c1-32)
  NAME=${NAME#-} NAME=${NAME%-} NAME=${NAME:-kiosk}
fi
[[ "$NAME" =~ ^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$ ]] || { echo "setup-kiosk: --name: a-z, 0-9 and -, at most 32" >&2; exit 2; }

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DIR="$HOME/.onvizit-kiosk"
KEY="$HOME/.ssh/onvizit_kiosk"
TUNNEL="$DIR/kiosk-tunnel.sh"

mkdir -p "$DIR"
if [[ "$HERE/kiosk-tunnel.sh" != "$TUNNEL" ]]; then cp "$HERE/kiosk-tunnel.sh" "$TUNNEL"; fi
chmod 0755 "$TUNNEL"

if [[ ! -f "$KEY" ]]; then
  mkdir -p "$HOME/.ssh"
  chmod 0700 "$HOME/.ssh"
  "$KEYGEN" -q -t ed25519 -N "" -C "onvizit-kiosk:$NAME" -f "$KEY"
fi
[[ -f "$KEY.pub" ]] || { echo "setup-kiosk: $KEY.pub is missing; delete $KEY and run again" >&2; exit 1; }
PUBLIC=$(head -n 1 "$KEY.pub")

ARGS=(--host "$HOST" --ssh-port "$SSH_PORT" --port "$PORT" --local-port "$LOCAL_PORT" --open)
desktop_exec() { # the command line of a .desktop file: every argument double-quoted
  local out="" arg
  for arg in /bin/bash "$TUNNEL" "${ARGS[@]}"; do out+="\"${arg//\"/\\\"}\" "; done
  printf '%s' "${out% }"
}
desktop_file() { # desktop_file PATH: a launcher of the tunnel and the booth
  cat >"$1" <<EOF
[Desktop Entry]
Type=Application
Name=Önvizit Kiosk
Comment=The booth through the SSH tunnel (http://localhost:$LOCAL_PORT)
Exec=$(desktop_exec)
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
}
xml() { local v=${1//&/&amp;}; v=${v//</&lt;}; printf '%s' "${v//>/&gt;}"; }

autostart=none shortcut=none
if [[ $AUTOSTART -eq 1 ]]; then
  if [[ "$SYSTEM" == Darwin ]]; then
    agent="$HOME/Library/LaunchAgents/tr.onvizit.kiosk-tunnel.plist"
    mkdir -p "$(dirname "$agent")"
    {
      printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
        '<plist version="1.0"><dict>' \
        '  <key>Label</key><string>tr.onvizit.kiosk-tunnel</string>' \
        '  <key>ProgramArguments</key><array>'
      for arg in /bin/bash "$TUNNEL" "${ARGS[@]}"; do printf '    <string>%s</string>\n' "$(xml "$arg")"; done
      printf '%s\n' '  </array>' '  <key>RunAtLoad</key><true/>' '  <key>KeepAlive</key><true/>' \
        "  <key>StandardErrorPath</key><string>$(xml "$DIR/tunnel.log")</string>" '</dict></plist>'
    } >"$agent"
    if command -v "$LAUNCHCTL" >/dev/null 2>&1; then
      "$LAUNCHCTL" unload "$agent" >/dev/null 2>&1 || true
      "$LAUNCHCTL" load -w "$agent"
    fi
    autostart=$agent
  else
    agent="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/onvizit-kiosk.desktop"
    mkdir -p "$(dirname "$agent")"
    desktop_file "$agent"
    autostart=$agent
  fi
fi
if [[ $SHORTCUT -eq 1 ]]; then
  desktop="$HOME/Desktop"
  if command -v xdg-user-dir >/dev/null 2>&1; then desktop=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$desktop"); fi
  mkdir -p "$desktop"
  if [[ "$SYSTEM" == Darwin ]]; then
    shortcut="$desktop/Önvizit Kiosk.command"
    {
      printf '#!/bin/bash\n# Opens the booth (and the tunnel, unless the login agent keeps it up already).\n'
      printf 'exec'
      printf ' %q' /bin/bash "$TUNNEL" "${ARGS[@]}"
      printf '\n'
    } >"$shortcut"
  else
    shortcut="$desktop/onvizit-kiosk.desktop"
    desktop_file "$shortcut"
    if command -v gio >/dev/null 2>&1; then gio set "$shortcut" metadata::trusted true >/dev/null 2>&1 || true; fi
  fi
  chmod 0755 "$shortcut"
fi

cat <<EOF
Önvizit kiosk "$NAME" is set up (no certificate needed).
  Key       : $KEY (stays on this computer)
  Autostart : $autostart
  Shortcut  : $shortcut

Last step: on the pod, logged in as ${HOST%@*} (the account in --host), add this kiosk's key:

  onvizitctl kiosk add $NAME --pubkey '$PUBLIC'

Then log out and in again, or double-click "Önvizit Kiosk": the booth opens at http://localhost:$LOCAL_PORT.
EOF
