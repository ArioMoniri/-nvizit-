#!/usr/bin/env bash
# Önvizit pod probe: read-only. Changes nothing, installs nothing, sends nothing outside the hosts you list.
# Run:   bash pod-probe.sh [internal-host:port ...] > pod-probe.txt 2>&1
# e.g.   bash pod-probe.sh stt.hastane.local:443 tts.hastane.local:443 model.hastane.local:443 db.hastane.local:5432
# Then send pod-probe.txt back. It prints no passwords or keys (environment variables: names only).
set -u
say() { printf '\n== %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }
ver() { if have "$1"; then printf '%-14s %s\n' "$1" "$("$@" 2>&1 | head -1)"; else printf '%-14s missing\n' "$1"; fi; }

say "System"
uname -srm
[ -r /etc/os-release ] && . /etc/os-release && echo "OS: ${PRETTY_NAME:-?}"
echo "glibc: $(ldd --version 2>&1 | head -1)"
echo "CPU: $(nproc) cores, $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-)"
free -g | sed -n 1,2p
echo "user: $(id -un) (uid $(id -u)); sudo without password: $(sudo -n true 2>/dev/null && echo yes || echo no)"
echo "init: $(ps -p 1 -o comm=)"; [ -d /run/systemd/system ] && echo "systemd: yes" || echo "systemd: no"
echo "SELinux: $(getenforce 2>/dev/null || echo n/a)  AppArmor: $(cat /sys/module/apparmor/parameters/enabled 2>/dev/null || echo n/a)"
echo "locale tr_TR: $(locale -a 2>/dev/null | grep -ci '^tr_TR' ) found"; echo "time sync: $(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo ?)"

say "Disk (install goes under /opt by default; needs about 1.5 GB plus data)"
df -h / /opt /var /tmp 2>/dev/null | awk '!seen[$0]++'

say "Container tools (not required by Önvizit; for information)"
for t in podman docker containerd nerdctl buildah; do ver "$t" --version; done
have podman && podman info --format '{{.Host.Security.Rootless}} rootless, {{.Store.GraphDriverName}}' 2>&1 | head -1

say "Tools"
for t in python3 psql pg_isready openssl curl ffmpeg ffprobe tar gzip sha256sum runuser setsid; do ver "$t" --version; done
ls -d /usr/lib/postgresql/*/bin /usr/pgsql-*/bin 2>/dev/null

say "GPU"
if have nvidia-smi; then
  nvidia-smi --query-gpu=name,driver_version,memory.total,mig.mode.current --format=csv 2>&1
  nvidia-smi -L 2>&1 | head -20
else echo "nvidia-smi: missing (fine when the model runs on another server)"; fi

say "Network"
echo "proxy variables set (names only): $(env | grep -iE '^(https?|no)_proxy=' | cut -d= -f1 | tr '\n' ' ')"
echo "listening TCP ports:"; (ss -ltnH 2>/dev/null || netstat -ltn 2>/dev/null) | awk '{print $4}' | sed 's/.*://' | sort -n | uniq | tr '\n' ' '; echo
for p in 8443 8444; do (ss -ltnH 2>/dev/null | grep -q ":$p ") && echo "port $p: in use" || echo "port $p: free"; done
echo "firewall: $( (have firewall-cmd && firewall-cmd --state 2>&1) || (have ufw && ufw status 2>&1 | head -1) || (have nft && echo nftables present) || echo none found)"
echo "trusted CA bundle: $(ls /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt 2>/dev/null | head -1)"

say "Reachability of the hosts you named (TCP connect only, 5 s each; nothing is sent)"
if [ "$#" -eq 0 ]; then echo "none given"; fi
for hp in "$@"; do
  h=${hp%:*}; p=${hp##*:}
  if timeout 5 bash -c "exec 3<>/dev/tcp/$h/$p" 2>/dev/null; then echo "$hp: open"; else echo "$hp: no answer"; fi
done
echo "public internet (expected: no answer): $(timeout 5 bash -c 'exec 3<>/dev/tcp/1.1.1.1/443' 2>/dev/null && echo open || echo no answer)"
