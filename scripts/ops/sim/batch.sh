#!/bin/bash
# Run personas in parallel: bash batch.sh <persona> [<persona> ...]  (from this folder)
cd "$(dirname "$0")"
for p in "$@"; do (timeout 1700 python3 drive.py "$p" > "$p.out" 2>&1 &) ; sleep 3; done
wait
