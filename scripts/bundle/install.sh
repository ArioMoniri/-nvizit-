#!/usr/bin/env bash
# Önvizit installer: moves the whole product onto one Linux x86-64 machine, with the operator's
# PostgreSQL or the one the bundle carries (--local-db).
#
#   ./install.sh                          install, asking for what it needs (database, first admin)
#   ./install.sh --local-db -y            install with the bundled PostgreSQL, no questions
#   ./install.sh --upgrade                switch to the version in this bundle (keeps the previous one)
#   ./install.sh --rollback               switch back to the previous version
#   ./install.sh --upgrade --remove-kit   ... and, once it is healthy, delete the kit files it came from
#   ./install.sh --media FILE             add or refresh the voices and videos (a media pack); also with --upgrade
#   ./install.sh --uninstall              stop and remove the programs; keys, settings and data stay
#   ./install.sh --uninstall --purge-data      also delete the bundled database's data
#   ./install.sh --uninstall --purge --purge   also delete keys, secrets, recordings, backups and data
#
# Run it as root: logged in as root (a container with no sudo) as it is, otherwise with sudo in front.
# Nothing in it calls sudo.
#
# Run it again with the same bundle and nothing changes. Speech, appointment, model and voice/video
# provider addresses and keys are not asked here: they are entered later in the admin panel.
# `./install.sh --help` lists every option; docs/ops/install.md is the operator guide.
# Started as "sh install.sh" (dash on Debian and Ubuntu): run again under bash before any bash-only line.
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
set -Eeuo pipefail
umask 022

BUNDLE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly BUNDLE_DIR
readonly MIN_RAM_MB=2048 GOOD_RAM_MB=8192
readonly EXIT_FAIL=1 EXIT_USAGE=2 EXIT_PREFLIGHT=10 EXIT_BUNDLE=11 EXIT_DATABASE=12 EXIT_HEALTH=13
readonly PROFILE_HOOK=onvizit-boot.sh

MODE=install
PREFIX=""
SERVICE_USER=""
SERVICE_MANAGER=auto
SYSTEMD_DIR=""
BIN_DIR=""
INTERACTIVE=auto
DB_DSN=""
DB_PASSWORD_FILE=""
DB_ADMIN_DSN=""
DB_ADMIN_PASSWORD_FILE=""
DB_NAME=onvizit
DB_USER=onvizit
SCHEME=""
PUBLIC_HOST=""
BOOTH_PORT=""
ADMIN_PORT=""
TLS_CERT=""
TLS_KEY=""
FIRST_ADMIN=""
VERIFY_KEY=""
HOST_PYTHON=""
PURGE=0
PURGE_DATA=0
LOCAL_DB=0
LOCAL_DB_STARTED=""
BOOT_HOOK=auto
BOOT_HOOK_ASKED=""
PROFILE_DIR=""
PUBLIC_BOOTH_URL=""
PUBLIC_ADMIN_URL=""
BIND=""
CRON_RUNNING=""
NO_BACKUP=0
HEALTH_TIMEOUT=240
REQUIRE_EXTERNAL=0
MEDIA_PACK=""
MEDIA_CHANGED=0
REMOVE_KIT=0
ROLLBACK_TO=""
LOG=""

usage() {
  cat <<'EOF'
Usage: install.sh [MODE] [OPTIONS]

Modes (default: install, or re-run an installed version with no change):
  --upgrade                 install this bundle's version next to the running one and switch to it;
                            once it is healthy, releases older than the previous one are removed
                            (`onvizitctl release prune`)
  --rollback [--to VERSION] switch back to the previous version (or another installed one)
  --uninstall [--purge-data] [--purge --purge]
                            stop and remove the programs; --purge-data also the bundled database's data,
                            --purge twice also keys, secrets, recordings and backups

Where and as whom:
  --prefix DIR              install folder (root: /opt/onvizit, otherwise ~/onvizit)
  --service-user NAME       account the services run as (root: onvizit, created if missing)
  --service-manager M       auto | systemd | none   (none: the built-in supervisor, `onvizitctl run`)
  --systemd-dir DIR         where unit files go (default /etc/systemd/system)
  --bin-dir DIR             where the `onvizitctl` command is linked (root: /usr/local/bin)
  --python PATH             Python 3.12 to use when the bundle carries no runtime
  --boot-hook cron|profile|none
                            without systemd: how the pod starts when the machine (container) starts.
                            cron: an `@reboot PREFIX/bin/onvizitctl boot` line in the crontab of the account
                            running install.sh (default when there is no systemd and a cron daemon runs);
                            profile: /etc/profile.d/onvizit-boot.sh, which runs `boot` at the first root
                            login after a start (for a container where only sshd runs); none: nothing
  --profile-dir DIR         where --boot-hook profile writes onvizit-boot.sh (default /etc/profile.d)

Database (the operator's PostgreSQL, or the one in the bundle):
  --local-db                                   the bundled PostgreSQL 16: created under PREFIX/var/pgdata,
                                               run by onvizitctl as the service account on 127.0.0.1 only,
                                               passwords generated into PREFIX/etc (asked as choice 3)
  --db-dsn postgresql://LOGIN@HOST:PORT/DB     an existing database and login (no password in it)
  --db-password-file FILE                      that login's password (one line)
  --db-admin-dsn postgresql://ADMIN@HOST:PORT/postgres
                                               create the login and the database with this administrator
  --db-admin-password-file FILE                the administrator's password (one line)
  --db-name NAME, --db-user NAME               names used with --db-admin-dsn (default onvizit)
  --no-backup                                  upgrade without a database dump first

Access (the installer picks free ports and prints the links):
  --scheme https|http       default https with a certificate made here
  --public-host ADDRESS     the address shown in the links (default: every interface address)
  --public-booth-url URL    the booth's address as seen from outside, as https://<address>:<port>, when the
                            platform maps the booth port to another address or port (a container); shown
                            in the links and kept in etc/onvizit.toml; the panel still listens inside
  --public-admin-url URL    the same for the admin panel. An address here or in --public-booth-url is
                            also put in the certificate, so a kiosk reaching the pod by IP and port gets
                            a trusted page (trust etc/tls/ca.crt once on the kiosk)
  --bind ADDRESS            the panels' listen address: 0.0.0.0 (every interface, the default) or one
                            IPv4 address of this machine
  --booth-port N, --admin-port N   force these ports
  --tls-cert FILE --tls-key FILE   use the hospital's certificate instead of a generated one

Other:
  --first-admin NAME        work alias of the first admin account (interactive runs only)
  --verify-key FILE         public key to check the bundle's signature (SHA256SUMS.sig)
  --media FILE              voices and lip-synced videos from a media pack (onvizit-media-*.tar, made with
                            scripts/bundle/media_pack.sh): every hash checked, the same pack again changes nothing
  --health-timeout SECONDS  how long to wait for the services (default 240)
  --remove-kit              after a healthy install or upgrade, delete the .run file, the media pack, their
                            .sha256 files and an onvizit-kit-<v> folder and .tar they came in (never
                            anything under the prefix); a failed run deletes nothing
  --require-external        also wait on the hospital's outside services (model, speech to text, text to
                            speech, appointments): one that does not answer then blocks the switch and causes
                            a rollback. Off by default: they are reported in a WARNING block, never waited on
  --non-interactive, -y     never prompt; fail when something is missing
  --help
EOF
}

# ── output ──────────────────────────────────────────────────────────────────────────────────────────

log_line() { if [[ -n "$LOG" ]]; then printf '%s\n' "$*" >>"$LOG"; fi; }
say() { printf '%s\n' "$*"; log_line "$*"; }
step() { say "==> $*"; }
warn() { printf 'warning: %s\n' "$*" >&2; log_line "warning: $*"; }
die() {
  local code=$1
  shift
  printf 'install.sh: %s\n' "$*" >&2
  log_line "error: $*"
  exit "$code"
}

# Runs a command with its output in the log only; on failure the end of the log is shown.
logged() {
  if ! "$@" >>"$LOG" 2>&1; then
    printf -- '--- last lines of %s ---\n' "$LOG" >&2
    tail -n 25 "$LOG" >&2
    return 1
  fi
}

ask() { # ask VAR "question" "default" (VAR must not be named _reply)
  local _reply
  printf '%s [%s]: ' "$2" "$3" >/dev/tty
  IFS= read -r _reply </dev/tty || _reply=""
  printf -v "$1" '%s' "${_reply:-$3}"
}

ask_secret() { # ask_secret VAR "question": never echoed, never logged
  local _reply _saved
  # Echo goes off before the question shows, so an answer typed ahead is not echoed either.
  _saved=$(stty -g </dev/tty 2>/dev/null) || _saved=""
  stty -echo </dev/tty 2>/dev/null || true
  printf '%s: ' "$2" >/dev/tty
  IFS= read -rs _reply </dev/tty || _reply=""
  if [[ -n "$_saved" ]]; then stty "$_saved" </dev/tty 2>/dev/null || true; fi
  printf '\n' >/dev/tty
  printf -v "$1" '%s' "$_reply"
}

# ── arguments ───────────────────────────────────────────────────────────────────────────────────────

need_value() { [[ $# -ge 2 && -n "$2" ]] || die "$EXIT_USAGE" "$1 needs a value"; }

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --upgrade) MODE=upgrade ;;
      --rollback) MODE=rollback ;;
      --to) need_value "$@"; ROLLBACK_TO="$2"; shift ;;
      --remove-kit) REMOVE_KIT=1 ;;
      --uninstall) MODE=uninstall ;;
      --purge) PURGE=$((PURGE + 1)) ;;
      --purge-data) PURGE_DATA=1 ;;
      --local-db) LOCAL_DB=1 ;;
      --boot-hook) need_value "$@"; BOOT_HOOK="$2"; BOOT_HOOK_ASKED="$2"; shift ;;
      --profile-dir) need_value "$@"; PROFILE_DIR="$2"; shift ;;
      --public-booth-url) need_value "$@"; PUBLIC_BOOTH_URL="$2"; shift ;;
      --public-admin-url) need_value "$@"; PUBLIC_ADMIN_URL="$2"; shift ;;
      --bind) need_value "$@"; BIND="$2"; shift ;;
      --no-backup) NO_BACKUP=1 ;;
      --require-external) REQUIRE_EXTERNAL=1 ;;
      --non-interactive | -y) INTERACTIVE=0 ;;
      --help | -h) usage; exit 0 ;;
      --prefix) need_value "$@"; PREFIX="$2"; shift ;;
      --service-user) need_value "$@"; SERVICE_USER="$2"; shift ;;
      --service-manager) need_value "$@"; SERVICE_MANAGER="$2"; shift ;;
      --systemd-dir) need_value "$@"; SYSTEMD_DIR="$2"; shift ;;
      --bin-dir) need_value "$@"; BIN_DIR="$2"; shift ;;
      --python) need_value "$@"; HOST_PYTHON="$2"; shift ;;
      --db-dsn) need_value "$@"; DB_DSN="$2"; shift ;;
      --db-password-file) need_value "$@"; DB_PASSWORD_FILE="$2"; shift ;;
      --db-admin-dsn) need_value "$@"; DB_ADMIN_DSN="$2"; shift ;;
      --db-admin-password-file) need_value "$@"; DB_ADMIN_PASSWORD_FILE="$2"; shift ;;
      --db-name) need_value "$@"; DB_NAME="$2"; shift ;;
      --db-user) need_value "$@"; DB_USER="$2"; shift ;;
      --scheme) need_value "$@"; SCHEME="$2"; shift ;;
      --public-host) need_value "$@"; PUBLIC_HOST="$2"; shift ;;
      --booth-port) need_value "$@"; BOOTH_PORT="$2"; shift ;;
      --admin-port) need_value "$@"; ADMIN_PORT="$2"; shift ;;
      --tls-cert) need_value "$@"; TLS_CERT="$2"; shift ;;
      --tls-key) need_value "$@"; TLS_KEY="$2"; shift ;;
      --first-admin) need_value "$@"; FIRST_ADMIN="$2"; shift ;;
      --verify-key) need_value "$@"; VERIFY_KEY="$2"; shift ;;
      --health-timeout) need_value "$@"; HEALTH_TIMEOUT="$2"; shift ;;
      --media) need_value "$@"; MEDIA_PACK="$2"; shift ;;
      *) die "$EXIT_USAGE" "unknown option $1 (see --help)" ;;
    esac
    shift
  done
  case "$SERVICE_MANAGER" in auto | systemd | none) ;; *) die "$EXIT_USAGE" "--service-manager: auto, systemd or none" ;; esac
  case "$SCHEME" in "" | https | http) ;; *) die "$EXIT_USAGE" "--scheme: https or http" ;; esac
  case "$BOOT_HOOK" in auto | cron | profile | none) ;; *) die "$EXIT_USAGE" "--boot-hook: cron, profile or none" ;; esac
  [[ -z "$PROFILE_DIR" || "$PROFILE_DIR" == /* ]] || die "$EXIT_USAGE" "--profile-dir must be an absolute path"
  for url in "$PUBLIC_BOOTH_URL" "$PUBLIC_ADMIN_URL"; do
    [[ -z "$url" || "$url" =~ ^https?://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]{1,5})?/?$ ]] ||
      die "$EXIT_USAGE" "a public URL looks like https://<address>:<port> (an address or host name, an optional port, no path): $url"
  done
  if [[ $LOCAL_DB -eq 1 && -n "$DB_DSN$DB_ADMIN_DSN" ]]; then
    die "$EXIT_USAGE" "--local-db and --db-dsn/--db-admin-dsn exclude each other"
  fi
  [[ -z "$BIND" || "$BIND" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || die "$EXIT_USAGE" "--bind: 0.0.0.0 or one IPv4 address"
  for port in "$BOOTH_PORT" "$ADMIN_PORT"; do
    [[ -z "$port" || "$port" =~ ^[0-9]+$ ]] || die "$EXIT_USAGE" "a port is a number"
  done
  [[ "$HEALTH_TIMEOUT" =~ ^[0-9]+$ ]] || die "$EXIT_USAGE" "--health-timeout is a number of seconds"
  [[ -z "$MEDIA_PACK" || -f "$MEDIA_PACK" && -r "$MEDIA_PACK" ]] || die "$EXIT_USAGE" "--media: $MEDIA_PACK is not a readable file"
  [[ -z "$MEDIA_PACK" || "$MODE" == install || "$MODE" == upgrade ]] || die "$EXIT_USAGE" "--media goes with an install or --upgrade"
  [[ $REMOVE_KIT -eq 0 || "$MODE" == install || "$MODE" == upgrade ]] || die "$EXIT_USAGE" "--remove-kit goes with an install or --upgrade"
  [[ -z "$ROLLBACK_TO" || "$MODE" == rollback ]] || die "$EXIT_USAGE" "--to goes with --rollback"
  [[ -z "$ROLLBACK_TO" || "$ROLLBACK_TO" =~ ^[A-Za-z0-9._+-]+$ ]] || die "$EXIT_USAGE" "--to: a version (letters, digits, . _ + -)"
  [[ -z "$TLS_CERT" && -z "$TLS_KEY" ]] || [[ -f "$TLS_CERT" && -f "$TLS_KEY" ]] ||
    die "$EXIT_USAGE" "--tls-cert and --tls-key go together and must both be readable files"
  for dsn in "$DB_DSN" "$DB_ADMIN_DSN"; do
    [[ -z "$dsn" || "$dsn" =~ ^postgres(ql)?://[^:/@]+@[^/]+/[^/?]+$ ]] ||
      die "$EXIT_USAGE" "a database address looks like postgresql://LOGIN@HOST:PORT/DATABASE, with no password in it"
  done
  if [[ $PURGE -gt 0 || $PURGE_DATA -eq 1 ]] && [[ "$MODE" != uninstall ]]; then
    die "$EXIT_USAGE" "--purge and --purge-data go with --uninstall"
  fi
  if [[ "$MODE" == uninstall && $PURGE -eq 1 ]]; then
    die "$EXIT_USAGE" "--purge deletes the keys, the secrets and every recording: give it twice to confirm"
  fi
}

# ── small helpers ───────────────────────────────────────────────────────────────────────────────────

bundle_value() { # the value of KEY in BUNDLE.env (read, never sourced)
  local file=${2:-$BUNDLE_DIR/BUNDLE.env}
  sed -n "s/^$1=//p" "$file" | head -n 1
}

version_ge() { # version_ge A B: A >= B (dotted numbers)
  [[ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n 1)" == "$2" ]]
}

is_root() { [[ "$(id -u)" -eq 0 ]]; }
# A command as shown to the operator: as it is for root (a container may have no sudo), else after sudo.
as_root_hint() { if is_root; then printf '%s' "$1"; else printf 'sudo %s' "$1"; fi; }

# True when a cron daemon runs now: an @reboot line fires only if one runs when the machine starts.
cron_daemon_running() {
  if [[ -z "$CRON_RUNNING" ]]; then
    CRON_RUNNING=0
    local comm name
    for comm in "${ONVIZIT_PROC_ROOT:-/proc}"/[0-9]*/comm; do
      { IFS= read -r name <"$comm"; } 2>/dev/null || continue
      case "$name" in cron | crond | cronie | fcron | dcron) CRON_RUNNING=1 && break ;; esac
    done
  fi
  [[ "$CRON_RUNNING" == 1 ]]
}

readonly SAFE_PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
as_svc() { # run as the service user, with a clean environment and a fixed home inside the prefix
  # Nothing of the operator's shell (proxies, certificate files, tokens) reaches the services.
  local clean=(env -i "PATH=$SAFE_PATH" "HOME=$PREFIX/var" "LANG=C.UTF-8")
  if [[ -n "${TZ:-}" ]]; then clean+=("TZ=$TZ"); fi
  if is_root && [[ "$SERVICE_USER" != "$(id -un)" ]]; then
    runuser -u "$SERVICE_USER" -- "${clean[@]}" "$@"
  else
    "${clean[@]}" "$@"
  fi
}

ctl() { as_svc "$PREFIX/current/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" "$@"; }
ctl_of() { # ctl_of RELEASE ...: the onvizitctl of one release
  local release=$1
  shift
  as_svc "$PREFIX/$release/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" "$@"
}
helper() { # helper RELEASE COMMAND ...
  local release=$1
  shift
  as_svc "$PREFIX/$release/venv/bin/python" -I "$PREFIX/$release/installer/install_helper.py" "$@"
}

installed_version() { if [[ -L "$PREFIX/current" ]]; then basename "$(readlink "$PREFIX/current")"; fi; }
previous_version() { if [[ -L "$PREFIX/previous" ]]; then basename "$(readlink "$PREFIX/previous")"; fi; }

switch_link() { # switch_link NAME TARGET: atomic replacement of a symlink
  ln -sfn "$2" "$PREFIX/.$1.new"
  mv -Tf "$PREFIX/.$1.new" "$PREFIX/$1"
}

# The inner script expands its own $1/$2 (passed as arguments), so single quotes are intended.
# shellcheck disable=SC2016
tcp_open() { timeout 5 bash -c 'exec 3<>"/dev/tcp/$1/$2"' _ "$1" "$2" 2>/dev/null; }

free_db_port() { # the first port from 5433 on that nothing answers on 127.0.0.1 (no `ss` needed)
  local port=5433
  while tcp_open 127.0.0.1 "$port"; do port=$((port + 1)); done
  printf '%s\n' "$port"
}

dsn_host_port() { # prints "HOST PORT" of a postgresql:// address
  local rest=${1#*@}
  rest=${rest%%/*}
  local host=${rest%:*} port=5432
  [[ "$rest" == *:* ]] && port=${rest##*:}
  host=${host#[}
  host=${host%]}
  printf '%s %s\n' "$host" "$port"
}

# ── 1. the bundle ───────────────────────────────────────────────────────────────────────────────────

VERSION=""
verify_bundle() {
  step "Checking the bundle"
  [[ -f "$BUNDLE_DIR/BUNDLE.env" && -f "$BUNDLE_DIR/SHA256SUMS" ]] ||
    die "$EXIT_BUNDLE" "BUNDLE.env or SHA256SUMS is missing: run install.sh from an extracted bundle"
  VERSION=$(bundle_value VERSION)
  [[ "$VERSION" =~ ^[A-Za-z0-9._+-]+$ ]] || die "$EXIT_BUNDLE" "BUNDLE.env names no usable version"
  local skip='^$'
  # Run from an installed release (for --rollback): its wheels were removed after the install.
  [[ -f "$BUNDLE_DIR/.complete" ]] && skip='  wheels/'
  if ! (cd "$BUNDLE_DIR" && grep -v -E "$skip" SHA256SUMS | sha256sum --check --strict --quiet -) >>"${LOG:-/dev/null}" 2>&1; then
    die "$EXIT_BUNDLE" "a file of the bundle does not match SHA256SUMS: the copy is damaged or was changed"
  fi
  if [[ -n "$VERIFY_KEY" ]]; then
    [[ -f "$BUNDLE_DIR/SHA256SUMS.sig" ]] || die "$EXIT_BUNDLE" "--verify-key given, but the bundle is not signed"
    openssl dgst -sha256 -verify "$VERIFY_KEY" -signature "$BUNDLE_DIR/SHA256SUMS.sig" \
      "$BUNDLE_DIR/SHA256SUMS" >/dev/null 2>&1 || die "$EXIT_BUNDLE" "the bundle's signature does not verify"
    say "    signature: verified"
  elif [[ -f "$BUNDLE_DIR/SHA256SUMS.sig" ]]; then
    say "    signature: present, not checked (give --verify-key PUBLIC_KEY to check it)"
  fi
  say "    Önvizit $VERSION: every file matches SHA256SUMS"
  media_pairing
}

bundle_manifest_sha() { # bundle_manifest_sha DIR: the clip manifest sha256 a release was built from (BUNDLE.json, as onvizitctl reads it)
  sed -n 's/.*"clip_manifest_sha256": *"\([0-9a-f]\{64\}\)".*/\1/p' "$1/BUNDLE.json" 2>/dev/null | head -n 1 || true
}

media_pack_hint() { # media_pack_hint SHA: the pack this kit pairs with and how to fetch it
  printf 'this kit expects media pack onvizit-media-%s.tar; download it with scripts/ops/move-kit.sh --media %s' \
    "${1:0:12}" "${1:0:12}"
}

media_pairing() { # warn before anything changes when --media names a pack made for another clip manifest
  [[ -n "$MEDIA_PACK" ]] || return 0
  local want have
  want=$(bundle_manifest_sha "$BUNDLE_DIR")
  # Only the pack's MEDIA.json is read here; every hash in the pack is checked at the import.
  have=$({ tar -xOf "$MEDIA_PACK" --wildcards '*/MEDIA.json' 2>/dev/null || true; } |
    sed -n 's/.*"clip_manifest_sha256": *"\([0-9a-f]\{64\}\)".*/\1/p' | head -n 1)
  [[ "$want" =~ ^[0-9a-f]{64}$ && -n "$have" && "$have" != "$want" ]] || return 0
  warn "the media pack $(basename "$MEDIA_PACK") is for clip manifest ${have:0:12}, this kit's clip manifest is ${want:0:12}, so the pack will be refused; $(media_pack_hint "$want")"
}

# ── 2. defaults and the existing installation ───────────────────────────────────────────────────────

state_value() { # state_value KEY: what the last run recorded in var/install-state
  [[ -f "$PREFIX/var/install-state" ]] || return 0
  sed -n "s#^$1=\(.*\)\$#\1#p" "$PREFIX/var/install-state" | head -n 1
}

settle_defaults() {
  if [[ -z "$PREFIX" ]]; then
    if is_root; then PREFIX=/opt/onvizit; else PREFIX=$HOME/onvizit; fi
  fi
  PREFIX=${PREFIX%/}
  # An installed pod keeps its service account and folders (what the last run recorded), so that a later
  # --rollback or `onvizitctl release rollback` needs no options.
  if is_root; then SERVICE_USER=${SERVICE_USER:-$(state_value service_user)}; fi
  SYSTEMD_DIR=${SYSTEMD_DIR:-$(state_value systemd_dir)}
  SYSTEMD_DIR=${SYSTEMD_DIR:-/etc/systemd/system}
  BIN_DIR=${BIN_DIR:-$(state_value bin_dir)}
  if is_root; then
    PREFIX=${PREFIX:-/opt/onvizit}
    SERVICE_USER=${SERVICE_USER:-onvizit}
    BIN_DIR=${BIN_DIR:-/usr/local/bin}
  else
    PREFIX=${PREFIX:-$HOME/onvizit}
    [[ -z "$SERVICE_USER" || "$SERVICE_USER" == "$(id -un)" ]] ||
      die "$EXIT_USAGE" "--service-user needs root; without root the services run as $(id -un)"
    SERVICE_USER=$(id -un)
  fi
  [[ "$PREFIX" == /* ]] || die "$EXIT_USAGE" "--prefix must be an absolute path"
  PREFIX=${PREFIX%/}
  if [[ "$SERVICE_MANAGER" == auto && -f "$PREFIX/etc/onvizit.toml" ]]; then # an installed pod keeps its manager
    SERVICE_MANAGER=$(sed -n 's/^service_manager = "\(systemd\|none\)".*/\1/p' "$PREFIX/etc/onvizit.toml" | head -n 1)
    SERVICE_MANAGER=${SERVICE_MANAGER:-auto}
  fi
  if [[ "$SERVICE_MANAGER" == auto ]]; then
    if is_root && [[ -d /run/systemd/system ]] && command -v systemctl >/dev/null; then
      SERVICE_MANAGER=systemd
    else
      SERVICE_MANAGER=none
    fi
  fi
  if [[ "$SERVICE_MANAGER" == systemd ]] && ! is_root; then
    die "$EXIT_USAGE" "--service-manager systemd needs root; without root use --service-manager none"
  fi
  # An installed pod with the bundled database keeps it; one with the operator's keeps that.
  if [[ -f "$PREFIX/etc/onvizit.toml" ]] && grep -qx 'bundled = true' "$PREFIX/etc/onvizit.toml"; then LOCAL_DB=1; fi
  if [[ "$BOOT_HOOK" == auto && -f "$PREFIX/var/install-state" ]]; then
    BOOT_HOOK=$(sed -n 's/^boot_hook=\(cron\|profile\|none\)$/\1/p' "$PREFIX/var/install-state" | head -n 1)
    BOOT_HOOK=${BOOT_HOOK:-auto}
  fi
  if [[ -z "$PROFILE_DIR" && -f "$PREFIX/var/install-state" ]]; then
    PROFILE_DIR=$(sed -n 's#^profile_dir=\(/.*\)$#\1#p' "$PREFIX/var/install-state" | head -n 1)
  fi
  PROFILE_DIR=${PROFILE_DIR:-/etc/profile.d}
  if [[ "$BOOT_HOOK" == auto ]]; then
    # An @reboot line helps only where a cron daemon runs: without one it never fires, so none is
    # installed and the summary says so (boot_hook_warning).
    if [[ "$SERVICE_MANAGER" == none ]] && command -v crontab >/dev/null && cron_daemon_running; then
      BOOT_HOOK=cron
    else
      BOOT_HOOK=none
    fi
  fi
  if [[ "$BOOT_HOOK" != none && "$SERVICE_MANAGER" == systemd ]]; then
    die "$EXIT_USAGE" "--boot-hook $BOOT_HOOK is for a machine without systemd; systemd starts the pod itself"
  fi
  if [[ "$BOOT_HOOK_ASKED" == cron ]] && ! command -v crontab >/dev/null; then
    die "$EXIT_USAGE" "--boot-hook cron: this machine has no crontab command (--boot-hook profile is the fallback)"
  fi
  if [[ "$BOOT_HOOK" == profile && ! -w "$PROFILE_DIR" ]] && ! is_root; then
    die "$EXIT_USAGE" "--boot-hook profile writes $PROFILE_DIR/onvizit-boot.sh: run as root"
  fi
  if [[ "$INTERACTIVE" == auto ]]; then
    if [[ -t 0 && -t 1 ]] && { : </dev/tty; } 2>/dev/null; then INTERACTIVE=1; else INTERACTIVE=0; fi
  fi
  LOG=$(mktemp "${TMPDIR:-/tmp}/onvizit-install.XXXXXX")
  log_line "install.sh $MODE $(date -u +%Y-%m-%dT%H:%M:%SZ)"
}

# ── 3. preflight: report everything, refuse before any change ────────────────────────────────────────

PREFLIGHT_FAIL=0
refuse() { say "    REFUSED  $*"; PREFLIGHT_FAIL=1; }
report() { say "    ok       $*"; }
note() { say "    note     $*"; }

free_kb() { # free space where PATH is or would be created
  local path=$1
  while [[ ! -e "$path" ]]; do path=$(dirname "$path"); done
  df -Pk "$path" | awk 'NR==2 {print $4}'
}

preflight() {
  step "Preflight (nothing is changed yet)"
  local arch
  arch=$(uname -m)
  if [[ "$(uname -s)" == Linux && "$arch" == x86_64 ]]; then report "Linux x86-64"; else refuse "this bundle is for Linux x86-64; this machine is $(uname -s) $arch"; fi

  # The C library is not known before the move: it is read here, never assumed.
  local need libc=""
  need=$(bundle_value MIN_GLIBC)
  libc=$(getconf GNU_LIBC_VERSION 2>/dev/null || true)
  if [[ "$libc" =~ ^glibc\ ([0-9]+\.[0-9]+) ]]; then
    libc=${BASH_REMATCH[1]}
    if [[ "$need" == none ]] || version_ge "$libc" "$need"; then
      report "C library glibc $libc (the bundle needs $need or newer)"
    else
      refuse "C library glibc $libc, but the bundle's compiled parts need glibc $need or newer: build the bundle for this machine (scripts/bundle/build_bundle.sh --glibc-ceiling $libc)"
    fi
  elif compgen -G "/lib/ld-musl-*.so.1" >/dev/null; then
    refuse "C library musl: the bundle is built for glibc $need or newer; use a glibc system"
  else
    refuse "C library not detected (getconf GNU_LIBC_VERSION gave nothing); the bundle needs glibc $need"
  fi

  if [[ -x "$BUNDLE_DIR/runtime/bin/python3" ]]; then
    report "Python runtime: carried in the bundle ($(bundle_value PYTHON))"
  else
    HOST_PYTHON=${HOST_PYTHON:-$(command -v python3.12 || true)}
    if [[ -n "$HOST_PYTHON" ]] && "$HOST_PYTHON" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info[:2] != (3, 12))' 2>/dev/null; then
      report "Python runtime: $HOST_PYTHON (the bundle carries none)"
    else
      refuse "the bundle carries no Python runtime and no Python 3.12 with venv was found (--python PATH)"
    fi
  fi

  local mem_kb
  mem_kb=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
  if ((mem_kb / 1024 < MIN_RAM_MB)); then
    refuse "memory $((mem_kb / 1024)) MB; at least $MIN_RAM_MB MB are needed"
  elif ((mem_kb / 1024 < GOOD_RAM_MB)); then
    note "memory $((mem_kb / 1024)) MB: works, $GOOD_RAM_MB MB or more is recommended"
  else
    report "memory $((mem_kb / 1024)) MB"
  fi

  local bundle_kb want_kb have_kb
  bundle_kb=$(du -sk "$BUNDLE_DIR" | awk '{print $1}')
  want_kb=$((bundle_kb * 3 + 1048576))
  have_kb=$(free_kb "$PREFIX")
  if ((have_kb < want_kb)); then
    refuse "disk: $((have_kb / 1024)) MB free for $PREFIX, $((want_kb / 1024)) MB needed"
  else
    report "disk: $((have_kb / 1024)) MB free for $PREFIX ($((want_kb / 1024)) MB needed)"
  fi

  if is_root; then report "running as root; services run as $SERVICE_USER"; else note "not root: services run as $(id -un) under the built-in supervisor"; fi
  if [[ "$SERVICE_MANAGER" == systemd ]]; then report "service manager: systemd"; else note "service manager: none, the built-in supervisor (onvizitctl run) is used"; fi
  if is_root && [[ "$SERVICE_USER" != "$(id -un)" ]] && ! command -v runuser >/dev/null; then
    refuse "runuser (util-linux) is needed to run steps as $SERVICE_USER"
  fi

  for tool in sha256sum awk sed df timeout; do
    command -v "$tool" >/dev/null || refuse "the tool $tool is missing"
  done

  # Ports: the real choice is made later by binding; a port forced here must not be in use already.
  local installed
  installed=$(installed_version)
  for pair in "booth:${BOOTH_PORT:-8443}:$BOOTH_PORT" "admin:${ADMIN_PORT:-8444}:$ADMIN_PORT"; do
    IFS=: read -r name port forced <<<"$pair"
    if tcp_open 127.0.0.1 "$port"; then
      if [[ -n "$forced" && -z "$installed" ]]; then
        refuse "port $port (forced for the $name panel) is in use by another program"
      else
        note "port $port is in use; the $name panel gets the next free one (or keeps it if it is ours)"
      fi
    else
      report "port $port is free for the $name panel"
    fi
  done

  local dsn=${DB_ADMIN_DSN:-$DB_DSN}
  if [[ $LOCAL_DB -eq 1 ]]; then
    if [[ ! -x "$BUNDLE_DIR/postgres/bin/postgres" ]]; then
      refuse "PostgreSQL: --local-db, but this bundle carries none (it was built --without-postgres)"
    elif is_root && [[ "$SERVICE_USER" == root ]]; then
      refuse "PostgreSQL: the bundled database never runs as root; give --service-user (default onvizit)"
    elif [[ -f "$PREFIX/var/pgdata/PG_VERSION" ]]; then
      report "PostgreSQL: bundled $(bundle_value POSTGRES), its data in $PREFIX/var/pgdata is kept"
    else
      report "PostgreSQL: bundled $(bundle_value POSTGRES), will be created (127.0.0.1 only, data in $PREFIX/var/pgdata)"
    fi
  elif [[ -n "$dsn" ]]; then
    read -r db_host db_port <<<"$(dsn_host_port "$dsn")"
    if tcp_open "$db_host" "$db_port"; then report "PostgreSQL answers on the given address (port $db_port); version checked after login"; else refuse "PostgreSQL does not answer at the given address (port $db_port)"; fi
  elif [[ "$MODE" == install && -z "$installed" ]]; then
    note "no database address yet"
  fi

  if command -v nvidia-smi >/dev/null; then
    local gpus mig
    gpus=$(nvidia-smi -L 2>/dev/null | grep -c '^GPU' || true)
    mig=$(nvidia-smi -L 2>/dev/null | grep -c 'MIG' || true)
    note "GPU: $gpus visible, $mig MIG instances (report only; the model server is not ours to start)"
  else
    note "GPU: nvidia-smi not found (report only; the model runs on its own server)"
  fi
  if [[ "$BOOT_HOOK" == cron ]]; then
    note "start at boot: an @reboot line in the crontab of $(id -un) (--boot-hook none to leave it out)"
  elif [[ "$BOOT_HOOK" == profile ]]; then
    note "start at boot: $PROFILE_DIR/$PROFILE_HOOK runs $PREFIX/bin/onvizitctl boot at the first root login after a start"
  elif [[ "$SERVICE_MANAGER" == none ]]; then
    note "start at boot: nothing installed; have the platform run $PREFIX/bin/onvizitctl boot at start (docs/ops/install.md)"
  fi
  boot_hook_warning

  if [[ $PREFLIGHT_FAIL -ne 0 ]]; then die "$EXIT_PREFLIGHT" "preflight refused the machine; nothing was changed"; fi
}

# ── 4. questions (interactive only) ─────────────────────────────────────────────────────────────────

DB_PASSWORD_VALUE=""
DB_ADMIN_PASSWORD_VALUE=""
ask_database() {
  [[ -n "$DB_DSN" || -n "$DB_ADMIN_DSN" || $LOCAL_DB -eq 1 ]] && return 0
  if [[ "$INTERACTIVE" != 1 ]]; then
    die "$EXIT_USAGE" "no database given: --db-dsn with --db-password-file, --db-admin-dsn to create one, or --local-db"
  fi
  local how host port admin default=2
  # No PostgreSQL on this machine: the bundled one is the likely choice.
  tcp_open 127.0.0.1 5432 || default=3
  [[ -x "$BUNDLE_DIR/postgres/bin/postgres" ]] || default=2
  say ""
  say "PostgreSQL: 1) a database and login already made for Önvizit   2) create them now with an administrator login"
  say "            3) the PostgreSQL in this bundle, created and run here (local database)"
  ask how "Choose 1, 2 or 3" "$default"
  if [[ "$how" == 3 ]]; then
    LOCAL_DB=1
    return 0
  fi
  ask host "PostgreSQL host" 127.0.0.1
  ask port "PostgreSQL port" 5432
  if [[ "$how" == 1 ]]; then
    ask DB_NAME "Database" onvizit
    ask DB_USER "Login" onvizit
    ask_secret DB_PASSWORD_VALUE "Password of $DB_USER"
    DB_DSN="postgresql://$DB_USER@$host:$port/$DB_NAME"
  else
    ask admin "Administrator login" postgres
    ask_secret DB_ADMIN_PASSWORD_VALUE "Password of $admin (used once, not stored)"
    ask DB_NAME "Database to create" onvizit
    ask DB_USER "Login to create" onvizit
    DB_ADMIN_DSN="postgresql://$admin@$host:$port/postgres"
  fi
}

# ── 5. the release folder ───────────────────────────────────────────────────────────────────────────

CREATED_PREFIX=0
CREATED_RELEASE=""
CREATED_PATHS=()
COMMITTED=0
remember_new() { # remember_new PATH...: removed again when a fresh install fails before its commit point
  local path
  for path in "$@"; do [[ -e "$path" || -L "$path" ]] || CREATED_PATHS+=("$path"); done
}
on_exit() {
  local code=$?
  if [[ -n "$LOCAL_DB_STARTED" ]]; then local_db_down || true; fi
  if [[ $code -ne 0 && $COMMITTED -eq 0 ]]; then
    if [[ $CREATED_PREFIX -eq 1 ]]; then
      rm -rf "$PREFIX"
      printf 'install.sh: the folder %s made by this run was removed again\n' "$PREFIX" >&2
    else
      [[ -n "$CREATED_RELEASE" ]] && rm -rf "${PREFIX:?}/$CREATED_RELEASE"
      local path
      for path in "${CREATED_PATHS[@]}"; do rm -rf "$path"; done
    fi
  fi
  if [[ -n "$LOG" && -d "$PREFIX/var/log" && $code -eq 0 ]]; then
    cp "$LOG" "$PREFIX/var/log/install-$(date -u +%Y%m%dT%H%M%SZ).log" 2>/dev/null || true
  fi
  if [[ $code -ne 0 && -n "$LOG" ]]; then printf 'install.sh: the full log is %s\n' "$LOG" >&2; fi
  if [[ $code -eq 0 && -n "$LOG" ]]; then rm -f "$LOG"; fi
}

ensure_service_user() {
  is_root || return 0
  if id -u "$SERVICE_USER" >/dev/null 2>&1; then return 0; fi
  step "Creating the service account $SERVICE_USER"
  local shell=/usr/sbin/nologin
  [[ -x "$shell" ]] || shell=/sbin/nologin
  [[ -x "$shell" ]] || shell=/bin/false
  useradd --system --user-group --home-dir "$PREFIX/var" --no-create-home --shell "$shell" "$SERVICE_USER"
}

stage_release() { # stage_release VERSION: copy the bundle and build its Python environment, once
  local release=$PREFIX/$1
  if [[ -f "$release/.complete" ]]; then
    if ! (cd "$release" && grep -v -E '  (wheels|installer/tests)/' SHA256SUMS | sha256sum --check --strict --quiet -) >>"$LOG" 2>&1; then
      die "$EXIT_BUNDLE" "the installed release $1 does not match its checksums; remove $release and run again"
    fi
    say "    release $1 is installed and intact"
    return 0
  fi
  step "Installing release $1 under $PREFIX"
  if [[ ! -d "$PREFIX" ]]; then CREATED_PREFIX=1; fi
  rm -rf "$release"
  mkdir -p "$release"
  [[ $CREATED_PREFIX -eq 1 ]] || CREATED_RELEASE=$1
  (cd "$BUNDLE_DIR" && tar -cf - .) | (cd "$release" && tar -xf -)
  local python
  if [[ -x "$release/runtime/bin/python3" ]]; then python="$release/runtime/bin/python3"; else python=$HOST_PYTHON; fi
  say "    building the Python environment offline (this takes a minute)"
  logged "$python" -m venv "$release/venv" || die "$EXIT_FAIL" "the Python environment could not be created"
  logged "$release/venv/bin/python" -m pip install --no-index --no-cache-dir --disable-pip-version-check \
    --find-links "$release/wheels" --require-hashes -r "$release/wheels/requirements.txt" ||
    die "$EXIT_FAIL" "the offline package install failed (see the log)"
  logged "$release/venv/bin/python" -m pip check || die "$EXIT_FAIL" "the installed packages do not fit together"
  # The C library against the wheels now installed: `onvizitctl preflight`, the check `onvizitctl health`
  # repeats on every run (the step-3 check above read the bundle's recorded minimum, before any change).
  logged "$release/venv/bin/onvizitctl" preflight ||
    die "$EXIT_PREFLIGHT" "onvizitctl preflight refused this machine's C library for the installed packages (see the log)"
  rm -rf "$release/wheels"
  touch "$release/.complete"
}

render_bootstrap() {
  local target=$PREFIX/etc/onvizit.toml
  [[ -f "$target" ]] && return 0
  step "Writing the bootstrap file etc/onvizit.toml"
  local dsn=$DB_DSN bundled=false
  if [[ $LOCAL_DB -eq 1 ]]; then
    dsn="postgresql://$DB_USER@127.0.0.1:$(free_db_port)/$DB_NAME"
    bundled=true
  elif [[ -z "$dsn" ]]; then
    read -r db_host db_port <<<"$(dsn_host_port "$DB_ADMIN_DSN")"
    dsn="postgresql://$DB_USER@$db_host:$db_port/$DB_NAME"
  fi
  local tmp=$target.new
  sed \
    -e "s#^prefix = \"/opt/onvizit\"#prefix = \"$PREFIX\"#" \
    -e "s#^dsn = \"postgresql://onvizit@127.0.0.1:5432/onvizit\"#dsn = \"$dsn\"#" \
    -e "s#^service_manager = \"auto\".*#service_manager = \"$SERVICE_MANAGER\"#" \
    -e "s#^bundled = false#bundled = $bundled#" \
    -e 's|^# bundled_bin = "current/postgres/bin" .*|bundled_bin = "current/postgres/bin"|' \
    -e 's#^knowledge = "knowledge/current"#knowledge = "current/knowledge"#' \
    -e 's#^clips = "media/clips"#clips = "current/media/clips"#' \
    -e 's|^base_url = "http://127.0.0.1:8790" .*|base_url = ""   # not configured yet: set in the admin panel|' \
    -e 's#^web_root = "web/patient"#web_root = "current/web/patient"#' \
    -e 's#^web_root = "web/admin"#web_root = "current/web/admin"#' \
    -e 's#^"/media/mascot" = "var/media/mascot"#"/media/mascot" = "current/media/mascot"#' \
    "$PREFIX/current/config/onvizit.example.toml" >"$tmp"
  for expected in "prefix = \"$PREFIX\"" "dsn = \"$dsn\"" "service_manager = \"$SERVICE_MANAGER\"" 'knowledge = "current/knowledge"' \
    "bundled = $bundled" 'bundled_bin = "current/postgres/bin"' \
    'web_root = "current/web/patient"' 'web_root = "current/web/admin"' 'base_url = ""'; do
    grep -qF "$expected" "$tmp" || die "$EXIT_FAIL" "the example bootstrap file changed shape; cannot set: ${expected%% =*}"
  done
  mv "$tmp" "$target"
}

keep_service_manager() { # the bootstrap file names the manager this run uses: onvizitctl asks only that one
  local target=$PREFIX/etc/onvizit.toml line="service_manager = \"$SERVICE_MANAGER\""
  [[ -f "$target" ]] || return 0
  grep -qxF "$line" "$target" && return 0
  if grep -q '^service_manager = ' "$target"; then
    sed -i "s#^service_manager = .*#$line#" "$target"
  else # a bootstrap file from before the key: add it to [deployment]
    sed -i "/^\[deployment\]\$/a $line" "$target"
  fi
  grep -qxF "$line" "$target" || die "$EXIT_FAIL" "could not set service_manager in $target"
}

prepare_folders() {
  mkdir -p "$PREFIX/etc" "$PREFIX/var/run" "$PREFIX/var/log" "$PREFIX/var/objects" "$PREFIX/var/backups" "$PREFIX/bin"
  chmod 0700 "$PREFIX/etc" "$PREFIX/var/objects" "$PREFIX/var/backups"
  if is_root; then chown -R "$SERVICE_USER:" "$PREFIX/etc" "$PREFIX/var"; fi
  write_command
}

write_command() { # bin/onvizitctl: also rewritten by --upgrade, so an older pod gets the current wrapper
  mkdir -p "$PREFIX/bin"
  cat >"$PREFIX/bin/onvizitctl.new" <<EOF
#!/bin/sh
# onvizitctl for this machine (written by install.sh): the current release, this bootstrap file, the
# service account. Every onvizitctl command works through it, for example: onvizitctl health
# The release command (list, prune, rollback) changes the release folders, which are the installer's (root):
# it runs as whoever calls it, with a clean environment, never as the service account.
if [ "\${1:-}" = release ]; then
  exec env -i PATH='$SAFE_PATH' LANG=C.UTF-8 TMPDIR="\${TMPDIR:-/tmp}" \\
    '$PREFIX/current/venv/bin/onvizitctl' --config '$PREFIX/etc/onvizit.toml' "\$@"
fi
ctl='$PREFIX/current/venv/bin/onvizitctl'
# A file named by --from-file (secrets set, settings set) is opened here, by whoever runs this (root
# included), and handed over on standard input as "--from-file -": the command itself runs as the service
# account, which cannot read root's 0600 file.
n=\$#
while [ "\$n" -gt 0 ]; do
  a=\$1
  shift
  n=\$((n - 1))
  case \$a in
    --from-file=*)
      if [ "\${a#--from-file=}" != - ]; then exec <"\${a#--from-file=}" || exit 2; a=--from-file=-; fi ;;
    --from-file)
      if [ "\$n" -gt 0 ] && [ "\$1" != - ]; then
        exec <"\$1" || exit 2
        shift
        n=\$((n - 1))
        set -- "\$@" "\$a"
        a=-
      fi ;;
  esac
  set -- "\$@" "\$a"
done
# Root is told to the command (ONVIZIT_INVOKED_AS_ROOT): some steps, such as auth clock-offset, are root's.
# \`kiosk\` stays root's: it edits the authorized_keys of the account the kiosks' SSH tunnels log in as.
if [ "\$(id -u)" = 0 ] && [ "\${1:-}" = kiosk ]; then
  exec "\$ctl" --config '$PREFIX/etc/onvizit.toml' "\$@"
fi
# env -i clears this shell's environment: the model endpoint an operator names here for one
# \`onvizitctl eval\` (ONVIZIT_LLM_*) goes over as NAME=value lines on descriptor 9, never on a command line.
if [ "\$(id -u)" = 0 ] && [ '$SERVICE_USER' != "\$(id -un)" ]; then
  handed=\$(env | grep -E '^ONVIZIT_LLM_(BASE_URL|MODEL|API_KEY|PROVIDER|THINKING)=' || :)
  exec 9<<ONVIZIT_HANDED_ENV
\$handed
ONVIZIT_HANDED_ENV
  exec runuser -u '$SERVICE_USER' -- env -i PATH='$SAFE_PATH' HOME='$PREFIX/var' LANG=C.UTF-8 \\
    ONVIZIT_INVOKED_AS_ROOT=1 ONVIZIT_HANDED_ENV_FD=9 "\$ctl" --config '$PREFIX/etc/onvizit.toml' "\$@"
fi
exec "\$ctl" --config '$PREFIX/etc/onvizit.toml' "\$@"
EOF
  chmod 0755 "$PREFIX/bin/onvizitctl.new"
  mv -f "$PREFIX/bin/onvizitctl.new" "$PREFIX/bin/onvizitctl"
}

link_command() { # after the commit point: `onvizitctl` on the PATH
  if [[ -n "$BIN_DIR" ]]; then
    mkdir -p "$BIN_DIR"
    ln -sfn "$PREFIX/bin/onvizitctl" "$BIN_DIR/onvizitctl"
  fi
}

# ── 6. database ─────────────────────────────────────────────────────────────────────────────────────

helper_or_die() { # helper_or_die RELEASE COMMAND ...: one JSON line in the log; a refusal explained
  local out code=0
  out=$(helper "$@") || code=$?
  log_line "$out"
  case $code in
    0) printf '%s\n' "$out" ;;
    3) die "$EXIT_DATABASE" "the database refused the login: wrong password or login name" ;;
    4) die "$EXIT_DATABASE" "the database cannot be reached, or the database does not exist" ;;
    5) die "$EXIT_DATABASE" "the login lacks a right it needs (create tables in its database): $out" ;;
    6) die "$EXIT_DATABASE" "PostgreSQL is older than version 13: $out" ;;
    7) die "$EXIT_DATABASE" "tables of Önvizit in this database belong to another login; use an empty database owned by the pod's login" ;;
    *) die "$EXIT_DATABASE" "database step $2 failed: $out" ;;
  esac
}

# The bundled PostgreSQL outside the supervisor, for the installer's own steps (checks, migrations,
# backups): local_db_up starts it when nothing answers, local_db_down stops only what local_db_up started.
local_db_up() { # local_db_up CONFIG RELEASE
  [[ $LOCAL_DB -eq 1 ]] || return 0
  local out
  out=$(as_svc "$PREFIX/$2/venv/bin/onvizitctl" --config "$1" db start-local 2>&1) ||
    die "$EXIT_DATABASE" "the bundled PostgreSQL did not start: $out (see $PREFIX/var/log/postgres-maintenance.log)"
  log_line "$out"
  if [[ "$out" == started ]]; then LOCAL_DB_STARTED="$1 $2"; fi
  return 0
}

local_db_down() {
  [[ -n "$LOCAL_DB_STARTED" ]] || return 0
  local config release
  read -r config release <<<"$LOCAL_DB_STARTED"
  LOCAL_DB_STARTED=""
  as_svc "$PREFIX/$release/venv/bin/onvizitctl" --config "$config" db stop-local >>"$LOG" 2>&1 ||
    die "$EXIT_DATABASE" "the bundled PostgreSQL did not stop (see the log)"
}

setup_database() {
  local release=$1
  step "Database"
  if [[ $LOCAL_DB -eq 1 ]]; then
    local out
    out=$(ctl_of "$release" db init-local 2>&1) || die "$EXIT_DATABASE" "the bundled database could not be created: $out"
    log_line "$out"
    say "    bundled PostgreSQL $(bundle_value POSTGRES "$PREFIX/$release/BUNDLE.env"): ${out#created: }"
    local_db_up "$PREFIX/etc/onvizit.toml" "$release"
  elif [[ -n "$DB_ADMIN_DSN" ]]; then
    if [[ -z "$DB_ADMIN_PASSWORD_VALUE" && -n "$DB_ADMIN_PASSWORD_FILE" ]]; then
      IFS= read -r DB_ADMIN_PASSWORD_VALUE <"$DB_ADMIN_PASSWORD_FILE" || true
    fi
    local out
    out=$(printf '%s\n' "$DB_ADMIN_PASSWORD_VALUE" |
      helper "$release" db-create --config "$PREFIX/etc/onvizit.toml" --admin-dsn "$DB_ADMIN_DSN" \
        --db-name "$DB_NAME" --db-user "$DB_USER") || {
      log_line "$out"
      die "$EXIT_DATABASE" "creating the database login or the database failed: $out"
    }
    log_line "$out"
    local created
    created=$(printf '%s' "$out" | sed -n 's/.*"created": \[\([^]]*\)\].*/\1/p' | tr -d '"')
    say "    created: ${created:-nothing, the login and the database were there already}"
  elif [[ -n "$DB_PASSWORD_FILE" ]]; then
    as_svc "$PREFIX/$release/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" \
      secrets set ONVIZIT_DATABASE_PASSWORD --from-file /dev/stdin <"$DB_PASSWORD_FILE" >>"$LOG" 2>&1 ||
      die "$EXIT_DATABASE" "the database password could not be stored"
  elif [[ -n "$DB_PASSWORD_VALUE" ]]; then
    printf '%s\n' "$DB_PASSWORD_VALUE" |
      as_svc "$PREFIX/$release/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" \
        secrets set ONVIZIT_DATABASE_PASSWORD --from-file /dev/stdin >>"$LOG" 2>&1 ||
      die "$EXIT_DATABASE" "the database password could not be stored"
  fi
  DB_PASSWORD_VALUE=""
  DB_ADMIN_PASSWORD_VALUE=""
  local check
  check=$(helper_or_die "$release" db-check --config "$PREFIX/etc/onvizit.toml")
  local version
  version=$(printf '%s' "$check" | sed -n 's/.*"server_version_num": \([0-9]*\).*/\1/p')
  say "    PostgreSQL $((version / 10000)) reachable; the login may create its tables"
  if ((version < 160000)); then note "the suite is tested on PostgreSQL 16"; fi
}

migrate() {
  local release=$1
  step "Database tables (migrations)"
  logged ctl_of "$release" migrate || die "$EXIT_DATABASE" "the migrations failed (see the log)"
  # The SQL explorer's own login on the bundled database (its password in the secrets file); a pod on its
  # operator's PostgreSQL gets it from db-create or from scripts/sql/explorer_role.sql.
  if [[ $LOCAL_DB -eq 1 ]]; then
    logged ctl_of "$release" db explorer-login || warn "the SQL explorer's database login could not be made; the explorer page stays unavailable (see the log)"
  fi
  helper_or_die "$release" db-owner --config "$PREFIX/etc/onvizit.toml" >/dev/null
  say "    schema at $(bundle_value SCHEMA_HEAD "$PREFIX/$release/BUNDLE.env"); the pod's login owns the tables"
}

# ── 7. services ─────────────────────────────────────────────────────────────────────────────────────

running() {
  if [[ "$SERVICE_MANAGER" == systemd ]]; then
    systemctl is-active --quiet onvizit.target
  else
    ctl status >/dev/null 2>&1
  fi
}

UNITS_CHANGED=0
install_units() { # sets UNITS_CHANGED=1 when a unit file was written
  local tmp
  tmp=$(mktemp -d)
  chmod 0755 "$tmp"
  as_svc "$PREFIX/current/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" \
    systemd render --out "$tmp" --service-user "$SERVICE_USER" >>"$LOG" 2>&1 ||
    die "$EXIT_FAIL" "the unit files could not be rendered"
  mkdir -p "$SYSTEMD_DIR"
  local changed=0 unit
  for unit in "$tmp"/*; do
    if ! cmp -s "$unit" "$SYSTEMD_DIR/$(basename "$unit")"; then
      install -m 0644 "$unit" "$SYSTEMD_DIR/$(basename "$unit")"
      changed=1
    fi
  done
  rm -rf "$tmp"
  if [[ $changed -eq 1 ]]; then
    systemctl daemon-reload
    systemctl enable onvizit.target >>"$LOG" 2>&1
    UNITS_CHANGED=1
  fi
}

start_services() { # start_services RESTART(0|1)
  local restart=$1
  if [[ "$SERVICE_MANAGER" == systemd ]]; then
    install_units
    [[ $UNITS_CHANGED -eq 1 ]] && restart=1
    if running; then
      if [[ $restart -eq 1 ]]; then step "Restarting the services (systemd)"; systemctl restart onvizit.target 9>&-; fi
    else
      step "Starting the services (systemd)"
      systemctl start onvizit.target 9>&-
    fi
  else
    if running; then
      if [[ $restart -eq 1 ]]; then
        step "Restarting the services (onvizitctl run)"
        stop_services
        start_supervisor
      fi
    else
      step "Starting the services (onvizitctl run)"
      start_supervisor
    fi
  fi
}

start_supervisor() {
  # `onvizitctl boot` starts `onvizitctl run` in its own session (the same command a container start or
  # the @reboot line runs). 9>&-: the long-running supervisor must not inherit the installer's lock.
  logged ctl boot 9>&- || die "$EXIT_FAIL" "the supervisor did not start (see $PREFIX/var/log/supervisor.out)"
}

stop_services() {
  if [[ "$SERVICE_MANAGER" == systemd ]]; then
    systemctl stop onvizit.target 2>>"$LOG" || true
  else
    ctl stop >>"$LOG" 2>&1 || true
  fi
  local waited=0
  while running && ((waited < 60)); do sleep 1; waited=$((waited + 1)); done
  running && die "$EXIT_FAIL" "the services did not stop within 60 s"
  return 0
}

gate() { # gate COMMAND ...: the install helper of the release this installer came with, fed the last report.
  # The same rule judges the new release and a switch back to an older one, whatever that one's helper says.
  local release=$VERSION
  [[ -n "$release" && -x "$PREFIX/$release/venv/bin/python" && -f "$PREFIX/$release/installer/install_helper.py" ]] ||
    release=current
  printf '%s' "$HEALTH_JSON" | "$PREFIX/$release/venv/bin/python" -I "$PREFIX/$release/installer/install_helper.py" "$@"
}

# The ready gate waits on our own processes and data alone (process.*, secrets, database, database.owner,
# keys, content, knowledge: onvizit_ctl.health.ready_gate). The hospital's outside services (endpoint.model,
# .stt, .tts, .appointments) are reported at the end and never block the switch nor cause a rollback,
# unless --require-external. `onvizitctl health` itself exits 1 whenever a required check fails, an
# outside endpoint in the production phase included, so the gate reads the report, never that exit code.
HEALTH_JSON=""
OUTAGES_FILE=""
wait_for_health() { # wait_for_health [own]: own = never wait on the outside services (the switch back)
  step "Waiting for the services to answer"
  local deadline=$((SECONDS + HEALTH_TIMEOUT)) out="" args=(health-ready)
  [[ -n "$OUTAGES_FILE" ]] || OUTAGES_FILE=$PREFIX/var/outside-services.json
  args+=(--outages "$OUTAGES_FILE")
  [[ $REQUIRE_EXTERNAL -eq 1 && "${1:-}" != own ]] && args+=(--require-external)
  HEALTH_JSON=""
  while ((SECONDS < deadline)); do
    out=$(ctl health --json 2>/dev/null) || true
    if [[ -n "$out" ]]; then
      HEALTH_JSON=$out
      if gate "${args[@]}"; then return 0; fi
    fi
    sleep 2
  done
  ctl health >&2 || true
  return 1
}

health_why() { # health_why [own]: "own: <checks>", "external: <endpoints>" or "none", from the last report
  local args=(health-why)
  [[ $REQUIRE_EXTERNAL -eq 1 && "${1:-}" != own ]] && args+=(--require-external)
  gate "${args[@]}" 2>/dev/null || true
}

report_health() {
  gate health-summary
}

report_degraded() { # the WARNING for a pod that runs degraded (owner decision 2026-12-26: the consent texts)
  local block
  [[ -n "$HEALTH_JSON" ]] || return 0
  block=$(gate health-degraded 2>/dev/null) || return 0
  [[ -n "$block" ]] || return 0
  printf '%s\n' "$block" >&2
  log_line "$block"
}

report_external() { # the WARNING block, last thing printed: outside services that do not answer
  local block
  [[ -n "$HEALTH_JSON" ]] || return 0
  block=$(gate health-external --outages "${OUTAGES_FILE:-$PREFIX/var/outside-services.json}" 2>/dev/null) || return 0
  [[ -n "$block" ]] || return 0
  printf '%s\n' "$block" >&2
  log_line "$block"
}

not_ready() { # not_ready RELEASE WHY: the plain sentence for a release whose gate stayed shut
  local why=$2
  case "$why" in
    external:*) printf '%s' "$1's own processes and data are ready, but --require-external was given and an outside service fails: ${why#external: }" ;;
    own:*) printf '%s' "$1 is not ready: ${why#own: }" ;;
    *) printf '%s' "$1 is not ready (no health report)" ;;
  esac
}

# ── 8. access, certificate, first admin ─────────────────────────────────────────────────────────────

CONFIG_CHANGED=0
assign_ports() { # sets CONFIG_CHANGED=1 when a port, the scheme or the public host changed
  local args=(ports assign)
  [[ -n "$BOOTH_PORT" ]] && args+=(--booth-port "$BOOTH_PORT")
  [[ -n "$ADMIN_PORT" ]] && args+=(--admin-port "$ADMIN_PORT")
  [[ -n "$SCHEME" ]] && args+=(--scheme "$SCHEME")
  [[ -n "$PUBLIC_HOST" ]] && args+=(--public-host "$PUBLIC_HOST")
  [[ -n "$PUBLIC_BOOTH_URL" ]] && args+=(--public-booth-url "$PUBLIC_BOOTH_URL")
  [[ -n "$PUBLIC_ADMIN_URL" ]] && args+=(--public-admin-url "$PUBLIC_ADMIN_URL")
  [[ -n "$BIND" ]] && args+=(--bind "$BIND")
  local before after
  before=$(sha256sum "$PREFIX/etc/onvizit.toml")
  ctl "${args[@]}" >>"$LOG" 2>"$LOG.err" || {
    cat "$LOG.err" >&2
    rm -f "$LOG.err"
    die "$EXIT_PREFLIGHT" "no usable ports"
  }
  rm -f "$LOG.err"
  after=$(sha256sum "$PREFIX/etc/onvizit.toml")
  [[ "$before" == "$after" ]] || CONFIG_CHANGED=1
}

ensure_tls() {
  if [[ -n "$TLS_CERT" ]]; then
    local dir=$PREFIX/etc/tls
    mkdir -p "$dir"
    chmod 0700 "$dir"
    if ! cmp -s "$TLS_CERT" "$dir/server.crt" || ! cmp -s "$TLS_KEY" "$dir/server.key"; then
      install -m 0644 "$TLS_CERT" "$dir/server.crt"
      install -m 0600 "$TLS_KEY" "$dir/server.key"
      if is_root; then chown -R "$SERVICE_USER:" "$dir"; fi
      say "    certificate: the one supplied (--tls-cert)"
      CONFIG_CHANGED=1
    fi
    return 0
  fi
  local hosts=() address
  while IFS= read -r address; do [[ -n "$address" ]] && hosts+=(--host "$address"); done < <(
    "$PREFIX/current/venv/bin/python" -I -c 'from onvizit_ctl import access; print("\n".join(access.interface_addresses()))'
  )
  local out
  out=$(helper current tls --config "$PREFIX/etc/onvizit.toml" "${hosts[@]}") ||
    die "$EXIT_FAIL" "the certificate pair in etc/tls cannot be used (a half pair, or key and certificate differ)"
  log_line "$out"
  case "$out" in
    *'"created"'*) say "    certificate: issued by this kit's own CA for the pod's addresses; trust etc/tls/ca.crt once on each kiosk (docs/handoff/kiosk-access.md)" ;;
    *'"reissued"'*)
      say "    certificate: issued again by the kit CA with the new address (a kiosk that trusts etc/tls/ca.crt needs nothing)"
      CONFIG_CHANGED=1
      ;;
    *'"reused"'*) say "    certificate: the existing one is kept" ;;
  esac
}

first_admin() {
  say ""
  if [[ "$INTERACTIVE" != 1 ]]; then
    say "First admin account (run once, in a terminal that is not recorded):"
    say "    $(as_root_hint "onvizitctl admin create-first --username yonetici-1")"
    say "It prints a one-time password; the panel then asks for a new password and sets up the code app."
    return 0
  fi
  local answer name=${FIRST_ADMIN:-yonetici-1}
  ask answer "Create the first admin account now? (y/n)" y
  if [[ "$answer" != [yYeE]* ]]; then
    say "Later: $(as_root_hint "onvizitctl admin create-first --username yonetici-1")"
    return 0
  fi
  [[ -n "$FIRST_ADMIN" ]] || ask name "Work alias (not a person's name)" "$name"
  # The one-time password goes to this terminal only: never to the log or to a captured output.
  printf '\n' >/dev/tty
  if ctl admin create-first --username "$name" >/dev/tty 2>&1; then
    say "First admin $name created. Sign in on the admin panel link with the one-time password shown above."
  else
    say "No new account (one may exist already). Lost access: $(as_root_hint "onvizitctl admin reset --username <alias>")"
  fi
}

print_links() {
  say ""
  ctl access links --write >"$LOG.links" 2>>"$LOG" || die "$EXIT_FAIL" "the access links could not be written"
  while IFS= read -r line; do say "$line"; done <"$LOG.links"
  rm -f "$LOG.links"
  if [[ "$(bundle_value CLIPS "$PREFIX/current/BUNDLE.env")" == 0 ]] && [[ "$(ctl media status 2>/dev/null)" != "media: "[0-9a-f]* ]]; then
    warn "no voice clips for this release: the booth speaks through the text-to-speech service until a media pack is imported (install.sh --media FILE)"
  fi
  say "Kiosk browser   : Chrome; trust the kit CA (onvizitctl access ca) and the kiosk flags: docs/handoff/kiosk-access.md"
  if [[ "$BOOT_HOOK" == cron ]]; then
    say "Start at boot   : $(boot_line | cut -d'#' -f1)(crontab of $(id -un))"
  elif [[ "$BOOT_HOOK" == profile ]]; then
    say "Start at boot   : $PROFILE_DIR/$PROFILE_HOOK (the first root login after a container start runs boot)"
  elif [[ "$SERVICE_MANAGER" == none ]]; then
    say "Start at boot   : have the machine run '$PREFIX/bin/onvizitctl boot' when it starts (docs/ops/install.md)"
  fi
  boot_hook_warning
  if [[ "$SERVICE_MANAGER" == none && -z "$(public_url_set)" ]]; then
    say "Outside access  : in a container only the ports the platform maps are reachable: have it map the"
    say "                  booth and admin ports above, then run again with --public-booth-url/--public-admin-url"
  fi
  if [[ $LOCAL_DB -eq 1 ]]; then
    say "Database        : bundled PostgreSQL, data in $PREFIX/var/pgdata; backup: onvizitctl db backup"
  fi
  say "Next            : sign in to the admin panel, enter the speech, appointment and model services and their"
  say "                  keys (Ayarlar), then upload the department forms. Links are kept in $PREFIX/var/access-links.txt"
}

# ── start at boot without systemd ───────────────────────────────────────────────────────────────────

public_url_set() { # prints a public URL when one is given now or kept in the bootstrap file
  if [[ -n "$PUBLIC_BOOTH_URL$PUBLIC_ADMIN_URL" ]]; then
    printf '%s\n' "$PUBLIC_BOOTH_URL$PUBLIC_ADMIN_URL"
    return 0
  fi
  sed -n 's/^public_\(booth\|admin\)_url = "\(..*\)".*/\2/p' "$PREFIX/etc/onvizit.toml" 2>/dev/null | head -n 1
}

# A clear warning where the pod would silently not start after a restart: no cron daemon runs.
boot_hook_warning() {
  [[ "$SERVICE_MANAGER" == none ]] || return 0
  cron_daemon_running && return 0
  if [[ "$BOOT_HOOK" == cron ]]; then
    warn "no cron daemon runs on this machine: the @reboot line fires only if cron runs when the container starts. Use --boot-hook profile (a login hook), have the platform run $PREFIX/bin/onvizitctl boot at start, or run it yourself after each restart"
  elif [[ "$BOOT_HOOK" == none && -z "$BOOT_HOOK_ASKED" ]]; then
    warn "no cron daemon runs on this machine, so no @reboot line is installed and nothing starts the pod after a container restart: run $PREFIX/bin/onvizitctl boot after each restart, have the platform run it at start, or run install.sh again with --boot-hook profile (boot at the first root login)"
  fi
}

boot_line() { printf '@reboot %s/bin/onvizitctl boot >/dev/null 2>&1 # onvizit boot hook (%s)\n' "$PREFIX" "$PREFIX"; }

# The hook's own $(id -u) is for the login shell, so the single quotes are intended.
# shellcheck disable=SC2016
profile_hook() { # the login hook of docs/ops/install.md, for this prefix
  printf '# onvizit boot hook (%s), written by install.sh --boot-hook profile; removed by --uninstall.\n' "$PREFIX"
  printf '# Start Önvizit once per container start, at the first login (fallback: prefer the platform'"'"'s start command).\n'
  printf 'if [ ! -e /run/onvizit-boot.done ] && [ -x %s/bin/onvizitctl ]; then\n' "$PREFIX"
  printf '  if [ "$(id -u)" = 0 ]; then touch /run/onvizit-boot.done; %s/bin/onvizitctl boot >/dev/null 2>&1; fi\n' "$PREFIX"
  printf 'fi\n'
}

install_profile_hook() { # idempotent; never replaces the hook of another prefix
  local target=$PROFILE_DIR/$PROFILE_HOOK
  if [[ -f "$target" ]] && ! grep -qF "# onvizit boot hook ($PREFIX)," "$target"; then
    # A hook written by hand from docs/ops/install.md for this prefix is ours: kept as .bak, then managed.
    if grep -qE "(^|[[:space:];])$(printf '%s' "$PREFIX" | sed 's/[][\\.^$*+?(){}|]/\\&/g')/bin/onvizitctl boot([[:space:];>]|$)" "$target"; then
      cp -p "$target" "$target.bak" || die "$EXIT_FAIL" "$target could not be kept as $target.bak"
      say "    $target was written by hand for $PREFIX: kept as $target.bak, replaced by the managed hook"
    else
      warn "$target holds another boot hook (not of $PREFIX) and is left as it is: run $PREFIX/bin/onvizitctl boot after each restart"
      return 0
    fi
  fi
  if ! profile_hook | cmp -s - "$target"; then
    mkdir -p "$PROFILE_DIR"
    { profile_hook >"$target.new" && chmod 0644 "$target.new" && mv -f "$target.new" "$target"; } ||
      die "$EXIT_FAIL" "$target could not be written (--boot-hook none to leave it out)"
  fi
  say "    start at boot: $target (the first root login after a container start runs $PREFIX/bin/onvizitctl boot)"
}

remove_profile_hook() {
  local target=$PROFILE_DIR/$PROFILE_HOOK
  [[ -f "$target" ]] && grep -qF "# onvizit boot hook ($PREFIX)," "$target" || return 0
  rm -f "$target" || { warn "$target could not be removed"; return 0; }
  say "    removed $target"
}

install_boot_hook() { # idempotent: the chosen hook for this prefix, and not the other kind
  case "$BOOT_HOOK" in
    cron) remove_profile_hook; install_cron_hook ;;
    profile) remove_cron_hook; install_profile_hook ;;
  esac
  return 0
}

remove_boot_hook() {
  remove_cron_hook
  remove_profile_hook
}

install_cron_hook() { # one @reboot line for this prefix in the installing account's crontab
  local line current
  line=$(boot_line)
  current=$(crontab -l 2>/dev/null || true)
  if ! grep -qxF "$line" <<<"$current"; then
    { grep -vF "# onvizit boot hook ($PREFIX)" <<<"$current" | sed '/^$/d' || true; printf '%s\n' "$line"; } |
      crontab - || die "$EXIT_FAIL" "the @reboot line could not be added to the crontab (--boot-hook none to skip it)"
  fi
  say "    start at boot: $line"
}

remove_cron_hook() {
  command -v crontab >/dev/null || return 0
  local current
  current=$(crontab -l 2>/dev/null) || return 0
  grep -qF "# onvizit boot hook ($PREFIX)" <<<"$current" || return 0
  { grep -vF "# onvizit boot hook ($PREFIX)" <<<"$current" || true; } | crontab - ||
    warn "the @reboot line of $PREFIX could not be removed from the crontab"
  say "    removed the @reboot line from the crontab"
}

record_state() {
  printf 'version=%s\nmode=%s\nservice_manager=%s\nservice_user=%s\nboot_hook=%s\nprofile_dir=%s\nlocal_db=%s\nsystemd_dir=%s\nbin_dir=%s\ntime=%s\n' \
    "$(installed_version)" "$MODE" "$SERVICE_MANAGER" "$SERVICE_USER" "$BOOT_HOOK" "$PROFILE_DIR" "$LOCAL_DB" \
    "$SYSTEMD_DIR" "$BIN_DIR" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$PREFIX/var/install-state"
}

# ── modes ───────────────────────────────────────────────────────────────────────────────────────────

do_install() {
  local installed
  installed=$(installed_version)
  if [[ -n "$installed" && "$installed" != "$VERSION" ]]; then
    die "$EXIT_USAGE" "version $installed is installed; run with --upgrade to switch to $VERSION"
  fi
  [[ -n "$installed" ]] || ask_database
  preflight
  ensure_service_user
  [[ -n "$installed" ]] || remember_new "$PREFIX/current" "$PREFIX/etc" "$PREFIX/var" "$PREFIX/bin"
  stage_release "$VERSION"
  local changed=0
  [[ -z "$installed" ]] && changed=1
  switch_link current "$VERSION"
  prepare_folders
  render_bootstrap
  keep_service_manager
  if is_root; then chown "$SERVICE_USER:" "$PREFIX/etc/onvizit.toml"; fi
  chmod 0600 "$PREFIX/etc/onvizit.toml"
  if [[ -n "$installed" && -z "$DB_DSN$DB_ADMIN_DSN$DB_PASSWORD_FILE" ]]; then
    local_db_up "$PREFIX/etc/onvizit.toml" "$VERSION"
    helper_or_die "$VERSION" db-check --config "$PREFIX/etc/onvizit.toml" >/dev/null
  else
    setup_database "$VERSION"
  fi
  step "Keys and internal tokens (made here, never printed)"
  local made
  made=$(ctl keys init 2>>"$LOG") || die "$EXIT_FAIL" "the key files could not be created"
  log_line "$made"
  if [[ "$made" == *created* ]]; then say "    created: key-encryption key, signing key, internal tokens"; else say "    kept: the existing keys and tokens"; fi
  step "Ports and certificate"
  assign_ports
  ensure_tls
  [[ $CONFIG_CHANGED -eq 1 ]] && changed=1
  migrate "$VERSION"
  import_media die
  [[ $MEDIA_CHANGED -eq 1 ]] && changed=1
  step "Knowledge check (signed packs, clips, prompts)"
  logged ctl verify || die "$EXIT_FAIL" "the knowledge directory of this release does not verify (see the log)"
  local_db_down
  COMMITTED=1
  link_command
  start_services "$changed"
  wait_for_health || die "$EXIT_HEALTH" "the services did not become ready within $HEALTH_TIMEOUT s: $(not_ready "$VERSION" "$(health_why)"); see onvizitctl health"
  report_health
  install_boot_hook
  record_state
  remove_kit
  print_links
  first_admin
  report_degraded
  report_external
}

import_media() { # import_media die|warn: the pack given with --media (MEDIA_CHANGED=1 when it changed)
  local out
  if [[ -z "$MEDIA_PACK" ]]; then
    # No pack given: the installed one stays as it is. Said so when there is one (a fresh pod has none).
    out=$(ctl media status 2>/dev/null) || return 0
    if [[ "$out" == "media: "[0-9a-f]* ]]; then
      step "Voices and videos"
      say "    no media pack given: kept the installed one (${out#media: })"
    elif [[ -f "$PREFIX/var/media/MEDIA.json" ]]; then
      warn "no media pack given, and the installed one was made for another clip manifest than $VERSION: the booth uses text-to-speech until one fits (install.sh --media FILE)"
    fi
    return 0
  fi
  step "Voices and videos from $(basename "$MEDIA_PACK")"
  # Read here and passed on standard input: the service account need not be able to open the file.
  if ! out=$(ctl media import - <"$MEDIA_PACK" 2>&1); then
    log_line "$out"
    local want
    want=$(bundle_manifest_sha "$PREFIX/current")
    # Made for another clip manifest (not damaged): name the pack that fits and how to fetch it.
    if [[ "$out" == *"installed release needs"* && "$want" =~ ^[0-9a-f]{64}$ ]]; then
      warn "the media pack $(basename "$MEDIA_PACK") does not fit this release: $(media_pack_hint "$want")"
    fi
    [[ "$1" == die ]] && die "$EXIT_BUNDLE" "the media pack was refused: ${out#onvizitctl: }"
    warn "the media pack was refused (${out#onvizitctl: }); the booth uses text-to-speech until one fits: onvizitctl media import FILE"
    return 0
  fi
  log_line "$out"
  say "    ${out%%$'\n'*}"
  if [[ "$out" == *imported* ]]; then MEDIA_CHANGED=1; fi
}

check_release_config() { # check_release_config RELEASE: verify the new release's knowledge before the switch
  # Before anything stops: a refusal here leaves the running release, its services and the booth untouched.
  local release=$1 tmp out
  tmp=$(release_config "$release")
  if ! out=$(as_svc "$PREFIX/$release/venv/bin/onvizitctl" --config "$tmp" verify --json 2>&1); then
    log_line "$out"
    rm -f "$tmp"
    die "$EXIT_FAIL" "the knowledge directory of $release does not verify; nothing was switched"
  fi
  log_line "$out"
  rm -f "$tmp"
  # Owner decision 2026-12-26 (B) and C-MED: a release without its consent texts would run degraded (no
  # consent, every patient sent to staff). A fresh install goes ahead degraded with a WARNING; an upgrade
  # never replaces a release that takes consent with one that cannot: it is refused here.
  if grep -q '"consent_texts_' <<<"$out"; then
    die "$EXIT_FAIL" "the consent texts of $release (knowledge/content/consent/text_sha256.json) are missing or unreadable; the upgrade is refused, nothing was switched or stopped: $(installed_version) keeps running"
  fi
}

release_config() { # release_config RELEASE: a copy of the bootstrap file that points at RELEASE, for steps
  # run with that release before the switch (its knowledge, its PostgreSQL programs)
  local tmp=$PREFIX/etc/.check-$1.toml
  sed -e "s#\"current/#\"$1/#" "$PREFIX/etc/onvizit.toml" >"$tmp"
  if is_root; then chown "$SERVICE_USER:" "$tmp"; fi
  printf '%s\n' "$tmp"
}

backup_database() { # backup_database NAME RELEASE CONFIG: `onvizitctl db backup` of the release being installed
  local file=$PREFIX/var/backups/$1.dump
  if [[ $NO_BACKUP -eq 1 ]]; then warn "no database backup taken (--no-backup)"; return 0; fi
  step "Database backup before the migrations"
  # The bundled database: the bundle's pg_dump; the operator's: the machine's (refused when missing).
  local out
  # Read back before anything changes (pg_restore --list must list table data): a dump that cannot be
  # restored is no backup.
  out=$(as_svc "$PREFIX/$2/venv/bin/onvizitctl" --config "$3" db backup --to "$file" --verify 2>&1) || {
    log_line "$out"
    die "$EXIT_DATABASE" "the database backup failed; nothing was changed: ${out#onvizitctl: } (or run with --no-backup after taking a backup yourself)"
  }
  log_line "$out"
  say "    $file"
}

do_upgrade() {
  local installed
  installed=$(installed_version)
  [[ -n "$installed" ]] || die "$EXIT_USAGE" "nothing is installed under $PREFIX; run without --upgrade"
  if [[ "$installed" == "$VERSION" ]]; then
    say "Version $VERSION is already the current one: checking it instead."
    MODE=install
    do_install
    return
  fi
  preflight
  stage_release "$VERSION"
  check_release_config "$VERSION"
  local tmp
  tmp=$(release_config "$VERSION")
  # With the services down (a container that just started), the bundled database is started for these steps.
  local_db_up "$tmp" "$VERSION"
  local revision head
  revision=$(helper_or_die current db-revision --config "$PREFIX/etc/onvizit.toml" | sed -n 's/.*"revision": "\([^"]*\)".*/\1/p')
  head=$(bundle_value SCHEMA_HEAD)
  [[ "$revision" == "$head" ]] || backup_database "pre-$VERSION" "$VERSION" "$tmp"
  local_db_down
  stop_services
  keep_service_manager
  step "Database tables for $VERSION"
  tmp=$(release_config "$VERSION")
  local_db_up "$tmp" "$VERSION" # the supervisor's database went with the services
  if ! logged as_svc "$PREFIX/$VERSION/venv/bin/onvizitctl" --config "$tmp" migrate; then
    local_db_down
    rm -f "$tmp"
    start_services 0
    die "$EXIT_DATABASE" "the migrations of $VERSION failed; $installed was started again"
  fi
  if [[ $LOCAL_DB -eq 1 ]]; then
    logged as_svc "$PREFIX/$VERSION/venv/bin/onvizitctl" --config "$tmp" db explorer-login ||
      warn "the SQL explorer's database login could not be made; the explorer page stays unavailable (see the log)"
  fi
  local_db_down
  rm -f "$tmp"
  COMMITTED=1
  local before_previous
  before_previous=$(previous_version)
  switch_link previous "$installed"
  switch_link current "$VERSION"
  write_command
  step "Switched: current is $VERSION, previous is $installed"
  import_media warn
  start_services 1
  if ! wait_for_health; then
    local why back
    why=$(not_ready "$VERSION" "$(health_why)")
    case "$why" in
      *"--require-external"*) warn "$why. Switching back to $installed only because of that outside service" ;;
      *) warn "$why. Switching back to $installed" ;;
    esac
    switch_link current "$installed"
    # The rollback target stays the release that ran before; the failed one is kept, nothing is pruned.
    if [[ -n "$before_previous" && -f "$PREFIX/$before_previous/.complete" ]]; then
      switch_link previous "$before_previous"
    else
      switch_link previous "$VERSION"
    fi
    write_command
    start_services 1
    if [[ "$revision" != "$head" ]]; then
      die "$EXIT_HEALTH" "$why; its migrations changed the database; restore $PREFIX/var/backups/pre-$VERSION.dump (onvizitctl stop; onvizitctl db restore FILE --yes) before relying on $installed"
    fi
    # The switch back waits on $installed's own processes and data only, whatever --require-external says.
    if ! wait_for_health own; then
      back=$(health_why own)
      die "$EXIT_HEALTH" "$why; after the switch back, $(not_ready "$installed" "$back"); see onvizitctl health"
    fi
    report_health
    report_degraded
    report_external
    die "$EXIT_HEALTH" "$why; $installed runs again (its own processes and data are ready)"
  fi
  report_health
  prune_releases
  install_boot_hook
  record_state
  remove_kit
  print_links
  report_degraded
  report_external
}

prune_releases() { # after a healthy upgrade: the current release and one previous one stay, the rest goes
  step "Removing old releases (onvizitctl release prune --keep 1)"
  local out
  # As the installing account (the release folders are root's), under the installer's own lock.
  if out=$(env -i "PATH=$SAFE_PATH" "LANG=C.UTF-8" "TMPDIR=${TMPDIR:-}" ONVIZIT_INSTALL_LOCK_HELD=1 \
    "ONVIZIT_BUNDLE_DIR=$BUNDLE_DIR" "$PREFIX/current/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" \
    release prune --keep 1 2>&1); then
    log_line "$out"
    say "    ${out##*$'\n'}"
  else
    log_line "$out"
    warn "old releases were not removed (${out##*onvizitctl: }); run onvizitctl release prune later"
  fi
}

remove_kit() { # --remove-kit: the kit files this healthy run came from; never anything under the prefix
  [[ $REMOVE_KIT -eq 1 ]] || return 0
  step "Removing the kit files (--remove-kit)"
  local run=${ONVIZIT_RUN_FILE:-} dir name files=() entry
  if [[ -z "$run" || ! -f "$run" || "$(basename "$run")" != onvizit-*-linux-x86_64.run ]]; then
    warn "--remove-kit: this run did not start from an onvizit-<v>-linux-x86_64.run file; nothing removed"
    return 0
  fi
  dir=$(cd "$(dirname "$run")" && pwd)
  case "$dir/" in "$PREFIX"/*) warn "--remove-kit: the kit is inside $PREFIX; nothing removed"; return 0 ;; esac
  files=("$dir/$(basename "$run")" "$dir/$(basename "$run").sha256")
  if [[ -n "$MEDIA_PACK" && "$(basename "$MEDIA_PACK")" == onvizit-media-*.tar ]]; then
    local media
    media="$(cd "$(dirname "$MEDIA_PACK")" && pwd)/$(basename "$MEDIA_PACK")"
    case "$media" in "$PREFIX"/*) ;; *) files+=("$media" "$media.sha256") ;; esac
  fi
  # The one-file kit (scripts/ops/move-kit.sh --bundle): its folder, when it holds nothing but kit files,
  # and the onvizit-kit-<v>.tar it was unpacked from.
  name=$(basename "$dir")
  if [[ "$name" == onvizit-kit-* && -f "$dir/install.sh" ]]; then
    local only_kit=1
    for entry in "$dir"/* "$dir"/.[!.]*; do
      [[ -e "$entry" || -L "$entry" ]] || continue
      case "$(basename "$entry")" in
        install.sh | onvizit-*-linux-x86_64.run | onvizit-*.run.sha256 | onvizit-media-*.tar | onvizit-media-*.tar.sha256 | ._*) ;;
        *) only_kit=0 ;;
      esac
    done
    if [[ $only_kit -eq 1 ]]; then
      files=("$dir" "$(dirname "$dir")/$name.tar" "$(dirname "$dir")/$name.tar.sha256")
    fi
  fi
  local path
  for path in "${files[@]}"; do
    [[ -e "$path" ]] || continue
    if rm -rf -- "$path"; then say "    removed $path"; else warn "could not remove $path"; fi
  done
}

do_rollback() {
  local installed previous
  installed=$(installed_version)
  previous=${ROLLBACK_TO:-$(previous_version)}
  [[ "$previous" != "$installed" ]] || die "$EXIT_USAGE" "$previous is the current version already"
  [[ -n "$previous" && -f "$PREFIX/$previous/.complete" ]] ||
    die "$EXIT_USAGE" "there is no installed version ${previous:-(previous)} to go back to (onvizitctl release list)"
  if [[ $LOCAL_DB -eq 1 && ! -x "$PREFIX/$previous/postgres/bin/postgres" ]]; then
    die "$EXIT_USAGE" "$previous carries no bundled PostgreSQL, and this pod's database is the bundled one"
  fi
  local_db_up "$PREFIX/etc/onvizit.toml" current
  local revision head
  revision=$(helper_or_die current db-revision --config "$PREFIX/etc/onvizit.toml" | sed -n 's/.*"revision": "\([^"]*\)".*/\1/p')
  local_db_down
  head=$(bundle_value SCHEMA_HEAD "$PREFIX/$previous/BUNDLE.env")
  if [[ "$revision" != "$head" ]]; then
    die "$EXIT_DATABASE" "the database was migrated past $previous ($revision, $previous needs $head): restore $PREFIX/var/backups/pre-$installed.dump first (onvizitctl stop; onvizitctl db restore FILE --yes), then run --rollback again"
  fi
  step "Rolling back from $installed to $previous"
  stop_services
  keep_service_manager
  COMMITTED=1
  switch_link current "$previous"
  switch_link previous "$installed"
  start_services 1
  wait_for_health || die "$EXIT_HEALTH" "$(not_ready "$previous" "$(health_why)"); see onvizitctl health"
  report_health
  record_state
  print_links
  report_degraded
  report_external
}

do_uninstall() {
  [[ -d "$PREFIX" ]] || die "$EXIT_USAGE" "nothing is installed under $PREFIX"
  local dsn
  dsn=$(sed -n 's/^dsn = "\([^"]*\)".*/\1/p' "$PREFIX/etc/onvizit.toml" 2>/dev/null | head -n 1)
  if [[ "$dsn" =~ ^postgres(ql)?://([^:/@]+)@[^/]+/([^/?]+)$ ]]; then
    DB_USER=${BASH_REMATCH[2]}
    DB_NAME=${BASH_REMATCH[3]}
  fi
  step "Stopping the services"
  if [[ "$SERVICE_MANAGER" == systemd ]]; then
    systemctl disable --now onvizit.target >>"$LOG" 2>&1 || true
    rm -f "$SYSTEMD_DIR"/onvizit-*.service "$SYSTEMD_DIR"/onvizit-*.timer "$SYSTEMD_DIR/onvizit.target"
    systemctl daemon-reload || true
  elif [[ -x "$PREFIX/current/venv/bin/onvizitctl" ]]; then
    stop_services
    # A bundled database left running by an interrupted installer step (the supervisor's went above).
    if [[ $LOCAL_DB -eq 1 && -f "$PREFIX/var/pgdata/postmaster.pid" ]]; then
      as_svc "$PREFIX/current/venv/bin/onvizitctl" --config "$PREFIX/etc/onvizit.toml" db stop-local >>"$LOG" 2>&1 || true
    fi
  fi
  remove_boot_hook
  step "Removing the programs"
  local entry
  for entry in "$PREFIX"/*/; do
    entry=$(basename "$entry")
    [[ -L "$PREFIX/$entry" ]] && continue # current, previous: removed below
    [[ -f "$PREFIX/$entry/.complete" ]] && rm -rf "${PREFIX:?}/$entry"
  done
  rm -f "$PREFIX/current" "$PREFIX/previous" "$PREFIX/bin/onvizitctl"
  rmdir "$PREFIX/bin" 2>/dev/null || true
  if [[ -n "$BIN_DIR" && -L "$BIN_DIR/onvizitctl" ]]; then rm -f "$BIN_DIR/onvizitctl"; fi
  if [[ $PURGE -ge 2 ]]; then
    step "Purging keys, secrets, recordings, backups and the bundled database"
    rm -rf "${PREFIX:?}"
    say "    $PREFIX removed."
  else
    if [[ $PURGE_DATA -eq 1 ]]; then
      step "Deleting the bundled database's data"
      rm -rf "${PREFIX:?}/var/pgdata" "${PREFIX:?}/etc/postgres-superuser.secret"
      say "    $PREFIX/var/pgdata removed."
    fi
    say "    kept: $PREFIX/etc (bootstrap file, keys, secrets) and $PREFIX/var (recordings, backups, logs)"
  fi
  if [[ $LOCAL_DB -eq 1 ]]; then
    if [[ -d "$PREFIX/var/pgdata" ]]; then
      say "The bundled database's data stays in $PREFIX/var/pgdata; --uninstall --purge-data deletes it."
    fi
  else
    say "The database and its tables are not touched. To remove them, as a database administrator:"
    say "    DROP DATABASE $DB_NAME;  DROP ROLE $DB_USER;"
  fi
  rm -f "$LOG"
  LOG=""
}

main() {
  parse_args "$@"
  settle_defaults
  trap on_exit EXIT
  if [[ "$MODE" == uninstall ]]; then do_uninstall; return; fi
  verify_bundle
  local lock=${TMPDIR:-/tmp}/onvizit-install.lock
  if command -v flock >/dev/null; then
    exec 9>"$lock"
    flock -n 9 || die "$EXIT_USAGE" "another install.sh is running"
  fi
  case "$MODE" in
    install) do_install ;;
    upgrade) do_upgrade ;;
    rollback) do_rollback ;;
  esac
}

main "$@"
