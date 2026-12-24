#!/bin/bash
# Final kit-3f run: $1 = sha. Builds, then runs everything, logs to $S/logs/f-*.
set -u
S=${SCRATCH:-/tmp/verify3f}; L=$S/logs/k31-${1:0:8}; mkdir -p $L; W=$S/wt/final; SHA=$1
cd /home/user/-nvizit- && git fetch -q origin claude/kit-3f claude/kit-3f1 && (git worktree add -q --detach $W $SHA 2>/dev/null || (cd $W && git checkout -q --detach $SHA))
cd $W && pnpm install --frozen-lockfile >/dev/null 2>&1; (ls .venv/bin/python >/dev/null 2>&1 || timeout 900 uv sync --all-packages --quiet)
cd apps/patient-web
cp ${SCRATCH:-/tmp/verify3f}/wt/intro/apps/patient-web/tests/static/verify3f.spec.ts tests/static/; cp /home/user/-nvizit-/apps/patient-web/tests/static/verifyBarge.spec.ts /home/user/-nvizit-/apps/patient-web/tests/static/verifyHearing.spec.ts tests/static/; cp ${SCRATCH:-/tmp/verify3f}/wt/carry/apps/patient-web/tests/static/zzCarryBC.spec.ts tests/static/
cp /home/user/-nvizit-/docs/handoff/screens/verify-3f/boothui/verifyBoothUi.spec.ts.txt tests/static/zzBoothUi.spec.ts
cp /home/user/-nvizit-/docs/handoff/screens/verify-3f/rev41/verifyR41.spec.ts.txt tests/static/zzR41.spec.ts
cp /home/user/-nvizit-/docs/handoff/screens/verify-3f/rev41/test_child_never_sees_children_page.py.txt ../../services/api/tests/test_zz_child_page.py
rm -rf out .next; ONVIZIT_STATIC_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 pnpm exec next build > $L/f-static.log 2>&1 && python3 ../../scripts/bundle/csp_hashes.py out >/dev/null && echo "static built"
for v in portrait landscape phone; do VIEW=$v timeout 900 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/verify3f.spec.ts > $L/f-v-$v.log 2>&1; echo "verify3f $v $?"; done
timeout 1800 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/voiceAutoplay.spec.ts tests/static/bargeIn.spec.ts tests/static/sttCarryover.spec.ts tests/static/zzCarryBC.spec.ts > $L/f-theirs.log 2>&1; echo "voiceAutoplay+bargeIn $?"
p=0; f=0; for i in $(seq 1 10); do if EXPECT=keep VIEW=$([ $((i%2)) = 0 ] && echo phone || echo portrait) timeout 200 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/verifyBarge.spec.ts >> $L/f-beeps.log 2>&1; then p=$((p+1)); else f=$((f+1)); fi; done; echo "beeps pass $p fail $f"
for v in portrait landscape phone; do VIEW=$v timeout 400 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/zzBoothUi.spec.ts > $L/f-ui-$v.log 2>&1; echo "boothui $v $?"; done
for v in portrait landscape phone; do for l in tr ar ru; do VIEW=$v LANG_UNDER=$l timeout 300 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/zzR41.spec.ts > $L/f-r41-$v-$l.log 2>&1; echo "r41 $v $l $?"; done; done
MIC_FILE=${SCRATCH:-/tmp/verify3f}/silent.wav EXPECT_NONE=1 SCREENS=3 timeout 400 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/verifyHearing.spec.ts > $L/f-hear-silent.log 2>&1; echo "hearing silent $?"; MIC_FILE=${SCRATCH:-/tmp/verify3f}/noise.wav timeout 400 pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/verifyHearing.spec.ts > $L/f-hear-noise.log 2>&1; echo "hearing noise $?"
(cd ../../services/api && timeout 900 uv run --quiet pytest -q tests/test_zz_child_page.py tests/test_signoff_r41_api.py tests/test_empty_end_check.py tests/test_voice_identity.py tests/test_booth_speech_pod.py tests/test_booth_phrase_clips.py > $L/f-api.log 2>&1; echo "api $?")
rm -rf .next; NEXT_TELEMETRY_DISABLED=1 pnpm exec next build > $L/f-build.log 2>&1 && echo "server built"
E2E_PORT=3177 timeout 2400 pnpm exec playwright test -c playwright.config.ts --trace off tests/e2e/boothDesign.spec.ts tests/e2e/boothReview.spec.ts tests/e2e/notepad.spec.ts tests/e2e/stageLayout.spec.ts tests/e2e/mascotClear.spec.ts tests/e2e/stage.spec.ts tests/e2e/voiceMeter.spec.ts tests/e2e/boothBlend.spec.ts tests/e2e/scroll.spec.ts > $L/f-e2e.log 2>&1; echo "e2e $?"
timeout 900 pnpm exec vitest run > $L/f-vitest.log 2>&1; echo "vitest $?"; pnpm exec tsc --noEmit > $L/f-tsc.log 2>&1; echo "tsc $?"; pnpm exec eslint . > $L/f-eslint.log 2>&1; echo "eslint $?"
echo DONE
