## HANDOFF C-VERIFY (C-VERIFY-3F, the booth user tester and code verifier)

Everything is pushed on **`claude/kit-3f-preview`**. Nothing is left only on my machine.

### Specs (apps/patient-web/tests/static/, static pod export, strict autoplay, real input only)
| Spec | What it checks | Env |
|---|---|---|
| `verify3f.spec.ts` | The kit 3f voice bars: a whole visit heard after the first touch (stored clip under 1 s, live under 2.5 s, no mouth without sound), Vida's told line in his voice, 503 → live, beeping and noisy mics, the spoken pick (decision 208/127), #429, and the team intro (Vida shown, Vela voice only, `speaker: vela`). Needs the k3f1-intro code. | `VIEW=portrait\|landscape\|phone`, `MIC_FILE=<wav>`, `LIVE_MS` |
| `verifyBarge.spec.ts` | Her lines with the mic on: no cut (`EXPECT=keep`) or cut by a voice (`EXPECT=cut`) | `MIC_FILE`, `EXPECT`, `VIEW` |
| `verifyHearing.spec.ts` | Hearing prompts: at most 1 per screen and 3 per visit, none during or within 2.5 s of her voice, none on a silent mic (`EXPECT_NONE=1`). With `NOVERDICT=1`: the lost question after a tapped «Bilmiyorum» (`FIRST=hayir` taps "Hayır" first). Read the TIMELINE line: a `:playing:` must follow `line:Bugün kaç miligram`. | `MIC_FILE`, `SCREENS`, `NOVERDICT`, `EXPECT_NONE`, `FIRST` |
| `mic_wavs.py` | Writes noise.wav, silent.wav and cough.wav for `MIC_FILE` | `python3 mic_wavs.py OUT_DIR` |

More specs, as `.txt` under `docs/handoff/screens/verify-3f/` (copy them into `apps/patient-web/tests/static/` or `tests/e2e/` to run):
- `design/verifyDesign.spec.ts.txt`: the #449 stamp, then the plane or the drift.
- `boothui/verifyBoothUi.spec.ts.txt`: a refused mic, the tools sheet, the summary.
- `rev41/verifyR41.spec.ts.txt`: the children page in tr/ar/ru (`LANG_UNDER`, `VIEW`).
- `rev41/chips.spec.ts.txt`: the FactsCard chip states.
- `rev41/test_child_never_sees_children_page.py.txt`: api, pediatri child.
- `boothui/test_empty_decisions_with_facts_pending.py.txt`: api, #446.
- `scripts/carryBC.spec.ts.txt`: #472 B and C.
- `scripts/edgeprobe.spec.ts.txt`: the clip white against the page.

### Run
```
cd apps/patient-web && ONVIZIT_STATIC_EXPORT=1 pnpm exec next build && python3 ../../scripts/bundle/csp_hashes.py out
VIEW=portrait pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/verify3f.spec.ts
NOVERDICT=1 EXPECT_NONE=1 SCREENS=2 MIC_FILE=/tmp/mic/noise.wav pnpm exec playwright test -c playwright.static.config.ts --trace off tests/static/verifyHearing.spec.ts
```
- `docs/handoff/screens/verify-3f/scripts/final.sh <sha>` runs the whole-head pass, with logs under `$SCRATCH/logs/k31-<sha>`:
  - the voice bars at 3 sizes, barge-in and carry-over, 10 beep runs;
  - booth UI and rev41 at 3 sizes × 3 languages;
  - hearing with a silent and a noisy mic;
  - the api on Postgres;
  - e2e (boothDesign, boothReview, notepad, stageLayout, mascotClear, stage, voiceMeter, boothBlend, scroll);
  - vitest, tsc and eslint.
- `lostq.sh N` and `rate.sh` give the lost-question rate, as `v`/`x` per run.
- The api tests need a Postgres at `ONVIZIT_TEST_PG` (`postgres:onvizit_test@127.0.0.1:55433`).

### Verdicts (all on #271)
- **kit-3f1 @ f2160fdd** (#271 8016162586): passes, except the lost question after a tapped answer. That is now fixed by **`claude/tap-voice-3f1` @ de0e4add**: **PASS**, 20/20 with the beeping mic and 20/20 with steady noise, also with c6d52cf8 (#271 8016954865 and 8017602530). **To do: merge it into kit-3f1, then rerun `final.sh` on the new head.**
- **PASS:** voice-p0 03da04d4 (the hearing order), k3f1-intro e248f4ba, viva-motion e0957dab, stt-carryover 4cdd3fb0/c6d52cf8, voice-meter 2f815815, tc-paste 9190bda9, booth-review b0c3b089, booth-design 607865e2/11639635, booth-dinle 3ccf5fe8, bargein e161cd0e, rev41 d545f562.
- **Chromium only, Safari still to check on the on-site Mac:** booth-scroll 56b04e7d (#468) and booth-blend c17c72ab.
- **Later heads (all on #271):**
  - kit-3f1: PASS at 64bf1a58 (8021710992), 81188d35 (8023407024), a3e3638e (8025012695) and df49e35d (8026620614). df49e35d carries over to de15e52f.
  - release-v1.0.0 @ 5191cf40 (8035799402): FAIL on the first touch. Also, `mascotClear` "the visit" fails in every project.
  - hotfix-100a: 72bf220a (8041401944) fixed the first touch, but Vida's told line played under Vela's badge (FAIL). 5107b062 (8079596563) fixed the badge. 450dc4af (8079687620) fixed the unit test.
  - H1 1fefa383 (8104404146): a tap in the first ~0.5 s stops her voice with no answer sent, and a spoken answer is held ~20 s with the beeping mic.
  - fb85e831, the v1.0.1 beep fix (8107532724): PASS, 24/24 spoken picks.
  - **Installed H1.2 merged head 5b4c96cf (8208932912): PASS for H1.2.** The held answer with the beeping mic is still there until the v1.0.1 beep fix lands.
- **Spec known red (mine, not the booth):** carryBC B looks for the old `.sg-field`; the release shows the words as a «Düzenle» tile.
- **Open:**
  - A1(a), the pod's live fallback, from the clip-cache path with the real gateway headers. I couldn't test it, because Playwright's routing turns off the HTTP cache. On-site's test-install capture is that check.
  - #467, the dashboard showing a red visit as green: no builder.
  - Not covered: a whole visit in ar, nöroloji, and echo on the booth's own mic at `barge_level` 0.12 (install-3f.md §6).
- **Owner-request checklist:** #271 8011983185 (v7). Copy at `docs/handoff/screens/verify-3f/owner-request-checklist.md`.
