#!/usr/bin/env bash
# Önvizit single-box pod bootstrap (EC2 user-data, Ubuntu 24.04 LTS amd64).
#
# First boot (cloud-init): installs Docker Engine + compose plugin from Docker's apt repository and the
# AWS CLI, clones the public repository at ONVIZIT_REF, generates .env with fresh random secrets
# (never in git, mode 600), starts the prod compose profile (OpenBao initialised on the box), exposes
# the three hostnames through Cloudflare Tunnel (outbound only) and reports status.
# Every later boot: the systemd unit onvizit-pod.service re-runs this script with `boot` (no reinstall).
# Every 5 minutes: onvizit-pod-report.timer re-publishes status.
# Every firstboot and boot: GlitchTip is provisioned (infra/aws/glitchtip-provision.sh) after the stack is up.
#
# The box has no inbound ports and no console access, so it reports itself (best effort, failures are
# logged to /var/log/onvizit-pod.log):
#   - EC2 tags on its own instance: onvizit:tunnel=<booth URL>, onvizit:status=<healthy|degraded|failed>
#   - s3://$ONVIZIT_STATUS_BUCKET/onvizit/pod-status.json  {tunnel_url, tunnel_urls, git_sha, health, ...}
#
# Parameters are rendered into the block below by infra/aws/launch-pod.sh.
# @@ONVIZIT_PARAMS@@
: "${ONVIZIT_REF:=main}"
: "${ONVIZIT_REPO:=https://github.com/ArioMoniri/-nvizit-.git}"
: "${ONVIZIT_ENV:=staging}"
: "${ONVIZIT_STATUS_BUCKET:=intake-clips}"
: "${ONVIZIT_IMAGE_PREFIX:=ghcr.io/ariomoniri}"
: "${CLOUDFLARE_TUNNEL_TOKEN:=}"
: "${ONVIZIT_DOMAIN:=}"

set -Eeuo pipefail
umask 022
export DEBIAN_FRONTEND=noninteractive
MODE="${1:-firstboot}"
BASE=/opt/onvizit
SRC=$BASE/src
STATE=$BASE/state
LOG=/var/log/onvizit-pod.log
SELF=/usr/local/sbin/onvizit-pod
COMPOSE=(docker compose -f docker-compose.yml -f infra/compose/prod.yml --profile apps --profile prod)

mkdir -p "$BASE" "$STATE"
exec > >(tee -a "$LOG") 2>&1
log() { echo "$(date -u +%FT%TZ) onvizit-pod[$MODE]: $*"; }

imds() {
  local t
  t=$(curl -fsS -m 5 -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 300') || return 1
  curl -fsS -m 5 -H "X-aws-ec2-metadata-token: $t" "http://169.254.169.254/latest/$1"
}

# ---------------------------------------------------------------------------------------------------
report() {
  local status="$1" tunnel="" sha="" health="{}" iid region
  [[ -f $STATE/tunnel-onvizit ]] && tunnel=$(cat "$STATE/tunnel-onvizit")
  [[ -d $SRC/.git ]] && sha=$(git -C "$SRC" rev-parse HEAD 2>/dev/null || true)
  if [[ -d $SRC ]] && command -v docker > /dev/null; then
    health=$(cd "$SRC" && "${COMPOSE[@]}" ps -a --format json 2>/dev/null \
      | jq -sc 'map({(.Service): (if .Health != "" then .Health elif .State == "exited" and .ExitCode == 0 then "completed" else .State end)}) | add // {}' || echo '{}')
  fi
  iid=$(imds meta-data/instance-id || echo unknown)
  region=$(imds meta-data/placement/region || echo eu-central-1)
  jq -n --arg status "$status" --arg tunnel "$tunnel" --arg sha "$sha" --arg iid "$iid" \
        --arg ref "$ONVIZIT_REF" --arg env "$ONVIZIT_ENV" --argjson health "$health" \
        --arg ops "$(cat "$STATE/tunnel-ops" 2>/dev/null || true)" \
        --arg auth "$(cat "$STATE/tunnel-auth" 2>/dev/null || true)" \
        --arg mode "$( [[ -n $CLOUDFLARE_TUNNEL_TOKEN ]] && echo named || echo quick)" \
        '{status: $status, tunnel_url: $tunnel, tunnel_urls: {onvizit: $tunnel, ops: $ops, auth: $auth},
          tunnel_mode: $mode, git_sha: $sha, git_ref: $ref, environment: $env, instance_id: $iid,
          health: $health, updated_at: (now | todate)}' > "$STATE/pod-status.json"
  log "status=$status tunnel=${tunnel:-none}"
  if command -v aws > /dev/null; then
    aws s3 cp --only-show-errors --region "$region" "$STATE/pod-status.json" \
      "s3://$ONVIZIT_STATUS_BUCKET/onvizit/pod-status.json" \
      || log "report: s3 upload not permitted or failed (status kept in $STATE/pod-status.json)"
    aws ec2 create-tags --region "$region" --resources "$iid" \
      --tags "Key=onvizit:tunnel,Value=${tunnel:-none}" "Key=onvizit:status,Value=$status" "Key=onvizit:git_sha,Value=${sha:-none}" "Key=onvizit:ref,Value=$ONVIZIT_REF" \
             "Key=onvizit:unhealthy,Value=$(jq -r '[to_entries[] | select(.value != "healthy" and .value != "running" and .value != "completed") | .key] | join(" ") | .[0:250]' <<< "$health")" \
      || log "report: ec2:CreateTags not permitted or failed"
    # Must not be a bare `[[ ]] &&` as the last statement: a non-healthy status would fail the function.
    if [[ $status == healthy ]]; then
      aws ec2 create-tags --region "$region" --resources "$iid" --tags Key=onvizit:error,Value=none > /dev/null 2>&1 || true
    fi
  fi
}

on_error() {
  local last; last=$(grep -v -e 'onvizit-pod\[.*\]: \(status=\|report:\)' -e '^[[:space:]]*$' "$LOG" 2>/dev/null | tail -n 1)
  log "failed at line $1"
  report failed || true
  # No console access: put the failing line and the last log line on the instance as a tag (<=255 chars).
  local iid region detail
  iid=$(imds meta-data/instance-id || echo unknown)
  region=$(imds meta-data/placement/region || echo eu-central-1)
  detail=$(printf 'line %s: %s' "$1" "$last" | tr -cd '[:alnum:] .,:=/_+-' | cut -c1-250)
  aws ec2 create-tags --region "$region" --resources "$iid" --tags "Key=onvizit:error,Value=${detail:-unknown}" || true
}
trap 'on_error $LINENO' ERR

# ---------------------------------------------------------------------------------------------------
prepare_data_disk() {
  # The launch template attaches an unformatted 100 GB gp3 volume; the AMI root is 8 GB, too small for
  # images and build caches. Format it once (label onvizit-data) and bind it under Docker and containerd.
  local data=/srv/onvizit-data dev root_disk d
  if ! blkid -L onvizit-data > /dev/null 2>&1; then
    root_disk=$(lsblk -no PKNAME "$(findmnt -no SOURCE /)")
    dev=""
    for d in $(lsblk -dnpo NAME,TYPE | awk '$2 == "disk" {print $1}'); do
      [[ $d == "/dev/$root_disk" ]] && continue
      [[ -z "$(lsblk -no FSTYPE "$d" | tr -d '[:space:]')" && $(lsblk -no NAME "$d" | wc -l) -eq 1 ]] || continue
      dev=$d; break
    done
    [[ -n $dev ]] || { log "no spare data disk; using the root disk"; return 0; }
    log "formatting $dev as onvizit-data"
    mkfs.ext4 -q -L onvizit-data "$dev"
  fi
  mkdir -p "$data"
  grep -q 'LABEL=onvizit-data' /etc/fstab \
    || echo "LABEL=onvizit-data $data ext4 defaults,nofail,noatime 0 2" >> /etc/fstab
  mountpoint -q "$data" || mount "$data"
  for d in docker containerd; do
    grep -q " /var/lib/$d none bind" /etc/fstab && mountpoint -q "/var/lib/$d" && continue
    systemctl stop docker.socket docker containerd 2>/dev/null || true
    mkdir -p "$data/$d" "/var/lib/$d"
    # Existing content (a box that ran before this fix) moves to the data disk.
    if [[ -n "$(ls -A "/var/lib/$d" 2>/dev/null)" ]] && ! mountpoint -q "/var/lib/$d"; then
      cp -a "/var/lib/$d/." "$data/$d/" && rm -rf "/var/lib/${d:?}/"*
    fi
    grep -q " /var/lib/$d none bind" /etc/fstab \
      || echo "$data/$d /var/lib/$d none bind,nofail,x-systemd.requires-mounts-for=$data 0 0" >> /etc/fstab
    mountpoint -q "/var/lib/$d" || mount "/var/lib/$d"
  done
  log "data disk: $(df -h --output=size,avail "$data" | tail -n 1 | tr -s ' ')"
}

install_packages() {
  log "installing base packages"
  apt-get update -q
  apt-get install -y -q ca-certificates curl gnupg git jq unzip python3
  if ! command -v docker > /dev/null || ! docker compose version > /dev/null 2>&1; then
    log "installing Docker Engine from download.docker.com"
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    # shellcheck disable=SC1091
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
      > /etc/apt/sources.list.d/docker.list
    apt-get update -q
    apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  fi
  configure_docker
  systemctl enable --now docker
  if ! command -v aws > /dev/null; then
    log "installing AWS CLI v2"
    local tmp; tmp=$(mktemp -d)
    curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o "$tmp/awscli.zip"
    unzip -q "$tmp/awscli.zip" -d "$tmp"
    "$tmp/aws/install" --update
    rm -rf "$tmp"
  fi
}

configure_docker() {
  # Docker Hub limits anonymous pulls per IP (shared on EC2); a stack start pulls ~16 images plus build
  # bases. Pull through Google's public Docker Hub mirror; dockerd falls back to Hub for a miss.
  mkdir -p /etc/docker
  local want='{"registry-mirrors":["https://mirror.gcr.io"],"log-driver":"local","log-opts":{"max-size":"20m","max-file":"5"}}'
  if [[ "$(cat /etc/docker/daemon.json 2>/dev/null)" != "$want" ]]; then
    echo "$want" > /etc/docker/daemon.json
    systemctl restart docker 2>/dev/null || true
  fi
}

retry() { # retry N CMD...  (backoff 15s, 30s, 60s, ...)
  local n=$1 i delay=15; shift
  for i in $(seq 1 "$n"); do
    "$@" && return 0
    (( i == n )) && break
    log "attempt $i/$n failed: $*; retrying in ${delay}s"
    sleep "$delay"; delay=$(( delay * 2 ))
  done
  return 1
}

harden_host() {
  # OpenBao no longer mlocks: swap must be off. No inbound services are exposed on the host.
  swapoff -a || true
  sed -i '/\sswap\s/d' /etc/fstab || true
  mkdir -p "$BASE/openbao-keys" && chmod 700 "$BASE/openbao-keys"
}

checkout() {
  if [[ ! -d $SRC/.git ]]; then
    log "cloning $ONVIZIT_REPO at $ONVIZIT_REF"
    git clone --quiet "$ONVIZIT_REPO" "$SRC"
  fi
  git -C "$SRC" fetch --quiet --tags origin
  git -C "$SRC" checkout --quiet --detach "$ONVIZIT_REF" 2>/dev/null \
    || git -C "$SRC" checkout --quiet --detach "origin/$ONVIZIT_REF"
  log "checked out $(git -C "$SRC" rev-parse --short HEAD)"
}

setenv() { # setenv KEY VALUE  (in $SRC/.env, value never printed)
  local f="$SRC/.env"
  sed -i "/^$1=/d" "$f"
  printf '%s=%s\n' "$1" "$2" >> "$f"
}

write_env() {
  cd "$SRC"
  [[ -f $BASE/env ]] && cp "$BASE/env" .env
  # An older gen-env.sh filled the timestamp keys with random strings, which the api rejects.
  # Without a real http(s) timestamp URL the three keys must be blank.
  if [[ -f .env ]] && ! grep -qE '^ONVIZIT_TSA_URL=https?://' .env; then
    sed -i -E '/^(ONVIZIT_TSA_URL|TSA_USERNAME|TSA_PASSWORD)=/d' .env
  fi
  infra/scripts/gen-env.sh .env > /dev/null
  local sha; sha=$(git rev-parse HEAD)
  setenv ONVIZIT_ENV "$ONVIZIT_ENV"
  setenv OPENBAO_MODE server
  setenv OPENBAO_KEYS_DIR "$BASE/openbao-keys"
  setenv ONVIZIT_GIT_SHA "$sha"
  setenv ONVIZIT_IMAGE_PREFIX "$ONVIZIT_IMAGE_PREFIX"
  setenv ONVIZIT_IMAGE_TAG "sha-$sha"
  setenv ONVIZIT_PUBLIC_SCHEME https
  setenv CADDY_HOST_PORT 8080
  [[ -n $CLOUDFLARE_TUNNEL_TOKEN ]] && setenv CLOUDFLARE_TUNNEL_TOKEN "$CLOUDFLARE_TUNNEL_TOKEN"
  chmod 600 .env
  cp .env "$BASE/env" && chmod 600 "$BASE/env"
}

# Quick tunnels: one trycloudflare.com hostname per audience, each forwarding to Caddy with the
# canonical internal Host header. Hostnames change on every start; they are written to $STATE.
start_quick_tunnels() {
  local name url _
  for name in onvizit ops auth; do
    docker rm -f "onvizit-qt-$name" > /dev/null 2>&1 || true
    docker run -d --name "onvizit-qt-$name" --network host --restart unless-stopped \
      --read-only --cap-drop ALL --security-opt no-new-privileges:true \
      cloudflare/cloudflared:2025.11.1 tunnel --no-autoupdate \
      --url http://127.0.0.1:8080 --http-host-header "$name.internal" > /dev/null
  done
  for name in onvizit ops auth; do
    url=""
    for _ in $(seq 1 60); do
      url=$(docker logs "onvizit-qt-$name" 2>&1 | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | head -n1 || true)
      [[ -n $url ]] && break
      sleep 2
    done
    [[ -n $url ]] || { log "quick tunnel $name did not come up"; return 1; }
    echo "$url" > "$STATE/tunnel-$name"
  done
  setenv PUBLIC_HOST_PATIENT "$(sed 's#https://##' "$STATE/tunnel-onvizit")"
  setenv PUBLIC_HOST_OPS "$(sed 's#https://##' "$STATE/tunnel-ops")"
  setenv KC_HOSTNAME "$(cat "$STATE/tunnel-auth")"
  cp "$SRC/.env" "$BASE/env"
}

named_tunnel_hosts() {
  [[ -n $ONVIZIT_DOMAIN ]] || { log "named tunnel needs ONVIZIT_DOMAIN"; return 1; }
  setenv ONVIZIT_DOMAIN "$ONVIZIT_DOMAIN"
  setenv PUBLIC_HOST_PATIENT "onvizit.$ONVIZIT_DOMAIN"
  setenv PUBLIC_HOST_OPS "ops.$ONVIZIT_DOMAIN"
  setenv KC_HOSTNAME "https://auth.$ONVIZIT_DOMAIN"
  echo "https://onvizit.$ONVIZIT_DOMAIN" > "$STATE/tunnel-onvizit"
  echo "https://ops.$ONVIZIT_DOMAIN" > "$STATE/tunnel-ops"
  echo "https://auth.$ONVIZIT_DOMAIN" > "$STATE/tunnel-auth"
  cp "$SRC/.env" "$BASE/env"
}

compose_up() {
  cd "$SRC"
  if "${COMPOSE[@]}" pull --quiet api inference metrics patient-web ops-web 2> /dev/null \
     && docker image inspect "$ONVIZIT_IMAGE_PREFIX/onvizit-api:sha-$(git rev-parse HEAD)" > /dev/null 2>&1; then
    log "using released images from $ONVIZIT_IMAGE_PREFIX"
  else
    log "no released images for this commit; building on the box"
    retry 3 "${COMPOSE[@]}" build --pull api inference metrics patient-web ops-web
  fi
  retry 4 "${COMPOSE[@]}" pull --quiet --ignore-buildable
  local scale=()
  [[ -z $CLOUDFLARE_TUNNEL_TOKEN ]] && scale=(--scale cloudflared=0)
  "${COMPOSE[@]}" up -d --remove-orphans --wait --wait-timeout 1200 "${scale[@]}" \
    || { log "stack did not become healthy: $("${COMPOSE[@]}" ps -a --format '{{.Service}}={{.State}}/{{.Health}}' | grep -v 'running/healthy' | tr '\n' ' ')"; return 1; }
}

sync_keycloak_origins() {
  # Also re-applies the staff/ops realm settings (login theme, Turkish UI): realm import runs only once.
  # shellcheck disable=SC1091
  set -a; . "$SRC/.env"; set +a
  docker run --rm --network onvizit_default \
    -e KEYCLOAK_URL=http://keycloak:8080 -e KEYCLOAK_ADMIN_USER -e KEYCLOAK_ADMIN_PASSWORD \
    -v "$SRC/infra/aws/keycloak_set_origins.py:/s.py:ro" python:3.12-slim python /s.py \
    "staff:patient-web=$(cat "$STATE/tunnel-onvizit")" "ops:ops-web=$(cat "$STATE/tunnel-ops")"
}

install_units() {
  # Root-only: the rendered parameters may include the tunnel token.
  install -m 0700 "$0" "$SELF"
  cat > /etc/systemd/system/onvizit-pod.service <<UNIT
[Unit]
Description=Önvizit pod (compose stack + Cloudflare tunnel)
After=docker.service network-online.target
Wants=network-online.target
Requires=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
TimeoutStartSec=2400
ExecStart=$SELF boot

[Install]
WantedBy=multi-user.target
UNIT
  cat > /etc/systemd/system/onvizit-pod-report.service <<UNIT
[Unit]
Description=Önvizit pod status report
After=onvizit-pod.service

[Service]
Type=oneshot
ExecStart=$SELF report
UNIT
  cat > /etc/systemd/system/onvizit-pod-report.timer <<UNIT
[Unit]
Description=Önvizit pod status report every 5 minutes

[Timer]
OnBootSec=10min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
UNIT
  cat > /etc/systemd/system/onvizit-keycloak-inactivity.service <<UNIT
[Unit]
Description=Disable ops accounts inactive for 60 days
After=onvizit-pod.service

[Service]
Type=oneshot
EnvironmentFile=$BASE/env
ExecStart=/usr/bin/docker run --rm --network onvizit_default -e KEYCLOAK_URL=http://keycloak:8080 -e KEYCLOAK_ADMIN_USER -e KEYCLOAK_ADMIN_PASSWORD -e INACTIVITY_REALM=ops -e INACTIVITY_DAYS=60 -v $SRC/infra/k8s/base/files/keycloak_disable_inactive.py:/s.py:ro python:3.12-slim python /s.py
UNIT
  cat > /etc/systemd/system/onvizit-keycloak-inactivity.timer <<UNIT
[Unit]
Description=Daily ops inactivity check

[Timer]
OnCalendar=*-*-* 00:23:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload
  systemctl enable onvizit-pod.service onvizit-pod-report.timer onvizit-keycloak-inactivity.timer
  systemctl start onvizit-pod-report.timer onvizit-keycloak-inactivity.timer
}

current_status() {
  local unhealthy edge
  unhealthy=$(cd "$SRC" && "${COMPOSE[@]}" ps -a --format json \
    | jq -s '[.[] | select(.Health == "unhealthy" or (.State == "exited" and .ExitCode != 0))] | length')
  # An empty stack has no unhealthy containers either: require the edge to answer end to end.
  edge=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -H 'Host: onvizit.internal' http://127.0.0.1:8080/bff/context || echo 000)
  if [[ $edge == 000 || $edge -ge 500 ]]; then echo failed
  elif [[ $unhealthy -eq 0 ]]; then echo healthy
  else echo degraded; fi
}

provision_glitchtip() {
  # Idempotent: service identity, organisation, projects, read-only API token (to OpenBao only) and the
  # per-service DSNs in .env (infra/aws/glitchtip-provision.sh). Runs on every firstboot and boot.
  cd "$SRC"
  OPENBAO_KEYS_FILE="$BASE/openbao-keys/init.txt" ENV_FILE=.env infra/aws/glitchtip-provision.sh || return 1
  cp "$SRC/.env" "$BASE/env" && chmod 600 "$BASE/env"
}

bring_up() {
  if [[ -n $CLOUDFLARE_TUNNEL_TOKEN ]]; then named_tunnel_hosts; else start_quick_tunnels; fi
  compose_up
  # Error tracking never fails a deploy; the ops "Hatalar" screen shows it as not configured instead.
  provision_glitchtip || log "glitchtip provisioning failed; error tracking stays off until the next run"
  if [[ -z $CLOUDFLARE_TUNNEL_TOKEN ]]; then sync_keycloak_origins; fi
  report "$(current_status)"
}

case "$MODE" in
  firstboot)
    log "first boot: ref=$ONVIZIT_REF env=$ONVIZIT_ENV"
    prepare_data_disk
    install_packages
    harden_host
    checkout
    write_env
    install_units
    report starting
    bring_up
    ;;
  boot)
    prepare_data_disk
    systemctl start docker
    harden_host
    [[ -f $BASE/env ]] && { cd "$SRC"; cp "$BASE/env" .env; }
    bring_up
    ;;
  report)
    trap - ERR
    report "$(current_status 2>/dev/null || echo unknown)"
    ;;
  *)
    echo "usage: $0 [firstboot|boot|report]" >&2
    exit 2
    ;;
esac
