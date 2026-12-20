# Issue audit, branch claude/remaining (2026-12-20)

Statuses: done (already on claude/final), done-on-this-branch, owner-gated (why), left (why). No issue was closed.

- #163 RB-04 content draft and pre-move clip render: owner-gated. The drafts are signed (decisions 80, 81, 83, 85), but the clip render and the manifest check need the owner's paid render at move time, and the RB-22 open prompts need voice clips (3,830 characters).
- #172 RB-13 bundle, install, offline test: done (build_bundle.sh, install.sh, self-extract, forbidden scan, idempotent re-run). The fresh-machine run is at move time. README move step 1 fixed on this branch.
- #179 RB-20 flow v2 (session from ticket, prefill, existing row): done (test_flow_v2.py, previsit_flow.py).
- #180 RB-21 onboarding screens: done (stage StageOnboarding, podFlow tests). The named files tc.test.ts and onboarding.test.tsx were folded into podFlow.test.tsx and the stage e2e specs.
- #181 RB-22 open prompts, told red flags first, ask-direct, context ordering: done-on-this-branch. Signed open prompt per adult department (with `covers`), ask-direct list (pregnancy, allergies, blood thinner), setting on by default (decision 99). Told red flags were already asked first, and context ordering is RB-46. Left: the "up to three prompts" sequence that skips by `covers`. The signed set has one prompt per department; a second and third prompt need new drafts.
- #183 RB-24 boolean red, latched column, no alert: done (red latched by DB trigger, interview continues, no alert path on the pod). The medical-officer review record is owner-gated.
- #187 RB-29 placement, HTML page, write on finish, SQL contract: done (previsit_output, previsit_html, previsit-sql.md, reader SQL test). The contract now documents `is_test`.
- #188 RB-30 story approval and "marked" ending: done (StageStory, story approval hash, not-approved path writes the row).
- #190 RB-32 stage shell, theme, footer, journey: done (apps/patient-web/src/stage, UI v5 per decision 71; the issue's file names were superseded).
- #191 RB-33 voice turn, mic, transcript, dock: done (stage Dock/turn, voice/voiceCapture specs).
- #193 RB-35 mascot serving and the note-taking state machine: done (stage Mascot.tsx, mascot.ts, lineVideos).
- #194 RB-36 mascot motion test and stage-1 render (paid): owner-gated. Higgsfield is excluded by decision 98. Lines without lip-sync are spoken voice-only by Vida.
- #195 RB-37 research read-aloud: done-on-this-branch. Owner decision 96: original voice on the pod (local transform removed), intake audio back in the record, batch zip download on Araştırma. The issue's "transform output differs" criterion is void under decision 96.
- #196 RB-38 admin panel settings, health, telemetry, access links: done (ff6ae67 and later). On this branch: the Test hastaları page and research batch download.
- #198 RB-40 pod acceptance: done-on-this-branch for identities (test patients in the admin panel; `onvizitctl acceptance` reads them from the DB). Left: the per-lane eval thresholds runner (`selfcheck` reports `lanes: not_run/no_eval_runner`), which is not small. The owner's run is at move time with 3 test patients.
- #199 RB-41 model-phrased follow-ups: done (d1a7794: guard, lane, colleague utterance, admin switch). Owner-gated: the medical officer's read of 50 synthetic follow-ups. The dynamic premise answers (decision 98) are in claude/dialogue.
- #200 RB-42 installer ports and access links: done (233c458).
- #207 RB-45 question catalogue: done (catalogue page, drafts gated, provider fallback, cost quote, audit). Cloud video stays off: the REST path of Higgsfield sync_so is not public (recorded in docs/ops/question-catalogue.md).
- #211 RB-47 paediatric answerer: done (a660913, b6aea71, db048c9; signed wordings). Pediatri keeps its signed opening (not replaced by RB-22).
