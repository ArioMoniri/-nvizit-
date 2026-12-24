#!/bin/bash
S=${SCRATCH:-/tmp/verify3f}
cd apps/patient-web
pnpm install --frozen-lockfile >/dev/null 2>&1; rm -rf out .next
ONVIZIT_STATIC_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 pnpm exec next build >/dev/null 2>&1 && python3 ../../scripts/bundle/csp_hashes.py out >/dev/null 2>&1 || { echo build-fail; exit; }
cp $S/bisect-spec.ts tests/static/zzBisect.spec.ts
v=0; n=0
for i in $(seq 1 ${N:-4}); do
  out=$(NOVERDICT=1 EXPECT_NONE=1 SCREENS=2 timeout 300 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/zzBisect.spec.ts 2>&1 | grep TIMELINE)
  r=$(echo "$out" | python3 -c "
import sys,json
l=sys.stdin.read()
if 'TIMELINE' not in l: print('skip'); sys.exit()
j=json.loads(l.split('TIMELINE ',1)[1].split(' FIRSTS')[0]); q=[e for e in j if 'Bugün kaç' in e]
if not q: print('skip'); sys.exit()
t=int(q[0].split(':')[0]); print('v' if [e for e in j if int(e.split(':')[0])>=t and ':playing:' in e] else 'x')")
  echo -n "$r"
done
rm -f tests/static/zzBisect.spec.ts; echo
