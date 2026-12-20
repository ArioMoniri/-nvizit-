#!/usr/bin/env bash
# Önvizit pod probe 2: read-only. Identifies what already listens on this machine. Changes nothing.
# Run:   bash pod-probe2.sh > pod-probe2.txt 2>&1
set -u
say() { printf '\n== %s\n' "$*"; }
mask() { sed -E 's/((api[_-]?key|token|secret|password|authorization)["'"'"' :=]+)[^",'"'"' ]+/\1***/Ig'; }

say "Clock (admin sign-in codes need the right time)"
echo "server UTC: $(date -u '+%Y-%m-%d %H:%M:%S')"

say "How this container starts (for restarting Önvizit after a reboot)"
echo "PID 1: $(tr '\0' ' ' </proc/1/cmdline | cut -c1-200)"
for f in /etc/rc.local /etc/supervisor/supervisord.conf /etc/supervisord.conf; do [ -e "$f" ] && echo "exists: $f"; done
command -v crontab >/dev/null && echo "cron: present" || echo "cron: missing"
command -v supervisorctl >/dev/null && echo "supervisord: present" || echo "supervisord: missing"

say "Running programs (names and listening ports only)"
if command -v ss >/dev/null; then
  ss -ltnpH 2>/dev/null | awk '{print $4, $6}' | sed -E 's/users:\(\("([^"]+)".*/\1/' | sort -t: -k2 -n | uniq
fi
ps -eo comm= | sort | uniq -c | sort -rn | head -30

say "What each local port answers (one GET each, 3 s, first 200 characters)"
ports=$(ss -ltnH 2>/dev/null | awk '{print $4}' | sed 's/.*://' | sort -n | uniq)
for p in $ports; do
  [ "$p" = 22 ] && continue
  for path in / /health /v1/models /docs /openapi.json; do
    out=$(curl -sk -m 3 -o /tmp/.probe_body -w '%{http_code}' "http://127.0.0.1:$p$path" 2>/dev/null)
    [ "$out" = 000 ] && out=$(curl -sk -m 3 -o /tmp/.probe_body -w '%{http_code}' "https://127.0.0.1:$p$path" 2>/dev/null)
    if [ "$out" != 000 ] && [ "$out" != 404 ]; then
      printf '%s%s -> %s  %s\n' "$p" "$path" "$out" "$(head -c 200 /tmp/.probe_body | tr '\n\r' '  ' | mask)"
    fi
  done
done
rm -f /tmp/.probe_body

say "Python services' model names (from /v1/models, ids only)"
for p in $ports; do
  curl -s -m 3 "http://127.0.0.1:$p/v1/models" 2>/dev/null | grep -oE '"id" *: *"[^"]+"' | sed "s/^/$p: /" | head -5
done
