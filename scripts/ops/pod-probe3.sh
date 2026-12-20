#!/usr/bin/env bash
# Önvizit pod probe 3: read-only. Finds which local ports the model / speech / de-identification servers use.
# (Probe 2 needed `ss`, which this server lacks; this one reads /proc directly.) Changes nothing.
# Run:   bash pod-probe3.sh > pod-probe3.txt 2>&1
set -u
mask() { sed -E 's/((api[_-]?key|token|secret|password|authorization|hf_[a-z]*)["'"'"' :=]+)[^",'"'"' ]+/\1***/Ig'; }

echo "== Listening TCP ports and the program behind each"
declare -A inode_port
for f in /proc/net/tcp /proc/net/tcp6; do
  [ -r "$f" ] || continue
  while read -r _ local _ st _ _ _ _ _ inode _; do
    [ "$st" = 0A ] || continue
    port=$((16#${local##*:}))
    inode_port[$inode]=$port
  done < <(tail -n +2 "$f")
done
for pid in /proc/[0-9]*; do
  for fd in "$pid"/fd/*; do
    l=$(readlink "$fd" 2>/dev/null) || continue
    case "$l" in socket:\[*\]) ino=${l#socket:[}; ino=${ino%]}
      if [ -n "${inode_port[$ino]:-}" ]; then
        # program name plus its arguments, secrets masked, first 220 characters
        args=$(tr '\0' ' ' <"$pid/cmdline" 2>/dev/null | mask | cut -c1-220)
        echo "${inode_port[$ino]}  $args"
      fi;;
    esac
  done
done | sort -n -u

echo
echo "== What each port answers (one GET per path, 3 s, first 160 characters)"
for p in $(printf '%s\n' "${inode_port[@]}" | sort -n -u); do
  [ "$p" = 22 ] && continue
  for path in /health /v1/models /docs; do
    for scheme in http https; do
      code=$(curl -sk -m 3 -o /tmp/.p3 -w '%{http_code}' "$scheme://127.0.0.1:$p$path" 2>/dev/null)
      if [ "$code" != 000 ]; then
        [ "$code" != 404 ] && printf '%s %s%s -> %s  %s\n' "$scheme" "$p" "$path" "$code" "$(head -c 160 /tmp/.p3 | tr '\n\r' '  ' | mask)"
        break
      fi
    done
  done
done
rm -f /tmp/.p3

echo
echo "== GPU use by process (if permitted)"
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv 2>&1 | head -10
echo
echo "server UTC now: $(date -u '+%Y-%m-%d %H:%M:%S')   (compare with your phone's UTC time)"
