#!/bin/bash
# $1 = N runs; env MIC_FILE optional; prints v/x per run
cd ${SCRATCH:-/tmp/verify3f}/wt/tap/apps/patient-web
r=""
for i in $(seq 1 $1); do
  o=$(NOVERDICT=1 EXPECT_NONE=1 SCREENS=2 timeout 300 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/zzH.spec.ts 2>&1 | grep TIMELINE)
  r="$r$(echo "$o" | python3 -c "
import sys,json
l=sys.stdin.read()
if 'TIMELINE' not in l: print('s',end=''); sys.exit()
j=json.loads(l.split('TIMELINE ',1)[1].split(' FIRSTS')[0]); q=[e for e in j if 'Bugün kaç' in e]
if not q: print('s',end=''); sys.exit()
t=int(q[0].split(':')[0]); print('v' if [e for e in j if int(e.split(':')[0])>=t and ':playing:' in e] else 'x',end='')")"
done
echo "$r"
