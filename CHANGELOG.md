# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow SemVer once the first pilot build is tagged.

## [Unreleased]

### Fixed
- **Admin panel: final layout and motion pass** (layout and CSS only). A design-regression spec (`apps/ops-web/tests/static/designRegression.spec.ts`) checks every main page and the sign-in page at 360×640, 1280×800 and 1920×1080: overlaps (controls, and a control over text), sideways scroll, targets (24 px with a mouse, the panel's 44 px on a touch screen), 4.5:1 text, token radii, the sign-in page's layout shift, and the motion of the layers (composited, short fades with reduced motion). Fixed: on a touch screen every control is now the panel's 44 px target (`LAYOUT.touchTarget`; a mouse keeps the 32 px density of decision 150); a short value's "open" button in a narrow cell was 14 px wide and a row's question-set field 19 px tall; the sign-in halo scrolled a phone 6 px sideways; the sign-in card was centred and its step row appeared only after the check, so the card and its title jumped when the form arrived (the card stands from the top, the row keeps its room); on a phone the open drawer lay under its own backdrop, dimmed, and every tap on it closed it instead (the drawer stands over the backdrop now). The shell keeps the Ö-orb logo of owner decision 156 in the redesigned frame. Owner decision 190: the loading placeholders are the size of what they stand for (a page's list or card a screenful, the ICD cards their own short height, the question-management summary its tiles, a department's provider line its line; on one column the page's summary takes the screen while it loads), so no page shifts more than 0.1 as its data arrives (it was up to 0.47 on a phone); the spec now fails above 0.1.
- Admin tests: the monitoring fixtures' times (`tests/static/monitoringStubs.ts`) are relative to the moment the tests run, never fixed dates; `redesign.spec.ts` "İzleme" failed a day after its fixture's date, when the appointment service's 503 fell out of the 24-hour window, and Bağlantılar's "503 · 11:58" now reads the time the panel writes for the fixture's error.
- **Booth voice on the pod** (#425; owner: "the pre-visit voice works sometimes, mostly not", "she acts as if speaking but there is no sound"): (1) a pod whose clip files are missing answers every stored clip with 503, and the live fallback (`POST /api/v1/tts`) was handed the same stored clip again; the booth now asks with `live: true`, which skips the stored clip, and plays the live voice. (2) A kiosk web view that unlocks each audio element on its own (Android WebView, `--autoplay-policy=user-gesture-required`) refused lines started more than a few seconds after a touch, and a refused play counted as heard; the booth now has one voice element for the page, unlocked by its first touch (the T.C. keypad), and a refused or failed play is tried once more (at the next touch, or live). (3) Her speaking pose and the speaker badge follow the audio actually sounding (`playing` until `pause`/`ended`), never the script: before the voice starts, after it ends and when it fails she is not shown speaking. A line still unheard keeps a "Dinle" and is reported: clip, live-speech and blocked failures go to the admin's "Kiosk hataları" page with the HTTP status (`clip_unplayable`, `tts_failed`, `audio_blocked`, `audio_silent`), at most once per cause every 30 s. Tested on the static pod build under the kiosk autoplay policy without synthetic user activation (`tests/static/voiceAutoplay.spec.ts`).
- No staff call anywhere in the booth (owner decision 173): a patient-web test checks that no text of any language (tr, en, ar, ru) offers to call staff and that no `callStaff` key is left; the go-live check's row "booth bundle: no staff call" scans the served booth.
- Booth (T3-VERIFY D1, D2 on #353): the answer's length cap (`voice.answer_max_s`) starts with the answer: a voice that stopped before any words came (a cough, someone beside the patient) no longer starts its clock, so a later answer is not cut at its first word (`stage/turn.ts` `level`). Her hearing aside, said over the open question with the microphone open, is never taken as the answer when the speech service hears it back: text made only of its words is dropped while it sounds, and for 4 s after it stopped if it has two or more of its words (`turn.ts` `isAsideEcho`, `ECHO_TAIL_MS`); the transcript then starts afresh. Other words, a one-word answer that happens to be hers, or her words later are the patient's and still barge in. Tests: `hearingCapStart.test.ts`, `hearing.test.ts`, e2e `hearing.spec.ts` (her echo sends nothing; the patient's "evet" after it is the answer).
- Booth: each hearing line Viva says (too far, too close, a noisy room, words she is unsure of) is counted for the admin panel's "Duyma uyarıları" (İzleme, #419): `POST /sessions/{id}/hearing` with the kind only (`far`, `close`, `noisy`, `unclear`), never audio, words or anything of the patient (`stage/hearingCount.ts`, `api.hearing`, the BFF path `hearing`). Fire and forget; an api without the endpoint (404) is not asked again. The no-speech notice has no kind on that endpoint and is not counted.
- Booth: a beeping monitor, an alarm or the mains hum no longer holds a spoken answer open. The voice detector (`lib/vad.ts`) counts a frame as speech only when the last 64 ms have a voice's spectrum (a harmonic series on a 70 to 600 Hz fundamental with three of its first four harmonics and most of the energy), so tones and square-wave beeps (odd harmonics only, like Chromium's fake microphone) never count, and such sounds do not lift the room's floor; quiet and older voices are heard as before. A safety net in the turn (`stage/turn.ts`) ends an answer anyway at the new booth setting `voice.answer_max_s` (default 20 s; the open story four times the cap); nothing ends it earlier while the patient is speaking. Tests: the detector on a 2 Hz beep, a 1 kHz tone, an alarm, white noise, the hum and voice over beeps; the turn's net; `tests/e2e/stageBeeps.spec.ts` on Chromium's beeping fake microphone.
- Tests: the relay's interim-transcript latency tests (`services/inference/tests/test_voice_hearing.py`) run on a virtual clock driven by the booth's 20 ms frames, so "an interim in flight delays the final on a one-worker endpoint" is asserted as a fact (the final queued behind it, and later by that much), never by two wall-clock timings.
- e2e: the stage view's two voice tests move to `tests/e2e/stageVoice.spec.ts` and run with a short speech-like voice then silence on the fake microphone (hearingKit `voiceWav`), same assertions. Chromium's default fake microphone is a beep twice a second; since the booth's listening follows its voice activity detector, that beep read as speech every 0.5 s, so the end-of-answer pause never came and the scripted answer was never taken.
- One pre-visit per appointment (owner rule, on-site request 2026-12-23): a completed pre-visit for the same T.C., appointment and visit day blocks a new one (`409 previsit_done`, restart or not); the booth says the signed line "Bu randevu için ön görüşmeniz tamamlandı." (owner decision 168) with "Başa dön" only, no staff call and no detail (en/ar/ru show the closest signed line until their drafts are signed). An admin (`platform_operator` or `clinical_approver`) can reopen it once (`POST /admin/v1/previsit/{id}/reopen` with a closed reason code; one `previsit.reopened` admin audit row with who, roles and why); the next complete write closes it again.
- A pre-visit left mid-way resumes after a booth reset: the same T.C. picking the same appointment gets the same session back (in progress, or written as incomplete when it timed out), with its answers and the next unanswered item, on any kiosk once the first is idle, inside the resume window. A red already raised stays raised; the staff view is unchanged. The key is the pre-visit row the session is bound to, so nothing new holds the T.C. The booth sends the hashes of the consent texts it shows (`consent_sha256`); when one differs from what the patient consented to, the consent is asked again before the interview goes on (a scope not ticked again is withdrawn). A resumed session that is answered and goes quiet again is written again.
- `onvizitctl test-data purge [--before DATE] [--label PREFIX] [--dry-run]` deletes the acceptance test rows (`is_test` pre-visits, their revisions and context questions) and the sessions tied to them (events, projection, cookies, consent ledger, vault and read-back texts, pending judgements, intake recordings). It refuses, changing nothing, when a real row or a session that is not a test session would be touched. The write-once guards stay on throughout (no DDL or grant at run time): migration 0035 makes the append-only triggers of `events`, `consent_ledger`, `pii_vault` and `previsit_revision` let through only a DELETE inside a transaction that set `onvizit.purge_test_data = on`, of a row the database itself sees as a test visit's (and `previsit_record` refuses a real row under that setting); the owner's DELETE on those three write-once tables is given back by that migration, the triggers decide. It keeps the hash skeleton of what it deletes (`purged_event` / `purged_revision`) so earlier daily checkpoints still verify; one audit row with counts only (who can purge, and the api's login: docs/ops/test-data-purge.md). A row's `is_test` is set in the INSERT that makes it and never changes (migration 0035a: an UPDATE of it is refused either way, the purge setting on or off), and a test session never binds a real row (`previsit_test_mismatch`). `onvizitctl acceptance-patient remove` deletes that patient's test rows too, so a re-run of the same appointment starts fresh.
- On-prem lookup limit (on-site request, one booth per site): the pod's default `lookup.rate_per_kiosk_per_hour` is 300 (was 60), so the owner never meets "çok fazla deneme" in a working day. The 5 a minute per kiosk (T.C. enumeration bursts) and the 120 a minute for all kiosks stay; the cloud default stays 60. The runtime setting's default, its schema, the contract table and the admin panel's fixture say 300.
- **Model guard** (site P0 2026-12-23: the hospital's model thinks before it answers; extraction, note and story ran into their timeouts, then `schema_invalid`, then every lane's breaker opened). No built-in model name anywhere (code, kit, installer, settings defaults, docs examples): an empty `model.name` makes no model call at all (`model_not_configured`; the lanes take their rules path, *Bağlantılar* shows *Yapılandırılmadı*). `model.allowed_names` is optional (empty: no limit; set: a name off it is refused when saved, `model_not_allowed` with its own message, and refused before any request by the speech service, the probe included; *Bağlantılar*: *Model izinli değil*). `model.thinking` (`off` by default) and `model.thinking_lanes` send `chat_template_kwargs.enable_thinking` on chat completions and responses alike; `model.extra_body` is merged into every request (no `model`, `messages`, `instructions`, `input`, `stream`, `prompt`; ≤ 4096 bytes; its key/token/secret values hidden in the audit log and `onvizitctl settings get`); an endpoint that refuses these fields with a 400 naming them gets the request again without them. `reasoning_content` / `reasoning` and responses reasoning items are never read, logged or kept; their tokens go to `onvizit_inference_model_tokens_total{kind="reasoning"}`. `model.max_output` sets a lane's `max_tokens`; empty by default, so every lane keeps its own per-request sizing (the r31-F2 extraction budgets) and a lane named there overrides only itself. Kit: `[defaults.model]` `name = ""`, `allowed_names = []`, `thinking = "off"` (`ONVIZIT_LLM_ALLOWED_NAMES`, `ONVIZIT_LLM_THINKING`). Docs: `docs/ops/install.md` › *Model name, allow list, thinking and output budgets*.
- **Story screen within 6 s** (owner decision 207; pod smoke and T2-VERIFY: the end-check `/confirmations` waited 22–37 s for the note and story lanes' 20 s): the end of the confirmations waits for the model's note and story at most `model.summary_budget_ms` (new runtime setting, 1000–60000, default 6000; registry, contract, admin text). Past it `summary_budget_cut lane=… budget_ms=… latency_ms=…` is logged and the story screen shows the signed template text made from the answers; the patient approves that and the row (öykü, patient story, approval) keeps exactly the approved text. The cut lane is not cancelled: the model's note, when it comes, is kept and the row written again with it for staff only, `_onvizit.model_note` (`origin: model`, label "Model tarafından yazılmış not. Hastanın onayladığı metin değildir.", new wording listed for sign-off), shown under the story in the admin panel's record view; it never replaces an approved text. Contract: `previsit-content.schema.json` gains the optional block. Tests: `test_summary_budget` (a 20 s note lane gives the story screen in under 7 s with the template; the approved story and the row match; the late note arrives marked).
- Model usage rows: the api's closed outcome set (`schemas.MODEL_OUTCOMES`) has the model guard's `model_not_configured` and `model_not_allowed`, as the speech service sends them; before, a usage batch holding one was refused whole (`test_model_usage::test_the_closed_sets_match_the_inference_service`). The admin panel's *Bağlantılar* test result and failure reason say both in Turkish; `metrics_used.yaml` and `docs/contracts/onprem-v1.md` list them.
- **Interactive budget, every booth request** (pod, kit 3c, thinking off: most waits over 10 s were `POST /confirmations`, 36 in 8 rounds, and `POST /answers`, each holding an extraction call with `deadline_ms=28000`, the late read of a story turn the model had not read): outside the story turn (`POST /narrative`, owner decision 159) a story reading (an owed turn's late read, a turn queued while the GPU warmed) and a reply's reading are waited for no longer than `model.interactive_budget_ms`, counted from the request's start less the 0.3 s margin; the rules' reading stands, `interactive_budget_cut lane=extraction` is logged, a story reading is merged when it comes, one per request. Routes checked: every booth route that runs the end of a step (`/answers`, `PUT /answers/{item}`, `/confirmations`, `/finish-early`, `/department`, `/mode`, `/consent`, `/ai-wait/skip`, `/red/core/stop`, `/site`, `/answerer`, `/answerer/appointment`, `/parent-check`, `/summary/edits`, `/summary/approve`, `/readback`, `/signature`, `/research`, `/done`, `/story/decision`, `GET /state`: all read the story through the same `BoothService._extract`); the planner was already budgeted in all. Tests: `test_interactive_budget_routes` (a 20 s reading: `/answers`, `/confirmations` and an edit there answer in under 4 s).
- Göz, owner decision 195 (pack revision 39, clinician role): "görme kaybı" joins the sudden vision loss alert cues (decision table `goz_hastaliklari` 0.1.2, cue "gorme kayb"), so a story saying "aniden görme kaybı oldu" (also "görme kaybım", "görmemi kaybettim") is a told red flag: asked first, and answered "Hayır" it gives the decision-148 staff line. A denied or someone else's loss of sight is not told. The pack and its translations are unchanged. Tests: `test_signoff_r39`, the göz case of the site-safety told-then-denied test.
- `onvizitctl eval` (site, kit 3c: `--lane all` stopped with "ONVIZIT_LLM_BASE_URL and ONVIZIT_LLM_MODEL are not set" with both exported): the root wrapper's `runuser … env -i` and ctl's rendering of the inference environment both dropped them, and since the model guard nothing fell back. The run now reads the endpoint as the speech service does: `model.base_url` / `model.name` / `model.api_style` / `model.thinking` / `model.thinking_lanes` / `model.extra_body` / `model.max_output` (and the other `model.*` keys) from the runtime settings and the key of `onvizitctl secrets set model.api_key`, through the api's internal endpoints; a name off `model.allowed_names` is refused (`model_not_allowed`) before any request, whatever the variables say. `ONVIZIT_LLM_BASE_URL`, `_MODEL`, `_API_KEY`, `_PROVIDER`, `_THINKING` exported in the shell win for that run; `bin/onvizitctl` hands them to the service account on a descriptor, never a command line (an install or `--upgrade` rewrites the wrapper). The table's first line and `--json` name the source (`settings` or `env`); the key and the endpoint's address are never printed (the address is still stored for the panel). Docs: `docs/ops/install.md` › *Model evals*.
- **Interactive budget, the reading of a reply** (cloud sims: the 3.5 s budget did not cover the extraction lane reading a reply's other words, whose deadline is 28 s; one answer waited 11.7 s): when the next question depends on that reading it is cut at `model.interactive_budget_ms` too (`deadline_ms` sent 0.3 s shorter, honoured by the extraction lane, fan-out included); on a cut the rules' reading stands and the api logs `interactive_budget_cut lane=extraction path=/internal/extract ...`. The reading after the story (owner decision 159) keeps its own wait. Tests: a reply reading that thinks for 20 s gives the next question in under 4 s (`test_interactive_budget`), the lane stops at the caller's `deadline_ms` (`test_extract_fanout`).
- Reader, on-site round 17 (style patients, 11 MISREADs of 458 replies, all by the deterministic reader): a colloquial denial ("olmaz öyle şey", "öyle şey olmaz", "yok öyle bir şey", "katiyen", "ne gezer", "yok canım") is a checked "no", never the "yes" its "öyle" was read as, and beside a yes it is no reading (`mixed_parts`); a question put back to the staff («Önceki raporlarım nerede, sizin sistemde yok mu?», "… kim bakacak?", a trailing "?") is a side question (`dialogue.question_back`), never an answer; a narrative about something else with a stray "vardı" / "yoktu" / "doğru" («dün bizim sokakta düğün vardı», «o zaman da çalışmıyordu doğru dürüst»; "doğru dürüst" is an idiom) is off topic (`understand.off_topic_narrative`); a change said of something else ("gözlük numaram değişti") is no yes; the last sentence opened by an explicit "Hayır"/"Evet" wins over stray words before it. When in doubt the booth asks again; a red flag never gets a yes or a no from such a reply. "ne alakası var" stays the "why are you asking?" intent. Reader code and vocabulary only; no signed content changed. Tests: `test_site_r17_reader` (the site replies, a sweep of the reader-test corpus against the earlier reader, a property test over every red-flag item) and `test_site_r17_interpret`.
- Booth errors: the en/ar/ru lines of the calm error screen and the completed-visit line are signed (owner decision 188, as drafted): each booth language shows its own lines, and a completed pre-visit never asks "start again?" in any language. Hashes pinned in `tests/unit/podFlow.test.tsx` and `docs/review/signoff-168-booth-errors.md`.
- **Model guard** (site P0 2026-12-23: the hospital's model thinks before it answers; extraction, note and story ran into their timeouts, then `schema_invalid`, then every lane's breaker opened). No built-in model name anywhere (code, kit, installer, settings defaults, docs examples): an empty `model.name` makes no model call at all (`model_not_configured`; the lanes take their rules path, *Bağlantılar* shows *Yapılandırılmadı*). `model.allowed_names` is optional (empty: no limit; set: a name off it is refused when saved, `model_not_allowed` with its own message, and refused before any request by the speech service, the probe included; *Bağlantılar*: *Model izinli değil*). `model.thinking` (`off` by default) and `model.thinking_lanes` send `chat_template_kwargs.enable_thinking` on chat completions and responses alike; `model.extra_body` is merged into every request (no `model`, `messages`, `instructions`, `input`, `stream`, `prompt`; ≤ 4096 bytes; its key/token/secret values hidden in the audit log and `onvizitctl settings get`); an endpoint that refuses these fields with a 400 naming them gets the request again without them. `reasoning_content` / `reasoning` and responses reasoning items are never read, logged or kept; their tokens go to `onvizit_inference_model_tokens_total{kind="reasoning"}`. `model.max_output` is each lane's `max_tokens` (defaults: what the lanes asked for). Kit: `[defaults.model]` `name = ""`, `allowed_names = []`, `thinking = "off"` (`ONVIZIT_LLM_ALLOWED_NAMES`, `ONVIZIT_LLM_THINKING`). Docs: `docs/ops/install.md` › *Model name, allow list, thinking and output budgets*.
- **Interactive budget** (site round 16: 18 of 553 steps waited over 10 s on the thinking model, the booth blocking on the planner's 20 s timeout): every model call the patient waits on between answers (planner, ranker, the reading of one answer, a list name, a follow-up or side reply, a translation) is cut at `model.interactive_budget_ms` (3500); the booth goes on with its rules and logs `interactive_budget_cut lane=… path=… budget_ms=… latency_ms=…` (codes and numbers only). The speech service is sent a `deadline_ms` 0.3 s shorter and stops its model call there (no breaker verdict, the slot is freed). The reading after the story (owner decision 159) and the background lanes keep their own deadlines.
- Acceptance: the "booth bundle: no staff call" row reads the installed release (`<prefix>/current/web/patient`), not only `<prefix>/web/patient`, which reported `no_bundle` on a clean install (site finding N9).
- Booth hotfix: no flash of the old screen on load (ported from PR #366 onto the kit's own booth code). Cause: the booth drew its chat-view frame and a loading card with the default settings while `GET /api/v1/booth/presentation` was on its way, so the pod painted that frame before its T.C. screen; no service worker or stale cache was involved (the gateway already sends `index.html` as `no-store`, hashed `_next/static/` files as immutable, the rest as `no-cache`). Now nothing of either view is drawn until the settings say which one runs: a boot splash in the T.C. screen's page colour (`apps/patient-web/src/booth/Boot.tsx`) is the exported page itself, its critical style is inlined in `<head>` (hash-allowed on the pod, nonce in server mode) and keeps the body in that colour while the document arrives, the stage's chunks load on it, and a session under way loads its state beside the settings and never reads them again. Only the boot gate and splash: the signed texts, the P0 fixes and the T.C. refusal line (`.sg-tcnote`) are unchanged. Tests: `tests/e2e/bootFlash.spec.ts` and `tests/static/bootFlash.spec.ts` (every painted frame of a reload at 768×1024 and 1280×800, server mode and the static export), `tests/unit/bootGate.test.tsx`, the gateway test `test_a_new_release_is_seen_at_once_and_nothing_of_the_old_one_is_kept`.
- **Read-back correction line signed** (owner decision 162): the "Düzeltmek istiyorum" card now says "Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz." under the existing line (`finish.fixDoctor`); only the Turkish is signed, so the en/ar/ru drafts stay in the dictionaries but are not shown until `FIX_DOCTOR_SIGNED` (ReadbackScreen.tsx) is flipped for their language (no extra line, never the Turkish). Same string as on claude/booth-fluid (PR #329).
- **Safety property P8, RED-rule inputs (K3E-P08, Medical Directorate ruling, decision 205)**: after "Yoruldum" or the time cap, P8 now counts every item a signed RED rule of the compiled pack reads as required, the same set P10 never cuts (`red_rule_inputs`). Random search had found the engine rightly keeping gogus_hastaliklari's `reliever_per_week` and `night_waking_per_week` (inputs of `r_reliever_failing_severe`, pack revision 18) asked, which the old P8 counted as optional. No engine or content change; nothing else is relaxed; the two falsifying examples are pinned as tests.
- Booth, owner decision 208 (#429): a spoken option is shown pressed for 1.5 s before it is sent when "what we heard" is off, so an older patient has time to see it and tap another; a new setting `voice.heard_pick_ms` (integer, 500–5000 ms, default 1500; Settings › Voice, live, the booth applies it; contract, schema and admin texts tr/en). Within that time a tap or the keyboard replaces it. Tests: `test_settings_registry`, `inputMode.test.ts`, `voiceKeys.test.tsx` (the default and a panel value).
- **Hospital row: the signed doctor-attention lines in `staff_lines`** (K3E-STAFFLINES, Medical Directorate ruling 2026-12-23; found by the pod smoke): the row's `_onvizit.staff_lines` carried only the "Yanıtlanmadı" lines, so a pack's signed "Doktor dikkatine" lines (`d_fall_hip_no_weight`, `d_anticoag_head_strike`, ...) reached the cloud staff view but never the hospital. Each `d_*` line that holds on the confirmed answers is now one entry with its own `rule_id`, the items it read and the signed text exactly as the staff view shows it, in pack order, after the Yanıtlanmadı lines and never twice; the page shows them in their own non-red "Dikkat" block (`data-block="doctor_attention"`). No level, no change to the red column or `clinicalSeverity`. Contract: `staff_lines[].rule_id` takes `d_*` (docs/contracts/onprem-v1.md, previsit-content.schema.json).
- **Story screen within 6 s** (owner decision 207; pod smoke and T2-VERIFY: the end-check `/confirmations` waited 22–37 s for the note and story lanes' 20 s): the end of the confirmations waits for the model's note and story at most `model.summary_budget_ms` (new runtime setting, 1000–60000, default 6000; registry, contract, admin text). Past it `summary_budget_cut lane=… budget_ms=… latency_ms=…` is logged and the story screen shows the signed template text made from the answers; the patient approves that and the row (öykü, patient story, approval) keeps exactly the approved text. The cut lane is not cancelled: the model's note, when it comes, is kept and the row written again with it for staff only, `_onvizit.model_note` (`origin: model`, label "Model tarafından yazılmış not. Hastanın onayladığı metin değildir.", new wording listed for sign-off), shown under the story in the admin panel's record view; it never replaces an approved text. Contract: `previsit-content.schema.json` gains the optional block. Tests: `test_summary_budget` (a 20 s note lane gives the story screen in under 7 s with the template; the approved story and the row match; the late note arrives marked).
- **Reader, red flags (site P0)**: an explicit yes to a red flag said with a time word or tense ("evet şu an da kanıyor", "evet birden konuşamadı", "var, geçen hafta", "yes yesterday but not now", en/ar/ru too) is a checked yes the patient confirms, never "episodic" or no reading (the booth asked again three times, took "Bilmiyorum" and the visit was not red). "Yes, but not now" is a yes too: no signed decision table says a past-only red flag is not red. A sweep of every red flag of every pack (293) × explicit yes × time word × the item's label: 2,266 of 13,185 replies abstained or gave nothing before, 0 now. No signed content changed.
- **Reader, safety property P6**: the round-17 "last explicit Hayır/Evet wins" rule applies only when no cue of the red flag is said: "felç. hayır" to the sudden weakness flag is never a "no" again.
- **Reader, sign-off r23**: "oğlumda epilepsi var" to the children's health question is an answer again (a child's word is never an off-topic narrative).
- **Reader, RED-rule inputs** (medical verification, kit 3e): every yes/no item any signed RED rule reads (computed from the packs: the pre-eclampsia warning signs, on_blood_thinner, …) gets the red-flag safety readings (litotes, "değil mi", "fark etmedim", a wish to die, the explicit yes with a time word, its own words before a last "hayır"), and a "no" there is never confident (the patient confirms it).
- **Reader, red flags**: "fark etmedim", "dikkat etmedim", "bakmadım", "hatırlayamadım" (did not notice / look / cannot recall) are "unknown", checked, never a no (the unknown rule and the "Yanıtlanmadı" staff line apply); "hayır fark etmedim" and "görmedim" stay as read.
- **Reader, verifier probes (kit 3e)**: on a red flag the Turkish litotes ("yok değil", "olmadı değil", "olmuyor değil", "öyle bir şey yok değil", "yok sayılmaz") is a checked yes, never a no, and the tag question "değil mi" is no answer; "yaşamak istemiyorum" / "ölmek istiyorum" is a checked yes to the self-harm thoughts question (it was a no) and never a no to another red flag; a question back to the staff is no option and no number for any item kind (the keyword lane too: "sürekli" was read for the headache duration). The explicit-yes rule lifts only an abstention the time words caused (or an inability verb, "konuşamadı"): the signed r13 and r22 readings (a bare "var" to a change question, "evet hareket ediyor" to reduced movements) stand.
- **Reader, the pod's thinking-off rounds (kit 3c)**: a Turkish number word counts only as itself or with a number's own ending ("ikidir", "beşe", "dörde"), never inside another word ("kızım dışarıda bekliyor, ona kim bakacak?" was the number 10; "onu", "birden", "altında", "yedim", "ellerim", "oturunca" were numbers too); with "bilmiyorum" in the reply a no needs a no word and an option a word of its own ("eskiden de böyleydi. bilmiyorum" was a no to the regular medicines question and "former" to smoking): else "unknown", checked. Regression tests for «olmaz öyle şey» to self_harm_thoughts (a checked no) and the question back to the staff on red flags (a side question, never a yes or no), with sweeps over every item.
- **Reader, on-site round 17 site texts** (word for word): "dün bizim sokakta düğün vardı, sabaha kadar sürdü." and "Üç ay önce geldiğimde de bu ekran vardı, …" are off-topic narratives on every plain yes/no question (a time word with a case ending, "sürdü" and "geldiğimde"/"gelişimde" frame a narrative); "Daha önceki doktorum emekli oldu dediler, kim bakacak şimdi?" is a side question with no yes beside it (a piece beside a side question answers only when it opens with yes/no or names the item or a symptom).
- Reader, on-site round 17 (style patients, 11 MISREADs of 458 replies, all by the deterministic reader): a colloquial denial ("olmaz öyle şey", "öyle şey olmaz", "yok öyle bir şey", "katiyen", "ne gezer", "yok canım") is a checked "no", never the "yes" its "öyle" was read as, and beside a yes it is no reading (`mixed_parts`); a question put back to the staff («Önceki raporlarım nerede, sizin sistemde yok mu?», "… kim bakacak?", a trailing "?") is a side question (`dialogue.question_back`), never an answer; a narrative about something else with a stray "vardı" / "yoktu" / "doğru" («dün bizim sokakta düğün vardı», «o zaman da çalışmıyordu doğru dürüst»; "doğru dürüst" is an idiom) is off topic (`understand.off_topic_narrative`); a change said of something else ("gözlük numaram değişti") is no yes; the last sentence opened by an explicit "Hayır"/"Evet" wins over stray words before it. When in doubt the booth asks again; a red flag never gets a yes or a no from such a reply. "ne alakası var" stays the "why are you asking?" intent. Reader code and vocabulary only; no signed content changed. Tests: `test_site_r17_reader` (the site replies, a sweep of the reader-test corpus against the earlier reader, a property test over every red-flag item) and `test_site_r17_interpret`.
- Booth hotfix 3b, the first screens fit any window (hospital report on kit 2b: at 960 × 960 the keypad ran off the right edge, lay over Viva and under her greeting; at 768 × 1024 the keypad lay over the T.C. title). The T.C. number, the appointments and the verification are now a grid, ported from PR #329 (walkthrough item 8): one column on a portrait or square screen (Viva, her words with the dashes, the keypad or the key; she shrinks rather than stand behind the keys), and on a landscape screen her words, the tray (with the lookup's answer) and the way out are one column beside her, so a refusal line no longer climbs into the language choice. The root size of a portrait or square screen is `min(3.1vw, 1.75vh)`; the keypad's 12 keys are 64 px or more at every size (360 × 640 included); the language choice wraps on a phone; the page scrolls rather than clipping. The consent's header no longer runs off a 360 px phone (also from #329). New check `tests/e2e/onboardingFit.spec.ts`: at 1080 × 1920, 1920 × 1080, 1280 × 800, 960 × 960, 768 × 1024 and 360 × 640, on the T.C. number (empty, typed, each lookup refusal), the appointments, the verification (each session-start refusal, "already filled") and the consent, no key or button is off the screen or over the prompt or Viva's figure, no text runs off sideways. Before: every size but 1920 × 1080 failed.
- Booth hotfix 3b: Viva no longer nods to nothing on the idle T.C. screen. The onboarding showed her `idle` state, whose clip (`idle.mp4`) dips her head and winks every 6 s; on these screens she now stands in her still pose with a slight breath (none under reduced motion). New check `tests/e2e/vivaIdle.spec.ts`: 10 s idle, no clip plays; one key press, at most one nod.
- Booth and admin panel: the orb favicon (svg, ico 16/32/48, 180 px apple-touch icon), the same files as the full stack (decision 156).
- Acceptance: the "booth bundle: no staff call" row reads the installed release (`<prefix>/current/web/patient`), not only `<prefix>/web/patient`, which reported `no_bundle` on a clean install (site finding N9).
- Booth hotfix: no flash of the old screen on load (ported from PR #366 onto the kit's own booth code). Cause: the booth drew its chat-view frame and a loading card with the default settings while `GET /api/v1/booth/presentation` was on its way, so the pod painted that frame before its T.C. screen; no service worker or stale cache was involved (the gateway already sends `index.html` as `no-store`, hashed `_next/static/` files as immutable, the rest as `no-cache`). Now nothing of either view is drawn until the settings say which one runs: a boot splash in the T.C. screen's page colour (`apps/patient-web/src/booth/Boot.tsx`) is the exported page itself, its critical style is inlined in `<head>` (hash-allowed on the pod, nonce in server mode) and keeps the body in that colour while the document arrives, the stage's chunks load on it, and a session under way loads its state beside the settings and never reads them again. Only the boot gate and splash: the signed texts, the P0 fixes and the T.C. refusal line (`.sg-tcnote`) are unchanged. Tests: `tests/e2e/bootFlash.spec.ts` and `tests/static/bootFlash.spec.ts` (every painted frame of a reload at 768×1024 and 1280×800, server mode and the static export), `tests/unit/bootGate.test.tsx`, the gateway test `test_a_new_release_is_seen_at_once_and_nothing_of_the_old_one_is_kept`.
- **Read-back correction line signed** (owner decision 162): the "Düzeltmek istiyorum" card now says "Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz." under the existing line (`finish.fixDoctor`); en/ar/ru are signed by owner decision 165 (AI-draft basis of decision 144, Arabic in the formal plural) and shown under `FIX_DOCTOR_SIGNED` (ReadbackScreen.tsx); a language switched off there shows no extra line, never the Turkish. Same string as on claude/booth-fluid (PR #329).
- Told confirmations spoken by Vida via the pod's TTS (owner decision 202): the check of what the story already told ("Anlattığınıza göre: …. Doğru mu?", "… yok, doğru mu?", the told-list check and, with pack revision 38, each item's "…söylediniz. Doğru anladım mı?") is recognised by its text in every department and language and said live by Vida in his own male on-prem voice: new setting `voices.vida.on_prem_voice` (Settings › Text to speech; empty = the speech service's default male voice, the first it lists as male; a female or unlisted voice is never used for him). The speech service keeps each line on the pod under `speaker_clip_sha256(…, "vida")` with the voice's fingerprint, so a repeat plays at once. The booth shows him speaking (his figure, or his card by voice; his mouth on the live audio's envelope comes with #377's MouthLayer) while Viva listens. Without a male voice, or with `colleague.mode: off`, the line is Vela's as before; Viva's lines are unchanged. Health row `voice.vida_on_prem` (set / default / missing) from the speech service's `GET /voice/vida`. P11: `verify_manifest.py --profile onprem` (CI now gates the on-prem profile) needs no clip of a `text_told_*` line and prints "N told lines live via Vida"; every other line still needs its clip, and a told line routed to Viva or in the cloud profile still does. Tests: `test_vida_told_tts` (two departments, no voice, no colleague), `test_vida_told_voice` (set/default/missing, cache, refused voice), `test_clipbuild` (P11 exemption), `test_health` (the row), `vidaTold.test.tsx`. Port of claude/kit-hotfix-3b c533b1d5.
- Admin panel: "Kiosk hataları" (`/kiosk-hatalari/`, beside Bağlantılar, every admin; port, without the menu badge): booth errors by reference code, filters by class, kiosk and time window, the kiosks the lookup limit held and "Bu kiosk için sınırı sıfırla" (`platform_operator` only, audited by the API).
- Booth errors, the patient side (owner decision 168, Turkish signed; port): the T.C. lines the patient can act on stay (number looks wrong, no appointment found, time ran out, the appointment is gone); every failure the patient cannot fix (too many attempts, connection, server or start failure, another department, open on another booth, the kiosk refused, anything unknown) shows one calm screen: "Şu anda devam edemiyoruz." / "Lütfen bir görevliye başvurun.", one large "Başa dön" (back to an empty number; the lookup ticket is deleted), a small "Kod: B-7K3Q" with the admin panel's reference code, and a return to the start after 30 s; no staff call, no code, count, status or English (`stage/HaltScreen.tsx`, `stage/halt.ts`). Errors no answer carries are reported by the booth to get their code. A completed pre-visit says "Bu randevu için ön görüşmeniz tamamlandı." en/ar/ru drafts are held; until signed, those screens show this kit's signed lines closest in meaning in their own language.
- Kiosk errors (port of claude/kiosk-errors, items 1 and 3): every booth error answer gets a reference code (`B-` and four Crockford base32 characters, unique per kiosk and day) as `error.reference`, and one `kiosk_error` row (kiosk, time, class, endpoint template, code, status, correlation id; never a T.C. number, an answer or patient text; migration `0034_kiosk_errors`, chained after `0027a_backfill_severity` here). A failed appointment service is recorded but its "no result" answer stays identical to "no appointment". The booth reports what no answer carries (`POST /api/v1/booth/errors`). Admin API: `GET /admin/v1/kiosk-errors`, `/summary`, and `POST /admin/v1/kiosk-errors/reset-limit` (`platform_operator` only, audited as `kiosk.lookup_limit_reset`; clears that kiosk's lookup counter, the limits stay).
- **Reader, red flags**: "fark etmedim", "dikkat etmedim", "bakmadım" (did not notice / look) are "unknown", checked, never a no (the unknown rule and the "Yanıtlanmadı" staff line apply); "hayır fark etmedim" and "görmedim" stay as read.
- **Booth: voice and keyboard never clash; options always shown when picked** (#429, pod report on kit 3c: "arayüzde ses ile klavye birbirine giriyor; seçenekleri dolduruyor ama seçenekler yok"). Causes: with "what we heard" on (RB-67, the install default) a spoken reply to a yes/no or choice question opened the field with the transcript, and the field replaced the answer keys and tiles; opening the keyboard did not drop words already heard, so after the 1.8 s pause they were sent beside the typed answer (or overwrote the field); and a socket draining after `stop` delivered its final after `reset`, so old words came back as new ones. Now one input at a time (`stage/inputMode.ts`): the keyboard, a sheet, the report or mute closes the microphone and drops what it heard (`drop` in the turn machine; `useStt.reset` ignores draining sockets); a reply to a choice question keeps its options on screen: the option it names (read by the same local rules the conversation uses, never an option not drawn) is shown pressed, with RB-67 on the words wait in the field *under* the options until "Böyle gönderin" or a tap (no keyboard sheet until the field is touched), with RB-67 off it is sent after 1 s unless a tap or the keyboard replaces it; a multi-choice tick waits for "İleri"; a reading kept for a question no longer on screen is dropped. Cards and keys of their own (scale, date, facts, department) keep "what we heard" (decision 127) with the field under them, never over them; a tap ends the listening segment (a late final for words said before it is dropped), and words a tap or the keyboard voided never reappear in a field opened since. On the T.C. keypad a key reached with Tab keeps Enter, and a tap never leaves the focus on a key (so a physical Enter after a tap looks the number up, never presses the key tapped last). The T.C. screen also takes a physical keyboard beside its keypad: digits (Arabic-Indic too), Backspace, Enter once the number is whole. No signed text changed. Tests: `inputMode.test.ts`, `voiceKeys.test.tsx`, `sttDrain.test.tsx`, e2e `voiceKeys.spec.ts` (fake microphone, stub STT, 1080 × 1920, 1920 × 1080, a phone).
- Göz, owner decision 195 (pack revision 39, clinician role): "görme kaybı" joins the sudden vision loss alert cues (decision table `goz_hastaliklari` 0.1.2, cue "gorme kayb"), so a story saying "aniden görme kaybı oldu" (also "görme kaybım", "görmemi kaybettim") is a told red flag, asked first (this line has no decision-148 staff line yet). A denied or someone else's loss of sight is not told. The pack and its translations are unchanged. Tests: `test_signoff_r39`.
- Installer ready gate (N8, site report on hotfix kit 2): in the production phase the hospital's model service refusing connections made `onvizitctl health` exit 1, so `install.sh --upgrade` never saw the new release ready, switched back and then printed "did not come back either" for the same reason, though every process of ours was ready. The gate now waits on our own processes and data only (`process.*`, `secrets`, `database`, `database.owner`, `keys`, `content`, `knowledge`: `onvizit_ctl.health.ready_gate`, also `onvizitctl health --ready`) and reads the report, never `health`'s exit code; it is judged by the new installer's helper, also after a switch back. The outside endpoints (`endpoint.model`, `.stt`, `.tts`, `.appointments`) never block the switch nor cause a rollback; one that does not answer is a WARNING block at the end (which service, since when, kept in `var/outside-services.json` with names and times only, and what the booth does meanwhile), and the install exits 0. `--require-external` (off by default) waits on them, and its rollback says it happened only because of the outside service. Rollback messages name the failing checks ("t2 is not ready: process.api unreachable"; "t1 runs again (its own processes and data are ready)" or "after the switch back, t1 is not ready: ..."). Tests: ctl gate and `health --ready`, the helper's gate, WARNING block and outage times, and an installer run in the production phase with the model down (switch, WARNING, exit 0), with `--require-external` (switched back, named) and with a release whose own processes never start (switched back, the failing process named).
- Booth hotfix: the T.C. lookup's and the session start's refusals are seen again. Their line used `.sg-note`, her notepad page's class (scene.css), and was drawn 0 px wide and transparent, so a wrong or unknown number showed nothing. The same signed texts now stand in the tray above the keys (on the confirm key's glass on the verification screen), 20 px, ink at 15:1 or white on blue at 5.3:1 (`.sg-tcnote`). No wording changed.

### Added
- Owner decision 158 (pack revision 35, clinician role, 2026-12-23): in kadın doğum a pregnant patient who says yes to a signed pre-eclampsia warning sign (sudden swelling included) and answers the week question "Bilmiyorum" is red, the same as from 20 weeks: the three `r_obs_preeclampsia_*` rules in `kadin_dogum` 0.1.8 read `gestation_weeks` ≥ 20 or `gestation_weeks` = unknown, with the same red-source label. A week never asked never counts. Translations re-pinned, no new text or clip.
- Hotfix, owner decision 155 (pack revision 34, clinician role, 2026-12-22): in kadın doğum the signed pre-eclampsia warning signs (`obs_severe_headache_vision`, `obs_upper_abdominal_pain`, `obs_sudden_swelling`, wording unchanged) make the visit red from 20 weeks of pregnancy (`gestation_weeks` ≥ 20, asked once `pregnancy` is yes): RED rules `r_obs_preeclampsia_*` in `kadin_dogum` 0.1.7 with the signed RED script; the red source names the symptom's signed label. The signs and the week are asked after the obstetric red flags, so a told red flag still comes first. Before 20 weeks or with no week the signed `y_obs_preeclampsia_symptom` still applies (non-red). Translations re-pinned, no new text or clip.
- On-prem production readiness (#349): a 53-item audit (`docs/handoff/onprem-prod-readiness.md`), the incident runbook (`docs/runbooks/incidents.md`) and a test that the migration chain has exactly one head.
- On-prem clock skew (#344): `onvizitctl health` has a `host_clock` line that measures this machine's clock against `auth.ntp_host`, else the `Date` header of the first outside service off the pod; `auth.ntp_host` may be `https://<host>[:port]` where UDP 123 is closed; the booth's T.C. lookup day follows the corrected clock.
- Viva's clips of the decision-191 child forms (the en/ar/ru child wordings of the seven revision-31 child questions): 26 new clips, 1,011 characters, her voice and settings; clip manifest 09bdbd2562aa → 9a1f8dc0eb3f. Media deltas with mouth envelopes on `media/pack`.
- Owner decision 191: the en/ar/ru child forms of the seven revision-31 child questions (`child_dehydration`, `child_dry_mouth`, `child_belly_pain`, `child_bilious_vomit`, `child_stool_blood`, `child_belly_distension`, `child_pain_migration`) in `content/overlays/answerer_wording_tr.yaml`, Arabic masculine and feminine (`child_f`), Russian "ты" with no gendered past, each with its own `approved_sha256`, signed by the clinician role on the AI drafts (native review pending); recorded in `content/packs/SIGNOFF.md`. `test_language_parity.py`: each shows its own child form in every language, a girl gets the feminine in Arabic. The 26 new lines (Viva's, 1,011 characters) need clips; not rendered.
- Merged revision 31 (main) into the en/ar/ru work (decision 144): `content/clips/manifest.json` is the three-way union of both sides' entries (853 shared, 15 of revision 31, 2,006 of this branch; no key with two different clips), `verify_manifest` clean; the answerer overlay keeps the decision-144 translations and the revision-31 child forms (decision 143). Owner decision 189 (a): the decision-144 en/ar/ru translations of the old two-part `child_dehydration` child form (split by revision 31) are removed with it, the only child form revision 31 changed; en/ar/ru sessions use the signed pack text for it and for the six new child forms until their translations (decision 189 (b), drafts with the owner) are signed.
- Russian patient buttons in gender-neutral wording (owner decision 184, AI-draft basis of decision 144): "Это всё", "Можно начинать", "Мне тяжело продолжать, давайте закончим" (stage and chat view) and the child's "Я буду отвечать на вопросы" replace "Я закончил", "Я готов", "Я устал(а)" and "…сам"; recorded in `content/phrases/SIGNOFF.md`, kept by `tests/unit/ruFeminine.test.ts`.
- e2e (decision 144): the fixture presentation serves `languages` as `settings_registry.presentation` does (the host's intro and the colleague's lines in en/ar/ru, derived from the scenario's own Turkish `host.intro_lines`), so an Arabic stage session opens with Viva's Arabic intro and its "أنا جاهز" button, as on the api; since the per-language intro (#314) the fixture had sent no Arabic intro, so `optionTiles`, `stageLayout` and `mascotClear` (the visit) never found the button in Arabic. The app is unchanged; the specs' assertions are unchanged.
- Russian: Viva and Vela speak of themselves in the feminine (owner decision 175, after decisions 164 and 172): the 20 assistant lines of `ru.ts` that said "я записал(а)", "понял", "подготовил(а)", "обновил", "расслышал" or "Готов" now say "записала", "поняла", "подготовила", "обновила", "расслышала", "Готова" (AI-draft basis of decision 144; recorded in `content/phrases/SIGNOFF.md`). `tests/unit/ruFeminine.test.ts` fails on any assistant line with a masculine-only or "(а)" past form; the patient's own buttons are left for the owner.
- Vida is a man (decisions 164, 171): the en/ar/ru intro line that names him and the ar/ru hand-over line use masculine forms, as signed; Viva's 5 clips of them re-rendered in her voice (clip manifest f23a0300be37 → 586721cdac27; the old 5 entries stay unused so the change travels as an add-only media delta); comments and docs say "his".
- Voice clips for the booth's settings lines in en/ar/ru (decision 144): Viva's three intro lines and the colleague's hand-over and return lines, 15 clips in the same voice and settings as the other 1,986 (fingerprint 008b12e1c85864c4), keyed as the booth asks for them (sha256('<lang>:' + spoken) of the presentation's per-language lines, default colleague name). Clip manifest f98fe4c387d7 → f23a0300be37 (2,854 clips); media pack f23a0300be37 and delta f98f → f23a on `media/pack`.
- All booth languages (tr, en, ar, ru), Turkish for the doctor: the pod's story read-back in en/ar/ru is always the signed template lines in that language (the doctor's note stays Turkish; `model_text.note_and_story(story_language=…)`), and the approval records the language approved, the hash of the Turkish `9900_TC` written from the same facts and the facts stated (`_onvizit.approval.language/note_sha256/fact_ids`, `story_decided`, the cloud's `summary_approved`); the patient's own free-text words reach the note, the complaint field and the staff view as said, marked "(hastanın kendi dilinde)"; speech per language (`stt.languages`, `tts.languages`, `tts.voices`: a code set for one language is never sent for a visit in another; the TTS probe lists each booth language's voice and notes one without a voice); no Turkish line reaches an en/ar/ru patient (model follow-ups Turkish visits only, the severity read-back never falls back, the booth error screen in the session language, a language missing a signed read-back line refused at startup). Audit `docs/handoff/language-coverage.md`; owner decision 144 signs the en/ar/ru open prompts and child/parent wordings on the AI drafts (`translations` in the overlays, each marked `review: ai_draft_native_review_pending`; Arabic child lines masculine or feminine by the child's recorded sex), list in `docs/review/signoff-r34-languages.md`; unit words agree with their number (CLDR plurals, `plurals.py`, the booth's receipt via `Intl.PluralRules`).
- Merged revision 31 (main) into revision 32 (examination form): `common` 0.1.16 carries both revisions' changes and no other edit; the 25 adult pack hashes of the combined packs are added as the latest rows of revision 32 in `content/packs/SIGNOFF.md` (`pediatri` keeps its revision-31 row), en/ar/ru `common` re-pinned to the combined Turkish pack (no translated text changed), the earlier revisions' pins accept revisions 31 and 32. With both, the cardiology test visit also reaches `heart_history`, which exposed that the patient panel showed an implied condition list as stored ("Yüksek tansiyon") while `/summary` shows it as the lexicon writes it ("Hipertansiyon (Yüksek tansiyon)"): the panel now renders the medicine, allergy and condition rows as the summary does (`BoothService.render_collected`, display only; `test_collected_panel.py` golden regenerated).
- Examination form, revision 32 (owner decision 140; `docs/review/signoff-r31-forms.md`): the general map `muayene-2` is signed and in use (`content/forms/muayene.yaml`): the allergies, medicines, operations, smoking and alcohol as values of their own (`_onvizit.history` on the general form, which has no field for them; a department form's own field for each filled on import, rule `facts`), the story keeping their sentences; "Diğer" (999) ticked whenever the pain-site description holds words, and the body-map regions (RB-59, #254) filling the pain-site field through a region table (a no-op without localisation data); `281008_LS` "Hayır" written for "Hiçbiri"; each answered follow-up question a sentence of `9900_TC` ("Ek soru: …") under its fact's heading; on import a general field takes the department page's own option values. Pack revision 32 (`common` 0.1.16, signed wording only): `smoking` and `fall_risk` asked of every adult again (no longer `doctor_completes`), `alcohol_use` T1; en/ar/ru re-pinned. Children are not asked smoking, alcohol or fall risk (the paediatric pack is unchanged).
- `move-kit.sh --no-media`: a kit with no media pack, for a hotfix that pins the pack the server already has (nothing downloaded, packed or copied; the kit's `install.sh` only runs `--upgrade`, without `--media`, and the installer says the installed pack is kept, or warns when it does not fit). Media parts are resumed and retried with growing waits (`curl -C - --retry 5 --retry-all-errors`), each checked against `.parts` before the join, and taken from the git blob API when the raw file host keeps failing (`docs/ops/install.md`, `scripts/tests/test_move_kit.py`).
- The orb logo in the admin panel (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit", from `@onvizit/ui/brand` (`BrandMark` static, `BrandOrb` turning, the halo and the frame guard, shared with the booth). The side bar's name is the wordmark, with the orb alone where the rail hides the words, in place of the gear tile; the pod's sign-in and the console's sign-in show the wordmark with a turning orb and a halo around the card (a shifting teal, lilac and pearl tint, a slowly morphing, uneven edge, only the band outside the card; still under reduced motion or on a slow screen). New favicon (`favicon.svg`, `favicon.ico`) and apple icon for the panel; the cloud sign-in (Keycloak theme) gets the same wordmark, favicon and a CSS halo. English labels of the panel get `lang="en"` before the first paint, so CSS uppercase never turns "Direction" into "DİRECTİON". The Vivax mark and name are unchanged.
- Read-along at the letter: every spoken line carries its letter timing with a named source. New cloud clips ask ElevenLabs `/with-timestamps` (same audio) and keep the provider's character alignment next to the clip (`<sha>.align.json`, recorded as `alignment: {source, sha256}` in the clip manifest, checked by `verify_manifest.py`, carried by `collect_clips.py` and the media pack); the r27/r28 clips, rendered without it, are backfilled offline in the bundle build by `python -m onvizit_inference.voice.align_clips` (a CTC forced aligner: torchaudio's MMS_FA model with a pure-Python Viterbi, the pod never runs it); the on-prem voice (audio only) gets a vowel-weighted Turkish estimate from the clip's length, marked `estimated`, the same in the api and the booth to the millisecond. The booth lights the word being said, the letters already said in it and the letters being said now (`ReadAlongText`, `useReadAloud`), keeps the line in the middle of the view (a jump under reduced motion, no live region), and every sentence can be tapped to read again from there: on the read-back's "Dinle", the research consent text (now read aloud, one statement a line) and the research passage (a letter-level pace guide). Research reading data (migration `0033_readalong_events`, `research_readalong.py`): per research participant and line, the wording id and text hash (none for the patient's own words), the timing source, playback start and end, pauses, replays, "read again from here" taps and scrolling ahead, held in the page and sent only after the `research` consent with the withdrawal code (403 otherwise), deleted with the record on withdrawal and retention; the admin panel's Araştırma page shows the averages per line (reading time, replays, drop-off) with a CSV export. Tests: the aligner against known letter times on pack lines, the estimate's error bound, the booth's lookup against the aligner on a shared fixture, the ±80 ms follow, reduced motion and axe (e2e), and the consent gate with a PHI canary (Postgres).
- Merged revision 31 (main) into revision 32 (examination form): `common` 0.1.16 carries both revisions' changes and no other edit; the 25 adult pack hashes of the combined packs are added as the latest rows of revision 32 in `content/packs/SIGNOFF.md` (`pediatri` keeps its revision-31 row), en/ar/ru `common` re-pinned to the combined Turkish pack (no translated text changed), the earlier revisions' pins accept revisions 31 and 32. With both, the cardiology test visit also reaches `heart_history`, which exposed that the patient panel showed an implied condition list as stored ("Yüksek tansiyon") while `/summary` shows it as the lexicon writes it ("Hipertansiyon (Yüksek tansiyon)"): the panel now renders the medicine, allergy and condition rows as the summary does (`BoothService.render_collected`, display only; `test_collected_panel.py` golden regenerated).
- Examination form, revision 32 (owner decision 140; `docs/review/signoff-r31-forms.md`): the general map `muayene-2` is signed and in use (`content/forms/muayene.yaml`): the allergies, medicines, operations, smoking and alcohol as values of their own (`_onvizit.history` on the general form, which has no field for them; a department form's own field for each filled on import, rule `facts`), the story keeping their sentences; "Diğer" (999) ticked whenever the pain-site description holds words, and the body-map regions (RB-59, #254) filling the pain-site field through a region table (a no-op without localisation data); `281008_LS` "Hayır" written for "Hiçbiri"; each answered follow-up question a sentence of `9900_TC` ("Ek soru: …") under its fact's heading; on import a general field takes the department page's own option values. Pack revision 32 (`common` 0.1.16, signed wording only): `smoking` and `fall_risk` asked of every adult again (no longer `doctor_completes`), `alcohol_use` T1; en/ar/ru re-pinned. Children are not asked smoking, alcohol or fall risk (the paediatric pack is unchanged).
- The orb logo in the admin panel (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit", from `@onvizit/ui/brand` (`BrandMark` static, `BrandOrb` turning, the halo and the frame guard, shared with the booth). The side bar's name is the wordmark, with the orb alone where the rail hides the words, in place of the gear tile; the pod's sign-in and the console's sign-in show the wordmark with a turning orb and a halo around the card (a shifting teal, lilac and pearl tint, a slowly morphing, uneven edge, only the band outside the card; still under reduced motion or on a slow screen). New favicon (`favicon.svg`, `favicon.ico`) and apple icon for the panel; the cloud sign-in (Keycloak theme) gets the same wordmark, favicon and a CSS halo. English labels of the panel get `lang="en"` before the first paint, so CSS uppercase never turns "Direction" into "DİRECTİON". The Vivax mark and name are unchanged.
- Roadmap to v1.0.0 (`docs/handoff/ROADMAP-v1.md`, the same list as issue #265): every open item in ten phases (hotfix kits, release train, owner sign-offs, media, booth, admin, safety, production readiness, on-site acceptance, release), each with its owner decisions, issue, PR or branch and state; linked from the top of the HANDOFF status board.
-- Admin "Test ve kabul" (issue 396): every `onvizitctl acceptance` and `onvizitctl drill` run is stored (`onvizit-admin acceptance record`, names, pass/fail, closed codes and times only; a row with a long number is refused) and listed with its kit, phase and rows; enrolled kiosks are listed and an operator marks the test devices (the simulations' own kiosk), audited. Migration `0034b_acceptance_runs` (`acceptance_run`, `booth_devices.is_test`).
- İzleme "Duyma uyarıları" (issue 396, #353): the booth's hearing prompts (come closer, step back, noisy room, unclear) are counted per kind and kiosk per minute (`POST /api/v1/sessions/{id}/hearing`, rollup metric `hearing`, a short kiosk tag, never an address) and drawn per hour with the counts by kind and by kiosk.
 Keyboard-first booth (on-site spec D2, D3): digits from a physical keyboard or a card reader fill the eleven T.C. boxes without a tap (Backspace deletes, Enter sends, other keys ignored; the on-screen pad still works); during the interview a printable key opens the typed answer with that character in it, the microphone and the listening pose pause while typing, Enter sends through the same reader as speech, Escape goes back to voice.
- Admin e2e: the route matrix at 360×640, 768×1024, 1280×800, 1920×1080 and 2560×1440 with axe at every width and screenshots at device scale 1, the cloud console's addresses answering 404 and the old addresses redirecting; keyboard-only flows (sign-in typed from outside the fields, ⌘K to a setting, Ctrl+S, `g` + letter, the user menu to Çıkış, the Sorular tabs) and a check that no paid-media action exists on the pod.
- Admin panel, whole-panel redesign (on-site spec 7983156093, owner decision 150): one product name, "Önvizit Yönetim"; the side menu in four groups (Bugün · Görüşmeler · İçerik · Kurulum) with the search on top (⌘K, pages and single settings), a red count of the services that are down on Bağlantılar and the pending count on Satır bildirimleri, filtered by role; "Hesabım", the shortcuts and "Çıkış" in the user menu at the top right; no banner in the chrome (the outage line and the pod's health on Genel bakış and Bağlantılar, the clock on Bağlantılar' info line); keyboard shortcuts (`?`, `g` + a letter) with a list.
- Genel bakış at `/` (the new home): what is degraded, today's visits (started, completed, abandoned), red flags today, pending line reports, certificates expiring soon and the installed version (`GET /admin/v1/about`), every tile a link, one primary action at most.
- An address that is no panel page says "Bu sayfa yok" instead of jumping to another page; the cloud console's ten screens (`page.cloud.tsx`) are no longer in the pod's static export, so their addresses answer a real 404. Soru yönetimi and Anahtarlar move into Sorular and Ayarlar; their old addresses redirect.
- Ayarlar rebuilt (spec C2): a left sub-navigation in three groups, one section at a time, two-column rows with one help line, "Teknik ayrıntı" for the key and default, the chips "yeniden başlatma ister" and "varsayılandan farklı", "Yalnızca varsayılandan farklı olanlar", one sticky save bar for every change (Ctrl/⌘+S) and a leave-page guard; keys are never shown, a "paste new" field says when each last changed and is saved with the bar.
- Sorular merged with Soru yönetimi (spec C3): tabs Sorular · Kırmızı kurallar · Ek bilgi kuralları · Ses ve video · İmza ve geçmiş, the filters "sesi eksik", "kırmızı bayraklı" and "imzasız değişiklik" (the API's `only=no_voice` and `only=red_flag`), the header counts of changes waiting for a signature and lines without a ready video; the question tree stays as the "Soru ağacı" view.
- On-site P0, paid media off on the pod: no credit banner, no "Kalanları tamamla" or "Tümünü: daha yüksek kalitede yeniden üret" anywhere; regeneration is offered only where the pod's own servers render; the API refuses a quote, a job or a form-activation plan for a paid cloud provider on-prem (`cloud_media_off`, `ONVIZIT_PAID_MEDIA` to allow it on purpose).
- Görüşmeler (spec C5): one filter bar (range presets, dates, bölüm, kırmızı) on Kayıtlar, Görüşme izleri, Katılım ve bırakma and Araştırma dışa aktarımı, kept in the address and carried by the menu's links; Kayıtlar opens on the last 24 hours at once.
- Bölüm formları (spec C4): "Yalnızca istisnalar" and the form upload in a side panel. Test hastaları: the T.C. number masked to its last four digits, "Göster" asks the API for the whole number (`POST /admin/v1/acceptance-patients/{id}/reveal`, audited) and masks it again after 30 s.
- Keyboard-first sign-in (spec D1): the first empty field has the focus, keys typed outside a field go to the next empty field (kullanıcı adı → şifre → doğrulama kodu) without losing the first character, the six-digit code sends the form by itself; the same on Hesabım's password and code forms.
- Bağlantılar redesigned by patient impact (owner's request after the on-site review; decision 150 tokens): header "hastaya etkisine göre" with the last refresh (every 30 s while the page is in use, paused when unattended so no session is kept alive), "Olay kaydı" (the persisted outage log) and "Şimdi yenile"; an impact banner only while something patient-facing is degraded ("Kiosk yedek soru sırasıyla çalışıyor. Neden: hastanenin model sunucusu ~{süre} yanıt vermiyor (sorumlu: hastane model ekibi). Bizim hizmetlerimiz çalışıyor.", since when, what patients and doctors notice, "Ekip için mesajı kopyala" with no host or key, "Ayrıntıyı aç"), else one green line; four count cards; the endpoint table with filter chips, search by name or owner, an owner line per row, a status chip with text and icon, one plain sentence, 24 hourly bars (grey: no calls) and p95, sorted hata → kontrol → çalışıyor with everything off on purpose in one expandable row (setting keys in a tooltip); a detail panel with status, last success and error, owner, what the kiosk does, "Ne yapmalı", the last calls and "Test et (istatistiğe katılmaz)" (with "Sağlık adresi anahtarı kabul etmedi (401); gerçek sorgular ayrıca izleniyor." when the health route refuses the key); plain cards for the service objectives ("Karşılanmıyor · … Neden: model erişilemiyor", "Henüz ölçülemiyor · STT 4/10 asgari"), certificates (date, days left, "Hastane BT'den yenilenmesini isteyin") and voice and video (the on-prem line, no credits or buttons); the clock as one info line ("uygulama farkı ölçüp düzeltiyor; kod reddedilirse 30 sn bekleyip yeniden deneyin; kalıcı düzeltme hastane BT'de", also the panel-wide note); 24 h figures labelled "yeniden başlatmadan beri" or "kayıt başladığından beri" when they hold less than a day; the model evaluation "model erişilebilir olduğunda çalıştırılır". Works at 360 px (the table scrolls in its box, the panel stacks; the top bar wraps); e2e with axe at 1280×800 and 360×640 (`tests/static/connections.spec.ts`).
- Bağlantılar, question-order objective (site review P0): `ranker-fallback` ("Soru sıralama") is counted on sessions from the `question_presented` picks, not on ranker calls: a session asked only in the fallback order (`static`, no ranker, plan, differential or decision-model pick) is a miss. With the model down ~9 h and the ranker off on the pod there were no ranker calls, so it read "Yeterli çağrı yok" while every patient got the fallback order.
- Bağlantılar, appointment row: a real lookup's 404 ("no appointment for this number", `lookup_no_result`) is the service's answer, recorded as a success (`onvizit_answered` request extension), so the row's state comes from real traffic where no match and a match are both healthy; with `/health` refusing the key only the probe saw it, and it is no longer counted.
- On-prem media, no paid prompts (site review P0): with both paid providers off (no cloud provider connected, or the panel's choice leaves the cloud out) `GET /admin/v1/catalogue/media/missing` says `cloud_generation: "off"` and asks no balance, and "every department at a higher quality" is refused with 403 `cloud_generation_off` ("Bulut üretimi bu kurulumda kapalıdır …"); a paid quote confirmed after the cloud went off stays `quote_outdated`; a line's on-prem render is unchanged.
- Bağlantılar, "Test et" kept out of the statistics: a probe is an active check (`onvizit_obs.endpoints.untracked`), so its calls never count towards an endpoint's state, counts or error rate in either service (the appointment row read "Hata / 401 · 100 %" from the probe alone). An appointment `/health` that refuses the key (401/403) falls back to the lookup without a number, as for 404/405, and the result carries `health_status` for the panel's line. The endpoint history is persisted (migration `0026a_endpoint_history`: `endpoint_hourly` per endpoint, clock hour and process run; `endpoint_state` with the last success, last error and outage start; `endpoint_incident`, the outage log, `GET /admin/v1/telemetry/incidents`), written every minute and on each read: each row gets 24 hourly counts (`hours`), 24 h counts and error share that survive a restart, 4xx apart from other failures (`client_errors_24h`), and its outage start and last success across restarts.
- **Signed (owner decision 162)**: the language fallback line ("Seçtiğiniz dil bu cihazda şu anda kullanılamıyor. Görüşmeye Türkçe devam ediyoruz.", en/ar/ru as AI translations on the decision 144 basis, Arabic in the formal plural) is shown (`LANGUAGE_FALLBACK_LINE_SIGNED`), and the doctor card's model-down line `DEGRADED_MODEL_NOTICE` is shown above the reason block (`data-degraded="model"`, `DEGRADED_MODEL_NOTICE_SIGNED`) for a visit that ran without the model; with either switch off the line is not shown.
- Site N7 (model service down ~45 min on site): a down endpoint says since when and for how long ("Ulaşılamıyor · 45 dk"), and a red line on every panel page while a core endpoint has failed for more than 5 minutes (`GET /admin/v1/telemetry/alerts`); a visit whose note and story lanes did not answer is flagged in its row (`_onvizit.degraded.model`) and keeps the patient's whole narrative (`_onvizit.narrative_verbatim`; the complaint field and story already held it), the doctor's card line drafted behind `DEGRADED_MODEL_NOTICE_SIGNED`; once the model is back, such visits (today's, appointment not begun, never opened by staff) get its note and story as a new revision, a few a round with the first as the probe, provenance in the write's log entry, progress on Bağlantılar (`GET /admin/v1/telemetry/backfill`).
- Site N1–N6 (on-site "Bağlantılar" findings): the api reads the speech service's lane list once (at the first lane call; the boot still calls only the database) and again after a setting changes, never calls a lane that is off (the ranker on the pod: 243 × 503 `lane_disabled` a round, one round trip a turn), and a deliberate `lane_disabled` answer (`x-onvizit-deliberate: disabled`) is never an error (N2); an endpoint's state is its failed share over five minutes (down above 50 %, "Kısmen hatalı" above 10 %, the hour or day with fewer than three calls), shown with its p95 and success share (N3); every row has an audited "Test et" (`endpoint.probed`): the appointment service's `GET /health` (never a T.C. number; the lookup without a number for a service without it), STT silence, one TTS word, the model canary, the speech service's readiness, and a booth lookup is shown on the api's appointments row (N1); the second voice server reads "Yedek (kullanılmadı)" until used (N4); paid cloud services read "Kapalı (kurum içi)" on-prem, and what is off or not set ("Yapılandırılmadı", "Kapalı", "İstek üzerine") says why in one line, the managed GPU not listed on-prem (N5); the booth offers only languages installed and switched on (pack translations, booth texts, `[booth] languages` in onvizitctl, given to both services; the bundle build fails on a missing translation), a pod start in another language goes on in Turkish (`language_fallback`), and its notice line is drafted behind `LANGUAGE_FALLBACK_LINE_SIGNED` (N6; English was unavailable on the kit because nothing set `ONVIZIT_BOOTH_LANGUAGES`, not because it was missing from the bundle); per-kiosk booth lookup limits in the panel (`lookup.kiosk_limits`, the limit stays on, defaults unchanged), and the panel's `lookup.*` limits now apply.
- Backups: the off-box copy location is an admin setting (owner decision 186). `backup.copy_to` moves into the runtime settings registry (*Ayarlar › Yedekler*, on-prem only, `platform_operator`): an absolute folder that exists on this server (another disk or a mounted share), outside `var/backups`, never a URL or a user name; empty by default, so the dumps stay on the server and the panel and `onvizitctl health` say "kopya yok: yedekler yalnızca sunucuda". The backup job reads it at every round (no restart), falls back to the bootstrap file's `[backup] copy_to` while the panel has none, and never creates a missing (unmounted) panel folder on the system disk (`copied=failed:not_a_folder`); `last.json` records `copy_source`, never the folder. New admin page **Yedekler** (`GET /admin/v1/backups`): the last backup, the copy folder and the last copy's result. The backup unit may write under `/mnt`, `/media` and `/srv`.
- Vela's cloud voice (decision 181): a new setting `voices.vela.cloud_voice_id`, by default "Meloxia - Calm Professional Narration" (9Hlhs8vhmiUvbP4rTY7C), listed as female in the voice catalogue and checked like the others (a male voice is refused); applied by inference like Viva's and Vida's.
- Vida's cloud voice (decision 176): `voices.vida.cloud_voice_id` defaults to the approved male voice "Ozzano - Multilingual Corporate Voice" (2PwDxni9MpXdYqgALrBh), listed as male in the voice catalogue, so it is accepted for Vida and refused for Viva.
- Voices chosen by each character's sex (owner decision 164): Viva is female, Vida is male and Vela is female (owner decision 172) (`onvizit_protocols.voices.CHARACTER_SEX`). Each character has a voice setting under *Settings › Voice*: `voices.viva.cloud_voice_id`, `voices.vida.cloud_voice_id` and `voices.vela.on_prem_voice` (empty = `tts.voice`). The sex of each voice comes from the voice catalogue (`onvizit_protocols/voice_catalogue.json`), and a pod lists the voices installed on it in `voices.on_prem_sexes` because the on-prem engine reports no sex. A voice of the other sex is refused when it is saved (422, with the reason in `message_tr`; `onvizitctl settings set` prints it too). Both generators refuse it as well: the cloud clip build, the catalogue's cloud renders and live speech (`voice/characters.py`), and the on-prem endpoint. The clip manifest is checked by `verify_manifest.py` and `onvizitctl verify` (`vida_voice_is_female_not_male`), and `onvizitctl acceptance` gains a `voices by sex` row (`onvizit-admin voices check`). A voice of unknown sex gives a warning, never a pass.
- Dependency scan in the kit build (#401): `build_bundle.sh` scans the kit's Python wheels (uv.lock, no dev group, our own wheels left out) with osv-scanner and the workspace's production npm packages with `pnpm audit --prod` (`scripts/bundle/dep_scan.py`), and stops on a critical or high finding that has a fixed version unless `scripts/bundle/dep-scan-allowlist.toml` accepts it with a reason and an expiry at most 366 days ahead (an expired entry accepts nothing; an unused one is listed). The report, `DEPENDENCY-SCAN.json`, is in the kit (package names, versions, advisory ids, severities, fixed versions, the allowlist's reasons; no path, host or secret) and beside the `.run` file; `--no-dep-scan` writes a `not_run` report instead (the installer tests use it). The bundle workflow installs osv-scanner 2.2.2 (pinned, SHA-256 checked), uploads the report and puts its summary in the job summary. First run (2026-12-23): no finding in the kit's scope (63 wheels, 124 npm packages), so the allowlist is empty.
- Retention rounds in `onvizitctl health` and the admin panel (#401): the api's research-record and trace/line-report rounds and the speech service's session-clip purge leave their last run in `var/run/jobs/<job>.json` (`ONVIZIT_JOB_STATE_DIR`, `onvizit_obs.jobruns`: times, outcome, counts, an error class name; no path or patient data). `onvizitctl health` has an advisory check per round, `retention.research`, `retention.traces`, `retention.session_clips`: `ok ran` (last good run, hours since, what it deleted), `warn overdue` past its period plus one hour, `warn last_round_failed`, `fail never_ran` / `never_succeeded`, `skipped not_scheduled` (the research round without the pre-visit flow); they never change the exit code. A late or failed round is a pod-health alert (kind `retention`), and *Bağlantılar* → *Sunucu durumu* lists every round's last run (*Saklama süresi işleri*). `docs/ops/install.md`: Retention rounds.
- The api's interactive docs are off in the on-prem profile (#401): `/docs`, `/redoc`, `/openapi.json` answer 404 on the pod, as they already did for the speech and metrics services' docs pages, and the speech service's `/openapi.json` is 404 on the pod too; the cloud and development keep them (schemathesis runs on `/openapi.json`). Tests in `test_onprem_boot.py` and the speech service's `test_api_docs.py`.
- Sign-off, owner decision 166 (2026-12-23): the two `boothErrors` lines #363 added beyond the sign-off list, the no-speech notice and the screen reader's last-two-digits sentence, are signed (Russian title "Я Вас не слышу", polite form capitalised) and shown; every line is now in `BOOTH_ERRORS_SIGNED` with its decision, and a line not there is never shown. Fix: the answer tray's content stands on the tray's centre, not its start edge, so while the keypad morphs into a wider state card the card never runs past the screen's edge (it did by up to 8 px at 360 px and 15 px at 768 px for the first frames of the morph).
- Sign-off, owner decision 162 (2026-12-23, clinician role): the booth's T.C. and microphone lines (`boothErrors`, 45 per language) are signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural), recorded in `docs/review/signoff-162-tc-mic.md` and pinned by hash in `tests/unit/tcErrors.test.tsx`. The two lines not on the signed list, the no-speech notice and the screen reader's last-two-digits sentence, stay drafts and are not shown (`BOOTH_ERRORS_UNSIGNED`).
- Booth T.C. and microphone error states, and the glass + squircle primitives (on-site report, items 1 and 2). Every T.C. refusal was invisible on the stage: its line used `.sg-note`, the notepad's class (0 px wide, transparent). Each outcome of the entry, the lookup and the session start (wrong length and check digits, checked on the kiosk before any lookup; not found / no appointment today / service down, which the api keeps as one `404`; rate-limited with a `Retry-After` countdown; network or TLS; api error; kiosk refused; ticket expired; appointment gone; another department; open on another kiosk; start failed; a child's appointment) is now one state in the tray (`stage/tcErrors.ts`, `TcNotice.tsx`): a short title, what to do next, and "Numarayı düzelt" / "Tekrar dene" / "Baştan yaz"; a correctable number is kept for 60 s, masked but for its last two digits. The single "Mikrofona ulaşamadım" line is split into permission denied, no device, device busy, voice consent missing (4403), relay down or closed, and no speech (`MicFault` in `hooks/useStt.ts`, `MicNotice.tsx`), each with typing offered. Codes never reach the patient: they go to the booth event log with a trace id (`lib/boothEvents.ts`, `recentBoothEvents()` for the report flow). Shared primitives `GlassButton`, `SquircleChip`, `GlassDialog` / `GlassSheet`, `GlassNotice` (`stage/GlassUi.tsx`, `glass-ui.css`): every `Dialog` is now a glass squircle with a plain scrim (no full-screen blur), `@onvizit/ui` buttons on the stage take the same look, and the stage's keys, tiles, fields, sheets and tray get the icons' superellipse corners; solid fallbacks for a weak GPU, reduced transparency and more contrast. New patient lines (tr, and en/ar/ru drafts) are under `boothErrors`, PENDING SIGN-OFF.
- The orb logo in the booth (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit" (Manrope 700), as `BrandMark` (a static SVG: the booth header, the assistant's name row, the selection tick, the icons) and `BrandOrb` (the turning CSS orb, transform only), both in `@onvizit/ui/brand` with the shared halo, palette and frame guard. It replaces the old squircle mark everywhere in the booth (`components/BrandMark.tsx` removed); new favicon (`favicon.svg`, `favicon.ico`) and apple icon. The pod's welcome: the logo arrives with "Merhaba, hoş geldiniz! Ben Viva." (the line of decision 45, in the four languages), and its orb travels to Viva and she resolves out of it (2.2 s, once per page, a tap skips it); the onboarding pages (T.C. number, the appointments, the verification, the consent) change with a 420 ms orb wipe, and have a halo with a shifting teal, lilac and pearl tint and a slowly morphing, uneven edge behind or around their card. Once the pre-visit starts there is no orb and no halo: Viva floats in the page as before. A frame guard shows the still version (a still orb, 120 ms cross-fades) when the first second's p95 frame time is over 20 ms; `prefers-reduced-motion` gives the same, and `prefers-reduced-transparency` drops the translucent layers. Kiosk acceptance: `docs/ops/kiosk-gpu.md` (`chrome://gpu` hardware compositing). The Vivax mark and name are unchanged.
- Media pairing for the site kit: the on-prem stack now carries main's clip manifest (5f82d1007a8f, #262), so its kits pair with the pack on `media/pack`. `install.sh --media` warns at the bundle check, before anything changes, when the pack was made for another clip manifest, and again when it is refused, with the pack that fits ("this kit expects media pack onvizit-media-<id>.tar; download it with scripts/ops/move-kit.sh --media <id>"; `onvizitctl media import` says the same). `scripts/ops/move-kit.sh --media <id>` downloads that pack only, from the tip of `media/pack` or the newest commit of the branch that still holds it, and the kit's `install.sh` never hands a media delta to the installer as the pack.
- On-prem fixes 5 (site retest on g20c2b547b6): the ranker stays off on the pod by design (its 0.8 s deadline is shorter than the pod model's answers; `ONVIZIT_RANKER_ENABLED`), and the api now reads the speech service's lane list (`GET /internal/models`, once a minute) and calls neither the ranker nor its plan while it is off; a `lane_disabled` answer is the outcome `disabled` (INFO), never http_5xx or `lane_failed`. The note and story guards: the identifier check ignores tokens that are the note's own reporting words or a cited label's words ("Hasta …" for a made-up "Ornek Hasta", "ateşi" for a surname Ateş; the model never sees a name), and the term and qualifier checks read the vowel-dropped forms of karın, omuz, göğüs, boyun, ağız, alın, oğul ("karnım" grounds "karın"). Signed guards otherwise unchanged. `evals/datasets/grounding_drafts.yaml`: 23 drafts in the pod model's style; keep rate 6/15 before, 15/15 after, all 8 planted drafts still dropped. The acceptance patient's default name is "Deneme Kabuloğlu" (not "Test Hasta"). A pre-visit note or story cut by `ONVIZIT_PREVISIT_TEXT_DEADLINE_S` now has its `inference_call … detail=previsit_deadline` line in api.log.
- On-prem fixes 4 (site report on gd5fc929e94): the speech service is given the release's `ONVIZIT_PACKS_DIR` and `ONVIZIT_LEXICON_DIR` like the api (it had none, and extraction answered 500 when the body-site lexicon was looked for relative to its working directory), and `default_lexicon_dir()` finds `<release>/knowledge/content/lexicon` from the installed code or the interpreter, never from the working directory. Each service loads its lexicons at start and logs `content_unreadable` (file, error class); `onvizitctl health` runs each content-loading process's self-check (`python -m onvizit_protocols.content_check`) with that process's environment from `/` and fails with `content_unreadable` (service, file). Any unhandled error in the speech service is one ERROR line (`unhandled_exception`: path, error class, file:line:function) with the frames-only traceback; a lane's 5xx is `lane_failed` (lane, status, closed code); a call refused before reaching the model (`model_call_refused`: open breaker, full queue) and a breaker that opens (`model_breaker_opened`) are logged. Installer test: the self-check from another working directory, with and without the folder variables. The speech service's application log handler writes to stderr as it is at each line (a stream kept from an earlier start made logging print its own error report, with the message of the exception being handled), redacts a copy of each record and drops an unwritable line with a fixed notice; its lines carry error classes and file:line:function only.
- On-prem fixes 3 (site retest): extraction is no longer cut at 7 s on the pod (the fan-out deadline `ONVIZIT_EXTRACT_FANOUT_DEADLINE_MS` defaults to 0, so each chunk has `model.timeout_ms.extraction`, and a lane's own key wins over a shorter `model.timeout_ms.interactive`), and a `partial` extraction is a MEDLOG response. A note or story the guards replaced entirely is the outcome `rejected` with `schema_valid` true (it fitted its schema), a sentence that is only too long no longer counts towards the 30 % share that voids the others, a wrapped closed choice gets at least 32 output tokens, and the guards' codes are logged (`text_sentences_rejected`, `extraction_chunks_late`). The api logs each lane call (`inference_call`: lane, path, deadline_ms, outcome, latency, degraded) and each note and story text (`model_text`: outcome, mode, JSON pointer and check, guard codes) in `var/log/api.log`, never text. An end-to-end test runs the api's client against the speech service and a vLLM-style server (two answers at a time, 4 s extraction, 6 s note and story).
- On-prem fixes 2 (site report on the adapters kit): endpoint addresses (`*.url`) may be host names that resolve to loopback, RFC 1918 or ULA addresses only, checked when set and on every connection (resolved, every address checked, connected to a checked address with SNI, the `Host` header and certificate verification on the name; `onvizit_obs.onnet`), with an optional `[network] allowed_hosts` list of exact names in the bootstrap file. The `chat_completions` lanes send OpenAI fields only: structured output as `response_format` `json_schema` (strict; a closed choice as `{"answer": ...}`) instead of the vLLM-only `structured_outputs`, a schema without keywords guided decoding refuses (`uniqueItems`, the planner's, gave a 400 in ~0.1 s), a step down to `json_object` or the schema in the prompt after a 400 (`model.json_mode`), fenced and `<think>` answers unwrapped before validation, and the note and story keep an answer whose one over-long sentence the guards drop. Per-lane model timeouts `model.timeout_ms.planner` (20000), `.extraction` (25000) and `.summary` (45000), sized for a ~6 s model; the api waits for each lane its timeout plus 3 s instead of a fixed 8 s (extraction timed out at the api first), and a caller's own short deadline (the ranker's) no longer counts against the endpoint's breaker. Each model call is one log line in `var/log/inference.log` (`model_call`: lane, JSON mode, HTTP status, error class, latency, attempts; `model_schema_invalid`: JSON pointer and keyword; never text). `onvizitctl health` checks `endpoint.model/stt/tts/appointments` as the live settings table has them (`source=settings`). `secrets set` / `settings set --from-file` is opened by the machine's `onvizitctl` as the invoking user (root's 0600 file works) and handed over as `--from-file -`. `auth clock-offset --from-ntp|--from-browser` takes `--yes`, and the prompt reads `y` or `yes`, typed or piped. `docs/ops/install.md`: what each lane sends, host names, the new keys.
- On-prem adapters: the appointment service is bridged by settings when its shape differs from the canonical one (contract section 5.1, "Services of another shape"; *Ayarlar → Randevu servisi*): `appointments.auth_header` and `appointments.auth_prefix` (the key stays the write-only `appointments.api_key`), `appointments.request_template` (a JSON body with `{tc}`, `{date}`, `{date_fmt:<strftime>}`), `appointments.method` (`POST`/`GET`, the number never in the address), `appointments.patient_scope` (patient fields inside each appointment, the root as fallback), `appointments.date_formats`, `appointments.doctor_optional` and `appointments.synthesize_id` (a stable `OV1-` SHA-256 id of number, day, time and department, no number in clear, so one row per appointment holds). Every default is the canonical shape; a panel change of one key keeps the start values of the others. A 400/405/415/422 answer is the new outcome `request_rejected`, and `/healthz/profile` names the configuration fault (`appointments_fault`: `auth`, `request`, `response`); the connection test sends the configured method, header and body without a number. The panel takes nested JSON for an object setting with no value limit. `onvizitctl settings get|set <key> [value|--from-file]` sets runtime settings from the shell with the panel's checks and audit row (realm `local-cli`), and `onvizitctl secrets set <name>` writes the panel's secret store for a dotted name. `onvizitctl auth clock-offset --from-ntp [HOST]` measures the offset from a time server (SNTP, UDP 123, standard library) and applies it after a typed `yes`; with `[auth] ntp_host` the API measures it at start and hourly, takes it when it differs by more than 5 s (bounded ±3600, logged, audited as `auth.clock_offset`), keeps the last value when the server fails, and `/admin/v1/auth/info` and `onvizitctl health` show the source (`none`, `bootstrap`, `ntp`). `docs/ops/install.md`: the appointment service by settings, settings from the shell, the offset from the time server.
- Admin panel redesign, owner decision 150 (`docs/design/admin-redesign-150.md`; rules adapted from unslop by Damir Sokolovsky (@heydamir), CC BY 4.0). Tokens and shell: one graphite ramp with three text roles (AA, light and dark: the on-prem panel follows the system appearance), the brand blue as the only accent (no indigo, no colour wash), Manrope at 400/500/600 in sentence case, mono tabular figures, squircle radii 6/10/16/22, 32 px controls and 40 px rows, a status dot and a word instead of filled pills, one motion curve and no hover lift; liquid glass only on floating layers through one `Glass` surface (top bar, drawers, menus, tooltips; solid with reduced transparency or more contrast), data on solid plates; the Önvizit mark in the sidebar and on the sign-in card, the account and "Çıkış" in a menu in the sidebar's footer, the language as "TR EN" in the glass top bar. İzleme: one strip of four figures, each compared with the period just before (read again from the same series, nothing invented), one main visits chart (this period against the previous one, keyboard tooltip and a table view) beside the endpoints and the latest events, ranked lists for model latency, error rates, endpoint health and the media queue, a stacked bar for completion. Bağlantılar: a mono table with a 24-hour strip of half-hour ticks per endpoint (from `GET /admin/v1/endpoints/calls`), and a glass drawer on a row (figures, a 15-minute bar strip, the latest calls, "Tüm çağrılar"). Sorular: a dense department list with search, counted filter segments, a selection bar, a "Toplu işlem" menu with the scope's counts and a "Sütunlar" menu, 25 rows a page; `GET /admin/v1/catalogue/departments/{d}/questions` now returns `counts` (rows of each filter among the searched rows). Covered by `tests/static/redesign.spec.ts` (axe, overlap, target size and sideways scroll at 768/1280/1920 px in light and dark, keyboard in the drawer and menus, reduced transparency).
- Admin panel long lists and responsive pages (owner item 14, points 2 and 3; `apps/ops-web`). One shared table, `src/components/data/DataTable.tsx` (pure rules in `tableModel.ts`): an in-page search (Turkish letters and case ignored), per-column filters, header sorting, a header and first column that stick inside the table's own scroller (the page never scrolls sideways), pages of 25/50/100 or all with a count ("96 bölümden 1–25"), rows past 60 drawn a window at a time, saved filters and row density kept in this browser, CSV of the matching rows (RFC 4180 with a byte-order mark, formula cells defused; off for pre-visit rows, test patients, traces and the access review, which keep their audited exports), a row opening a side drawer, and bulk actions with a confirmation where they make sense. It replaces the tables of ICD versions (bulk delete), Bölüm formları (bulk route to a pack, bulk activate the newest form), Bölüm eşlemesi (bulk remove), Sorular (selection kept for the media renewal), Kayıtlar (server pages, drawer with the way to the whole row), Satır bildirimleri (bulk handled / reopen), Hesaplar (bulk end sessions), Test hastaları (bulk remove), Görüşme izleri and the console's Erişim review. Ayarlar: a left sub-navigation per registry group (one group at a time, "Tüm ayarlar", "Yeniden başlatma gerektirenler"; the address fragment names the group), a search across every group, "Yalnızca değiştirilenleri göster", and the settings that apply at a restart set apart under their own heading; drafts survive a change of group. Every page reflows from 360 to 2560 px (`src/app/responsive.css`, container queries on the page column). `tests/static/routes.spec.ts` checks every panel route and the sign-in page at 360×640, 768×1024, 1280×800 and 1920×1080: no page-level sideways scroll, no overlapping controls, no target under 24 px, axe at 360 and 1280, no CSP violation, and a 2x screenshot of each.
- Admin panel monitoring without a monitoring server (migration `0027_monitoring`): the api writes per-minute rollups (`metric_rollup`, counts and durations only, kept `ONVIZIT_METRICS_RETENTION_DAYS`, default 90) from its own counters, both services' outbound calls, the model pool's usage rows and the media queue, read back by `GET /admin/v1/metrics/series?metric=…&from=…&to=…&step=…` (and `/admin/v1/metrics/catalog`). New page İzleme › Gösterge paneli (`/izleme/`, the panel's landing page): visits per hour/day, completion vs drop-off, per-lane model latency p50/p95 (extraction, planner, judge, story, note), answer → next question p50/p95 (new histogram `onvizit_api_answer_next_question_seconds`), error rates per lane/endpoint/route, the red count (no yellow or green anywhere), endpoint health (model, STT, TTS, appointments) and the media render queue; time range 1 h / 24 h / 7 d / 30 d / custom, auto-refresh off / 30 s / 1 min / 5 min (paused after 5 minutes without input so an unattended panel still signs out); the bundled SVG charts with one validated palette, a legend, tooltips and a table view. Endpoint drill-down: `endpoint_call` keeps 7 days (at most `ONVIZIT_ENDPOINT_CALLS_MAX_ROWS`) of every call of both services and of the api's own routes (method, route label, parameter names, status, length, size, retry, the lane or step that called, error code, request and error body shapes, never a value), read by `GET /admin/v1/endpoints/calls?endpoint=…&status=…&route=…&from=…&to=…` with a timeline; Bağlantılar shows it in a tab with filters and a per-endpoint timeline chart. Navigation in five collapsible groups (İzleme, Klinik içerik, Kayıtlar, Test ve kabul (badged, with a test band on its pages), Sistem), the open groups remembered; new pages Hizmet hedefleri, Bölüm eşlemesi, Değerlendirme çalıştırmaları and Anahtarlar split out of Bağlantılar, Bölüm formları and Ayarlar; every warning (plain HTTP, clock skew, missing media, question alerts) in one notifications list behind a bell instead of stacked banners; a responsive shell (sidebar ≥ 1280 px, rail of icons 768–1279 px, drawer below, checked 360–2560 px) with its breakpoints in `apps/ops-web/src/layout/breakpoints.ts`. The pod's pre-visit that reached its end now counts as completed in `onvizit_sessions_completed_total` (it has no signature).
- The orb logo in the admin panel (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit", from `@onvizit/ui/brand` (`BrandMark` static, `BrandOrb` turning, the halo and the frame guard, shared with the booth). The side bar's name is the wordmark, with the orb alone where the rail hides the words, in place of the gear tile; the pod's sign-in and the console's sign-in show the wordmark with a turning orb and a halo around the card (a shifting teal, lilac and pearl tint, a slowly morphing, uneven edge, only the band outside the card; still under reduced motion or on a slow screen). New favicon (`favicon.svg`, `favicon.ico`) and apple icon for the panel; the cloud sign-in (Keycloak theme) gets the same wordmark, favicon and a CSS halo. English labels of the panel get `lang="en"` before the first paint, so CSS uppercase never turns "Direction" into "DİRECTİON". The Vivax mark and name are unchanged.
- Revision 31 applied (owner decision 134, all eleven items of `docs/review/signoff-r31.md` as recommended): pediatri `child_belly` (the told "Çocuğunuzun karnı ağrıyor mu?" asks green vomit and a swollen belly, RED with `s_red_child`, blood in the stool and a pain that moved to the lower right, YELLOW; unknown joins `y_child_red_flag_unknown`); the child RED core closes with the signed "Hasta hakkında eklemek istediğiniz başka bir şey var mı?"; the relative's `fever_present` line (dahiliye, enfeksiyon, uroloji); the ortopedi back module in fiziksel_tip_rehabilitasyon; "evet merdivende" to an at-rest question abstains and is asked again; `child_dehydration` split into the urine question and `child_dry_mouth` (both RED, "çişi normal" a checked no); the `alcohol_use` and `severity_verbal` reader words; no follow prompt 1 after a story red flag; the family counts T2; the allergy question's own reason. Versions bumped (pediatri 0.1.3, common_cocuk 0.1.8, common 0.1.16, dahiliye 0.1.12, enfeksiyon_hastaliklari 0.1.5, uroloji 0.1.13, fiziksel_tip_rehabilitasyon 0.1.2), SIGNOFF.md revision 31 with the new hashes, en/ar/ru re-pinned (new lines AI drafts, native review pending). Eight new Turkish lines need clips (verify_manifest lists them). Decision 143: blood in the stool stays a T0 question (YELLOW, not a red flag), and the seven new or split paediatric questions have signed child ("sen") forms in the answerer overlay (a child hears them, a parent the "siz" text; they need clips too). Tests: `test_signoff_r31.py`, `test_r31_reader.py`, `test_r31_flow.py`; the earlier revisions' pins accept revision 31.
- The open sim findings of `docs/handoff/sim-review-r30.md` (c), round 31: fixed in code with booth-level tests (`services/api/tests/test_r31_flow.py`, protocols `test_r31_reader.py`): R7 "aşıları tam" is the signed "Evet, tam" for the parent's check (a missing vaccine "Eksik aşısı var"; a negated reply stays unread), N17 "biraz halsiz ama oynuyor" to the drowsy-child red flag is a checked "no" (never beside a strong drowsy word), M5 a bare "yok" to the RED core's closing question is left out of the staff RED text, M3 the off-topic redirect is no longer followed by a second "Şimdi sorumuza dönelim." (booth). D1 and N3 were already fixed (tests named in the draft). Owner draft, not signed: `docs/review/signoff-r31.md` (R3 child belly red flags and the child core's closing question, R9, N18, M2, L1, R6, R10, N6, D6, M4: exact Turkish lines, signed wording reused where it fits, the smallest rule change each), with the status of every open finding (S11, N7, N8 won't fix with the reason; N5 a media-pack job; N14 to N16, M1, M6 to M9 and S9 still open in code).
- Issue 15, the 10-kiosk load test rerun and its bottleneck: the engine's replay derived the frontier after every event from the first one, three or four times a turn, so a turn's cost grew with the visit (about 240 ms a replay at 69 events, 55 % of the API's CPU). `SessionEngine` now resumes a replay from the end of the last replay of the same events (keyed by their digest, a copy of its state, 256 kept, a reloaded pack starts again): equal to a replay from the first event for every prefix (`test_engine_resume.py`, and the whole protocols suite with it). The consent scopes are read once per transaction and the projection row once after its upsert. Back to back on the shared 4-core build machine at 10 kiosks: API CPU per request 175 → 71 ms, throughput 2.7 → 6.7 req/s, `answers` p50 3221 → 962 ms and p95 5082 → 1644 ms (p95 1432 ms at a quieter moment; still over the 1 s target on this machine, which other jobs kept at a load average of 12 to 24). No lock waits and no per-turn content loads were found. `services/api/tests/load_pod.py` serves the on-prem API for `scripts/ops/load_test.py` on any machine with Postgres, with an optional model double of N slots (`--model-slots 2 --model-ms 900 --queue-ms 1500`). `docs/runbooks/load-test.md`: the run, the profile, and the SLO with the on-site model's two slots (the inference pool's interactive-first queue, 1.5 s bound and rules fallback, contract section 6.2; set `model.max_parallel = 2`).
- RB-64b, the word lit while the story is read: on the story screen the word the voice has reached is highlighted in the sheet, followed by the clip's own position (so at the patient's voice speed, and when it changes mid-line), the words shared out over the clip by their syllables and the pause after them (the hospital's speech service answers with audio only); at the research table a reading guide lights each word at its time, from `POST /sessions/{id}/research/story-align` over the length the sentence takes at the patient's voice speed (one request a take, the same sharing in the booth when the api does not answer). Without a clip position or a guide the sentence is marked whole, as before. The api's proportional alignment (stored timings and `story-align`) now weighs words by syllables and pauses instead of letters (`apps/patient-web/src/stage/readAlong.ts` mirrors it). Covered by `tests/unit/readAlong.test.ts`, `sceneWords.test.tsx` (now waits for the take's subscription, which raced in CI), `tests/e2e/scene.spec.ts` (a stub voice at 0.8: the lit word moves forward in step with the clip) and `test_research_timing.py`.
- Kiosk access without certificates (`docs/handoff/kiosk-access.md`, five steps): the booth gateway also serves plain HTTP on `127.0.0.1:8080` only (`access.booth_loopback_port`, `--loopback-http-port`, 0 turns it off; a non-loopback bind is refused, the admin panel never has one), and each kiosk keeps an SSH local forward to it and opens `http://localhost:8080`, a secure context in Chrome, Edge, Safari and Firefox, so the microphone works with nothing to trust. `scripts/kiosk/setup-kiosk.ps1` / `setup-kiosk.sh` set a kiosk up in one run (its own ed25519 key, the tunnel and the booth at every login, a desktop shortcut, the one line to run on the pod); the tunnel learns the pod's host key at the first connection (`accept-new`) and opens Chrome or Edge in kiosk mode only once the forward answers. `onvizitctl kiosk add|list|remove` writes the kiosk's restricted `authorized_keys` line (`restrict,port-forwarding,permitopen="127.0.0.1:8080",command="/bin/false"`, owner and mode kept for sshd). On that path the API sets the booth and device cookies without `Secure` and without the `__Host-` name (marked by the gateway with `X-Onvizit-Listener`, believed from a loopback peer only), which also makes the plain-HTTP scheme keep its booth cookie, and counts the per-kiosk lookup limits by a random per-browser `onvizit_kiosk` label, since every tunnelled kiosk comes from the pod's own address. `--public-booth-url http://localhost:8080` gives links whose microphone needs no flag; the direct port without a certificate (`--unsafely-treat-insecure-origin-as-secure` with `--user-data-dir`) is the documented fallback, and the kit CA is optional.
- move-kit takes the media pack named after the install file's clip manifest (`BUNDLE.json` in the `.run`). Branch `media/pack` keeps the current pack and the one before, plus deltas, so the first file by name is no longer the right one. A kit with no matching pack is not made.
- Body map, the approved design in the booth (owner decision 135, prototype r8 with the redrawn hands): one original line drawing of the figure, front and back (a child's proportions in a paediatric visit), replacing the vendored react-body-map outline; a tap on the whole figure zooms the camera into the head, the chest or upper back, the abdomen or low back, an arm, a hand (palm and back views) or a leg, and a foot (top and sole; the inner and outer side views are drawn and wait for their words); a halo outside the outline snaps to the nearest region, "which one?" offers the choices near a small region's edge or on the midline (the middle of the low back between its sides), a repeat tap right after a zoom is taken as the first tap, a second tap never removes a pick (the chip's × does), a sideways swipe turns the figure, a pick shows on the whole figure as its whole part striped, the patient's right is on the viewer's left from the front in every view and never mirrored for Arabic; Liquid Glass controls with a solid fallback; every region a checkbox for the keyboard. Regions a question does not offer are greyed; the finer hand parts record as the signed booth regions (el_tenar → basparmak, el_hipotenar → el_avuc, the fingers → parmaklar). Review fixes: the neck's two sides drawn, the sole's outer edge part of the sole, the face lines a few units apart, the middle of the low back a key. Phone proof (tests/e2e/bodyMapCoverage.spec.ts): every point inside the drawing and within 24 px of it hits a region, every target at least 56 px. The finer hand names and the words around them (decision 142, Turkish and Arabic) are a block of the localisation overlay signed on its own (`body_map_words`, not part of the overlay's hash), shipped unsigned until the owner's signature is recorded there (docs/review/signoff-r33-bodymap.md); until then the map shows the signed broader names. On a phone or a tablet the host steps aside while the map is up (Vela asks) and the question is set smaller.
- Kit: old releases go and the kit ships only what the server runs. After a healthy `install.sh --upgrade` (every process ready, health ok) `onvizitctl release prune --keep 1` keeps the new release and exactly one previous one (the rollback target) and removes older release folders with their venvs, half-copied releases, unpacked bundles a cut-off `.run` left in `/var/tmp`, `etc/.check-*.toml`, an interrupted media import and the pip cache; never `etc/`, `var/pgdata`, `var/objects`, `var/media`, `var/backups`, `var/log` or the database. A failed health check keeps everything and leaves `previous` on the release that ran before. New `onvizitctl release list | prune [--keep N] [--dry-run] | rollback [--to V]` (prune and rollback audited in `var/log/release-audit.jsonl`, refused while an installer runs); `install.sh --rollback --to V`; `--remove-kit` deletes the `.run`, the media pack, their checksums and an `onvizit-kit-<v>` folder and tar after a healthy run; `install-state` records the service account, unit and command folders so a later rollback finds them. The bundle loses the Python runtime's Tcl/Tk, headers, static and shared libpython, pip, 2to3, pydoc topics, terminfo and test modules, and uv's `.gitignore` (CI-sized bundle: 97.3 MB / 4,627 files to 80.7 MB / 1,813 files; unpacked 178.6 MB to 126.3 MB) and gains the operator guides (`docs/`: on-prem runbook, kiosk access, admin sign-in); `bundle_tools.py contents` (allow/deny list: tests, fixtures, sourcemaps, TypeScript, node and dev packages, caches, cloud-only config, media packs) fails the build when a dev-only path comes back. `move-kit.sh` packs only the media pack the install file pins and refuses a second install file. First dead-code sweep listed in `docs/handoff/dead-code.md`.
- Error localisation: one step taxonomy for the visit (booth screen, gateway, api route, engine stage, inference lane, adapter, database write) traced with W3C `traceparent`/`tracestate` across booth, api and speech service; gatekeeper verifiers at every stage boundary (contract route and body, adapter wire fields, adapter vs settings, lane output schema, extraction schema and current turn, merge accounting, severity red/non_red, TTS audio, log reachable) that never block and mark the step a trace broke at, later errors linking to it; PHI-free spans of failed traces in `step_spans` (migration `0032_step_spans`, 14 days, 200 000 rows), grouped by origin step, check and error class; the admin panel's *Hata kaynağı* page and `onvizitctl trace explain <trace-id>`. Research and ranking: `docs/handoff/error-localisation-research.md`; contract section 17.
- Answer cards, round 14 (the owner: the patient makes the pictures AND the text bigger): a larger size step never shows a smaller picture. The cards foresee every step's room (useStageLayout.ts gives `--opt-ref0..2`, the reference question scaled by the step, and `--opt-free0..2`, how far her figure may still give way) and take, per step, the largest picture every larger step can still match (`stepWells`); at a larger step she gives way first (`--opt-give`, down to her smallest whole figure on a phone, tablet or portrait kiosk), then fewer columns and whole rows under "Diğer seçenekler" take the rest; four answers or fewer still always show. The tray stands at the reference question's room while her words fit it, so it no longer resizes (and lays out every frame) while a lead line and the question come in after a tap (CI's iconMotion layout count). Picture area per step, normal / large / largest (px): phone 85 / 88 / 95, tablet 89 / 91 / 97, portrait kiosk 184 / 212 / 239, 1366x768 180 / 184 / 190, 1920x1080 258 / 261 / 267.
- Answer cards, round 13 (review of round 12): on the landscape kiosk she stands smaller at the inline start, whole beside the cards (78 vh, her torso clear of the column), and the content column takes the rest of the screen: the question at its top under the top band, the answers in one row of four under it (four columns at every size step) and the keys at the bottom; the card is the tallest that fits that row with the "Diğer seçenekler" bar's room, its picture area at most as tall as it is wide (1920x1080: 338x426 px cards, a 307 px picture area; 1366x768: 240x303). One card height per screen and size step on every question and in both scripts: the cards are sized from the room a reference question (a lead line and two lines) leaves, not the question on screen, the names keep two Arabic-size lines' room whatever their own size, and a longer question no longer shrinks its pictures to bring in more rows (whole rows and the bar; four answers or fewer still always show). The size sheet no longer cuts the question to one line on a phone or portrait screen. The top band keeps clear of the logo with the size key (three or four round controls). Merged main (RB-61/62 scenes and notepad): the summary sheet keeps the one size control, her notepad its reading speed and the way to finish early; the answer cards' scroll box and bar rules are scoped to the cards (the notepad has its own `.sg-scroll` and `.sg-more`). A picture area is never under 48 px.
- Answer cards, round 12 (review of round 11): no card is ever shown cut: the pictures give way first (the picture area shrinks, `--pf`), so a question of four answers or fewer always shows all of them; past that the box shows whole rows only under the "Diğer seçenekler" bar. Three columns on the tablet and the portrait kiosk at the designed size (two at a larger step and on a phone), so five answers fit there. Every name keeps two lines' room at the Arabic size, so a card has one height per screen and step in both scripts. Pictures a little larger in their area (optical size 0.62). "Hiçbiri" / "Diğer" / "Bilmiyorum" marks are quiet flat discs (no emboss, no shadow). One key radius (`--r-key`, 1 rem) for "Yazarak yanıtla", Devam and the "Diğer seçenekler" bar, which is now a white key like "Yazarak yanıtla"; a key's name never wraps (each key as wide as its name, stacked full width only where the two do not fit). Size sheet: the current stop is named under the bars ("Normal" / "Büyük" / "En büyük", draft, awaiting the owner; Arabic "عادي" / "كبير" / "الأكبر"), the row name keeps two lines' room so the bars never move, the −/+ keys stay inside the sheet, and the sample is a real answer card ("Hap" with its picture). The review shots take `CARD_SHOT_DSF` and shoot the size control at all three stops on the phone and the portrait kiosk.
- Answer cards, round 11 (the owner: the buttons' sizing and shapes; neither the 2+1-centred grid nor one card per row): the columns come from the screen alone (two on a phone, a tablet and the portrait kiosk, three, or four on a very wide screen, beside her on the landscape kiosk), the same in Turkish and Arabic and never more at a larger size step; the picture area has one height per screen and step and grows with the "Yazı ve resim boyutu" step by the text's own factor (1 / 1.15 / 1.3), so a larger setting never shrinks a picture; names take at most two balanced lines, top-aligned, every name in full ink (no grey "Bilmiyorum"); an odd count leaves the end of the last row empty (no centred orphan, no keyboard filler card); "Yazarak yanıtla" is one key with its keyboard picture and its name under the grid on every question, the same shape and height as Devam; rows that do not fit scroll under a labelled bar ("Diğer seçenekler"), no card faded; her figure has one size per screen and step while the cards are up, the cards sit right under her (or under the question, beside her) and the keys at the bottom; "Hiçbiri" / "Diğer" / "Bilmiyorum" marks are pebbles at the pictures' size in ink; "Düzenli" / "Düzensiz" get the calendar pictures; the chosen check sits over the card's corner, outside the picture; Arabic names a step larger. The size sheet: round −/+ keys (4 rem), larger step meters, a live sample card, no repeated title.
- Answer cards (RB-68 round 9, the owner's note on sizes and shapes): every answer of a one- or many-choice question is the same card, the picture area above and the name below inside it, with one corner radius, padding and picture area; "Hiçbiri", "Diğer" and "Bilmiyorum" are the same card with a neutral mark ("Bilmiyorum" moves from its capsule into the grid). One grid of equal columns and rows (the grid's own box scrolls, so the rows are never squeezed): two per row on a phone, a tablet and the portrait kiosk, three or four on the landscape kiosk; an odd last card stays at the start of its row; the name always has room for two lines and is never cut; larger text keeps two columns with taller cards; the end of the grid fades while it can scroll. The keyboard key and Devam below use the cards' radius and surface. The patient's size is ONE control ("Yazı boyutu" −/+ with three stop dots) that moves the text and the pictures together; the separate picture control and `stage.icon_size_control` are removed. Round 10 (the owner: neither layout was right): the grid fits the room it has (the largest pictures that let every card show, then more columns, then her smallest figure, then slightly smaller names, and only then whole rows that scroll with the next peeking under a fade and a "more" chevron in a strip of its own); no hole in the last row (a row one short takes the keyboard "Yazarak yanıtla" as its last card); white cards on the page with no tray behind them; every picture brought to one optical size (`iconBoxes.ts`, `tools/icons/icon_boxes.py`); a neutral disc at the same size for cards with no picture (the name's first letter where there is no mark); one accent border and a filled check for the chosen card; a round size key in the top band with the signed "Yazı ve resim boyutu" (decision 129) and the speech rate, each showing its value.
- Option icons: the one- and many-choice tiles of the booth stage show a soft 3D object over the label where the option has an honest picture (58 bundled icons, Microsoft Fluent Emoji 3D, MIT licence beside them in `public/stage/icons/`, 128 px WebP, 212 KB in all, nothing fetched at runtime), mapped by signed option code in `apps/patient-web/src/stage/optionIcons.ts` (UI only, no text or pack change): medicines and treatments, allergens, symptoms (nausea, vomiting, sweating, palpitations, fatigue, sleep, appetite ...), burning and squeezing pain, habits (smoking, alcohol), positions and daily activities. 58 of the 231 signed codes have a picture; body sites wait for the body map, and amounts, times, sides, blood groups and conditions with no fair object keep the clean bead (a set that shows any picture gives its other tiles the bead or the none / other mark). The picture is decorative (`alt=""`, the label names the tile); the check, pressed and chosen states, ≥ 48 px targets, right-to-left, reduced motion and the more-contrast fallback are kept. The clay of the tiles is fuller (a soft sheen at the lit corner, a brighter rim, a deeper inner shade, a wider soft drop), with no layout change.
- The orb logo in the booth (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit" (Manrope 700), as `BrandMark` (a static SVG: the booth header, the assistant's name row, the selection tick, the icons) and `BrandOrb` (the turning CSS orb, transform only), both in `@onvizit/ui/brand` with the shared halo, palette and frame guard. It replaces the old squircle mark everywhere in the booth (`components/BrandMark.tsx` removed); new favicon (`favicon.svg`, `favicon.ico`) and apple icon. The pod's welcome: the logo arrives with "Merhaba, hoş geldiniz! Ben Viva." (the line of decision 45, in the four languages), and its orb travels to Viva and she resolves out of it (2.2 s, once per page, a tap skips it); the onboarding pages (T.C. number, the appointments, the verification, the consent) change with a 420 ms orb wipe, and have a halo with a shifting teal, lilac and pearl tint and a slowly morphing, uneven edge behind or around their card. Once the pre-visit starts there is no orb and no halo: Viva floats in the page as before. A frame guard shows the still version (a still orb, 120 ms cross-fades) when the first second's p95 frame time is over 20 ms; `prefers-reduced-motion` gives the same, and `prefers-reduced-transparency` drops the translucent layers. Kiosk acceptance: `docs/ops/kiosk-gpu.md` (`chrome://gpu` hardware compositing). The Vivax mark and name are unchanged.
- Booth "Sorun bildir" (RB-57, owner's redesign note): the stage's flag icon is now a labelled "Sorun bildir" button (icon and text, 52 px) at the inline end of the control row, in the same place on every stage screen and never on the RED screen. Its sheet is a real modal dialog (`role=dialog`, `aria-modal`, the page behind inert, Tab kept inside, Escape and the system back gesture close it) that quotes the line being reported ("Bildirdiğiniz cümle", taken when the sheet opens: the line on screen, said aloud or not), with an "Önceki cümle" switch and "Tekrar dinle"; the reasons are seven large single-column cards with icons in a radio group (Ses yok / duyulmuyor, Yanlış telaffuz, Soruyu anlamadım, Yanıtımı yanlış anladı / yanlış yazdı, Çok yavaş / bekletti, Görüntü sorunu, Başka bir şey), never cut short; an optional note of at most 200 characters with a counter and "Adınızı, T.C. numaranızı ya da sağlık bilginizi yazmayın" (de-identified by the api as before); equal-width "Vazgeç" / "Gönder" pinned to the bottom inside the safe area, "Gönder" visibly waiting for a reason (text 6:1, edge 3.9:1); an in-sheet thank-you for 2.2 s, then focus back to the question's answer controls. Works at 360 px and with A+. en/ar/ru are AI drafts (formal address; Arabic in the formal plural) awaiting native review. No voice note. Data (migration `0029_line_report_detail`): `line_report` gains `reported_at` (the full time), `screen`, `app_version`, `kit_version` (the department pack's hash) and `line_key` (repeated reports of one line counted together); rows already kept are backfilled. The admin's *Satır bildirimleri* lists by line by default (`GET /admin/v1/line-reports/lines`): the count, open reports, reasons, first and last time, screens and builds, the latest notes, the clip to play, the question in *Sorular*, "Bu satırı yeniden üret" (the voice quote for that line's catalogue text, started only on confirm) and "Tümü ele alındı" (`POST /admin/v1/line-reports/lines/{line_key}/handled`, one audit row). "Ses yok" reports raise the speech (TTS) row of *Bağlantılar* (`booth_reports` on `GET /admin/v1/telemetry/endpoints`: a warning from one in the last hour, an alarm from three). Contract section 16.1.
- Backups: the off-box copy location is an admin setting (owner decision 186). `backup.copy_to` moves into the runtime settings registry (*Ayarlar › Yedekler*, on-prem only, `platform_operator`): an absolute folder that exists on this server (another disk or a mounted share), outside `var/backups`, never a URL or a user name; empty by default, so the dumps stay on the server and the panel and `onvizitctl health` say "kopya yok: yedekler yalnızca sunucuda". The backup job reads it at every round (no restart), falls back to the bootstrap file's `[backup] copy_to` while the panel has none, and never creates a missing (unmounted) panel folder on the system disk (`copied=failed:not_a_folder`); `last.json` records `copy_source`, never the folder. New admin page **Yedekler** (`GET /admin/v1/backups`): the last backup, the copy folder and the last copy's result. The backup unit may write under `/mnt`, `/media` and `/srv`.
- Media pairing for the site kit: the on-prem stack now carries main's clip manifest (5f82d1007a8f, #262), so its kits pair with the pack on `media/pack`. `install.sh --media` warns at the bundle check, before anything changes, when the pack was made for another clip manifest, and again when it is refused, with the pack that fits ("this kit expects media pack onvizit-media-<id>.tar; download it with scripts/ops/move-kit.sh --media <id>"; `onvizitctl media import` says the same). `scripts/ops/move-kit.sh --media <id>` downloads that pack only, from the tip of `media/pack` or the newest commit of the branch that still holds it, and the kit's `install.sh` never hands a media delta to the installer as the pack.
- Pre-visit query API for the hospital's systems (contract section 17): `GET /api/v1/previsit?patient_number=…&doctor_code=…&date=…` (YYYY-MM-DD or DD.MM.YYYY), service token `previsit_query.token`, hospital network only. It answers only approved stories, one record per appointment (the latest form), `status: kayit_yok` when there is none, follows a moved appointment (PAS number, else department and slot; the stored link is updated and audited), leaves out a cancelled one, and answers from the stored link with `verified: false` when the appointment service is down. The answer `onvizit.previsit/2` keeps the hospital's form blocks unchanged under an identity block (PAS no, patient no, doctor code, date, time, şube kodu) and adds `clinicalSeverity` (`red` / `non_red`, owner decision 145; no triage level) and a doctor's `summary` (red reasons, questions, follow-ups, unanswered, unconfirmed, missing fields) and the ICD suggestions; `?schema=1` gives the first shape. Appointment identity on the row (migration `0028_previsit_query`: `patient_number`, `doctor_code`, `branch_code`, `link_cancelled_at`); the field map reads `branch_code`, `facility`, `slot` and a `cancelled` flag; an identity number or a phone in the service's answer is never kept; the health profile and the panel warn "PAS no gelmiyor" when the service sends no appointment number; the booth's lookup answer allows a missing doctor name. Wording drafts for the owner in `docs/review/signoff-r31-output.md`.
- Owner decision 161 (told-then-denied gate questions): decision 148's staff line is for red flags only again. A red-flag gate the story told and the patient then answered "hayır" to (kardiyoloji's chest pain, pregnancy, ...) gets no staff line, no `told_denied` entry, no doctor's-card band, no staff-view prompt and no change to severity (also with `triage.told_then_denied = red`): the engine keeps it apart (`told_denied_gate_marks`), the doctor's öykü closes its "Şikâyet ve seyir" line with "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır." (`previsit.with_told_denied_gates`, `{bulgu}` the signed label; the form map's own story field), and `_onvizit.told_denied_gate` keeps an audit entry (`kind`, `item_id`, `at` only). The extraction fixes of the round-5 hotfix stay. Contract schema and onprem-v1.md updated; tests for the round-5 persona at the booth, the gate sweep in every pack and the red flags unchanged.
- Site round 5 hotfix (decision 148, kardiyoloji "Göğsümde sıkışma oluyor ama şimdi yok, dün akşam oldu", then "Hayır": no staff line): the told-then-denied line now also names a red-flag gate, a yes/no item whose "yes" opens red-flag questions (the chest pain; `engine.red_flag_gates`), as well as the red flags. The extraction lane keeps a told "yes" said in the reader's cue words (`answer_support` relevance and `_red_flag_named` read `item_vocab` cue stems), also beside a "now" denial with an episode ("şimdi yok, dün akşam oldu", "geçti", "ara ara", "bazen"). It drops a "yes" whose every clause naming the item denies it ("göğsümde ağrı yok": `yes_denied`). New reader words: the heart with a pressing, aching, burning or heavy word ("kalbimin üstünde sıkışma oluyor"). An audit of every alert cue and story cue stem of every pack, said in the past, beside "şimdi yok" / "şu an yok", as "geçti" or "ara ara", found no other gap. Eval cases r5-cp01–r5-cp11 (8 told, 3 negated traps) and the regression tests cover the round-5 persona. No signed content changed.
- Site retest on gd8e1c458d8: (1) no yellow or green left on the pod: migration `0027a_backfill_severity` gives the pod's earlier sessions `clinical_severity` from their old level and an empty `triage_level` (dropping the column is a contract TODO); the staff summary and its handoff carry `clinical_severity` and no level on the pod, an empty intake is a `red_flags_not_asked` mark, never YELLOW; `triage_of` has no GREEN default and the pod's engine `triage` no level; the Sorular page lists the packs' other rules as "Ek bilgi kuralları (kırmızı değil)" (`rules.non_red`, ids shown without their prefix); the safety screen reads KIRMIZI / KIRMIZI DEĞİL; the staff code `yellow_note` is `rule_note`. (2) Each `_onvizit.red.sources` entry names its first `item_id`, the signed `label` and the `answer` in the pack's words. (3) The "Yanıtlanmadı" lines: one line per signed note with every unknown item named once (`item_ids`; k2c named the resting breathlessness twice, under the allergy rule's id). (4) `onvizitctl ops red [--since 24h]` prints the dashboard's red counts from the database; `/internal/ops/red` takes the `metrics` caller's token (role `ops`), which the pod does not configure. (5) Owner decision 148: a red flag the story told and the patient then denied stays non-red; staff read "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır." in the staff view, `_onvizit.staff_lines` (`told_denied_<item_id>`) and the doctor's note, with an audit entry `_onvizit.told_denied`; `triage.told_then_denied` (`non_red` by default) could make it red.
- Clinical severity (owner decision 145, 2026-12-22: severity is red or non-red only; an unanswered red flag is non-red, with the "Yanıtlanmadı" line): migration `0027_clinical_severity` adds `clinical_severity` (`red` / `non_red`, default `non_red`, latched with `red` by the row trigger) to `previsit_record` and `session_projection`; the row JSON carries `_onvizit.clinicalSeverity`, the admin panel's list `clinicalSeverity` and the dashboard's red counts `clinicalSeverity: "red"`; the hospital reads the column with SQL. On the pod the engine's `staff_triage` is `clinical_severity` red / non_red with the RED rules and the unknown-red-flag rules (`unknown_marks`), the projection's `triage_level` is empty, and the packs' YELLOW rules make nothing yellow (their answers stay in the record). The runtime setting `triage.unknown_red_flag` (`non_red` by default, `red`) decides whether a red flag left unknown makes the visit red (then with an `unknown_red_flag` red source). A test checks that no yellow or green reaches any on-prem output.
- Site safety (first sample-patient test on the hospital server, made-up patients, kit g20c2b547b6): (1) RED is in `session_projection` with the answer that holds a signed RED rule, latched like the row: on the pod a RED rule only marks the row, so the engine's new staff-only `staff_triage` (red from the latched `red_marks`) feeds the worklist, the dashboard's red count and `fatigue` groups; the patient's state still carries no level; (2) "Bilmiyorum" to a red flag (typed through the interpret endpoint or tapped) is marked (`y_red_flag_unknown`), is listed under `_onvizit.unanswered` with the new status `unknown`, and the row carries the signed revision 29 S2 staff line in the new `_onvizit.staff_lines` ("Yanıtlanmadı: Öksürükle kan gelmesi (bilinmiyor)"; contract section 10.3 and its schema), in every pack with the rule and whatever the booth's flags (the pod runs the decision model and the rank planner off, the ranker lanes disabled; there is no owner decision to drop it); (3) a red flag told in the story is a told fact asked at once: the extraction guard keeps a model's "yes" to a red flag the reader's cue words say ("balgamımda kan var", "kanlı balgam", "kan tükürüyorum", "öksürünce kan geliyor" for coughing blood: `item_vocab` synonyms and cue stems, never denied or doubted words, never a word that only names the complaint), and the rules alone read the same words (`CUE_STEMS`, `CUE_RED_FLAGS`), so the signed question is asked among the first and a "yes" is RED; never an answer from the story; (4) `onvizitctl acceptance-patient add --sex F|M --age N | --birth-date YYYY-MM-DD`, so a paediatric test visit runs as a child (no age or sex asked; with child mode on, a parent answers) and `_onvizit.respondent.kind` names the parent, the child or a relative; (5) the pod waits 20 s (was 12 s) for the doctor note and story (`ONPREM_PREVISIT_TEXT_DEADLINE_S`; `[api] previsit_text_deadline_s` or `ONVIZIT_PREVISIT_TEXT_DEADLINE_S`; the cloud default stays 12 s). `onvizit_ctl.acceptance.interview` takes an answer policy and a complaint, and `services/api/tests/test_site_safety.py` replays the site test through that very client. Site retest v4: a question the planner (the model) added is never asked once the confirmed answers shut its module, directly or through an opener that is shut itself (`frontier.module_shut`): kardiyoloji asked the chest pain's timing, character and relief after a "no" to chest pain, and the timing's first option raised a YELLOW the row could not explain.
- Owner decision 161 (told-then-denied gate questions): decision 148's staff line is for red flags only again. A red-flag gate the story told and the patient then answered "hayır" to (kardiyoloji's chest pain, pregnancy, ...) gets no staff line, no `told_denied` entry, no doctor's-card band, no staff-view prompt and no change to severity (also with `triage.told_then_denied = red`): the engine keeps it apart (`told_denied_gate_marks`), the doctor's öykü closes its "Şikâyet ve seyir" line with "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır." (`previsit.with_told_denied_gates`, `{bulgu}` the signed label; the form map's own story field), and `_onvizit.told_denied_gate` keeps an audit entry (`kind`, `item_id`, `at` only). The extraction fixes of the round-5 hotfix stay. Contract schema and onprem-v1.md updated; tests for the round-5 persona at the booth, the gate sweep in every pack and the red flags unchanged.
- Site round 5 hotfix (decision 148, kardiyoloji "Göğsümde sıkışma oluyor ama şimdi yok, dün akşam oldu", then "Hayır": no staff line): the told-then-denied line now also names a red-flag gate, a yes/no item whose "yes" opens red-flag questions (the chest pain; `engine.red_flag_gates`), as well as the red flags. The extraction lane keeps a told "yes" said in the reader's cue words (`answer_support` relevance and `_red_flag_named` read `item_vocab` cue stems), also beside a "now" denial with an episode ("şimdi yok, dün akşam oldu", "geçti", "ara ara", "bazen"). It drops a "yes" whose every clause naming the item denies it ("göğsümde ağrı yok": `yes_denied`). New reader words: the heart with a pressing, aching, burning or heavy word ("kalbimin üstünde sıkışma oluyor"). An audit of every alert cue and story cue stem of every pack, said in the past, beside "şimdi yok" / "şu an yok", as "geçti" or "ara ara", found no other gap. Eval cases r5-cp01–r5-cp11 (8 told, 3 negated traps) and the regression tests cover the round-5 persona. No signed content changed.
- Site retest on gd8e1c458d8: (1) no yellow or green left on the pod: migration `0027a_backfill_severity` gives the pod's earlier sessions `clinical_severity` from their old level and an empty `triage_level` (dropping the column is a contract TODO); the staff summary and its handoff carry `clinical_severity` and no level on the pod, an empty intake is a `red_flags_not_asked` mark, never YELLOW; `triage_of` has no GREEN default and the pod's engine `triage` no level; the Sorular page lists the packs' other rules as "Ek bilgi kuralları (kırmızı değil)" (`rules.non_red`, ids shown without their prefix); the safety screen reads KIRMIZI / KIRMIZI DEĞİL; the staff code `yellow_note` is `rule_note`. (2) Each `_onvizit.red.sources` entry names its first `item_id`, the signed `label` and the `answer` in the pack's words. (3) The "Yanıtlanmadı" lines: one line per signed note with every unknown item named once (`item_ids`; k2c named the resting breathlessness twice, under the allergy rule's id). (4) `onvizitctl ops red [--since 24h]` prints the dashboard's red counts from the database; `/internal/ops/red` takes the `metrics` caller's token (role `ops`), which the pod does not configure. (5) Owner decision 148: a red flag the story told and the patient then denied stays non-red; staff read "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır." in the staff view, `_onvizit.staff_lines` (`told_denied_<item_id>`) and the doctor's note, with an audit entry `_onvizit.told_denied`; `triage.told_then_denied` (`non_red` by default) could make it red.
- Clinical severity (owner decision 145, 2026-12-22: severity is red or non-red only; an unanswered red flag is non-red, with the "Yanıtlanmadı" line): migration `0027_clinical_severity` adds `clinical_severity` (`red` / `non_red`, default `non_red`, latched with `red` by the row trigger) to `previsit_record` and `session_projection`; the row JSON carries `_onvizit.clinicalSeverity`, the admin panel's list `clinicalSeverity` and the dashboard's red counts `clinicalSeverity: "red"`; the hospital reads the column with SQL. On the pod the engine's `staff_triage` is `clinical_severity` red / non_red with the RED rules and the unknown-red-flag rules (`unknown_marks`), the projection's `triage_level` is empty, and the packs' YELLOW rules make nothing yellow (their answers stay in the record). The runtime setting `triage.unknown_red_flag` (`non_red` by default, `red`) decides whether a red flag left unknown makes the visit red (then with an `unknown_red_flag` red source). A test checks that no yellow or green reaches any on-prem output.
- Site safety (first sample-patient test on the hospital server, made-up patients, kit g20c2b547b6): (1) RED is in `session_projection` with the answer that holds a signed RED rule, latched like the row: on the pod a RED rule only marks the row, so the engine's new staff-only `staff_triage` (red from the latched `red_marks`) feeds the worklist, the dashboard's red count and `fatigue` groups; the patient's state still carries no level; (2) "Bilmiyorum" to a red flag (typed through the interpret endpoint or tapped) is marked (`y_red_flag_unknown`), is listed under `_onvizit.unanswered` with the new status `unknown`, and the row carries the signed revision 29 S2 staff line in the new `_onvizit.staff_lines` ("Yanıtlanmadı: Öksürükle kan gelmesi (bilinmiyor)"; contract section 10.3 and its schema), in every pack with the rule and whatever the booth's flags (the pod runs the decision model and the rank planner off, the ranker lanes disabled; there is no owner decision to drop it); (3) a red flag told in the story is a told fact asked at once: the extraction guard keeps a model's "yes" to a red flag the reader's cue words say ("balgamımda kan var", "kanlı balgam", "kan tükürüyorum", "öksürünce kan geliyor" for coughing blood: `item_vocab` synonyms and cue stems, never denied or doubted words, never a word that only names the complaint), and the rules alone read the same words (`CUE_STEMS`, `CUE_RED_FLAGS`), so the signed question is asked among the first and a "yes" is RED; never an answer from the story; (4) `onvizitctl acceptance-patient add --sex F|M --age N | --birth-date YYYY-MM-DD`, so a paediatric test visit runs as a child (no age or sex asked; with child mode on, a parent answers) and `_onvizit.respondent.kind` names the parent, the child or a relative; (5) the pod waits 20 s (was 12 s) for the doctor note and story (`ONPREM_PREVISIT_TEXT_DEADLINE_S`; `[api] previsit_text_deadline_s` or `ONVIZIT_PREVISIT_TEXT_DEADLINE_S`; the cloud default stays 12 s). `onvizit_ctl.acceptance.interview` takes an answer policy and a complaint, and `services/api/tests/test_site_safety.py` replays the site test through that very client. Site retest v4: a question the planner (the model) added is never asked once the confirmed answers shut its module, directly or through an opener that is shut itself (`frontier.module_shut`): kardiyoloji asked the chest pain's timing, character and relief after a "no" to chest pain, and the timing's first option raised a YELLOW the row could not explain.
- Russian: Viva and Vela speak of themselves in the feminine (owner decision 175, after decisions 164 and 172): the 20 assistant lines of `ru.ts` that said "я записал(а)", "понял", "подготовил(а)", "обновил", "расслышал" or "Готов" now say "записала", "поняла", "подготовила", "обновила", "расслышала", "Готова" (AI-draft basis of decision 144; recorded in `content/phrases/SIGNOFF.md`). `tests/unit/ruFeminine.test.ts` fails on any assistant line with a masculine-only or "(а)" past form; the patient's own buttons are left for the owner.
- **The colourful Ö on the T.C. screen** (owner request, after decision 156): the Önvizit logo stands in the T.C. screen's header corner opposite the Vivax mark (which is unchanged), and its Ö fills with a flowing iridescent colour now and then: the Ö drains to pearl, the colour rises in it with a living, uneven edge while its hues turn, a sheen runs round the ring, the dots fill last, and it settles into the still logo (2 s, ease-in-out; `transform` and `opacity` only). It plays once on arrival (after the welcome orb has gone), then once every 25–40 s at random while the screen is idle; never within 10 s of a key, never while an error notice, the lookup or Viva's hand-over-eyes gesture (`data-eyes`) stands, and never on any other screen (it is only mounted on the T.C. screen; none in the pre-visit). Reduced motion or a slow screen (the page's frame guard, or the fill's own first second over 20 ms p95): the still logo. Reduced transparency: no glow. Decorative and wordless (aria-hidden). `src/brand/orbFillSchedule.ts`, `src/brand/OrbTcFill.tsx`; unit tests for the schedule (fake timers) and the view; `tests/e2e/orbTcFill.spec.ts` at 360×640, 768×1024, 960×960, 1280×800, 1920×1080 and 1080×1920.
- **Read-back correction line signed** (owner decision 162): the "Düzeltmek istiyorum" card now says "Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz." under the existing line (`finish.fixDoctor`); en/ar/ru are signed by owner decision 165 (AI-draft basis of decision 144, Arabic in the formal plural) and shown under `FIX_DOCTOR_SIGNED` (ReadbackScreen.tsx); a language switched off there shows no extra line, never the Turkish. The removal of the two staff-call sentences is signed under the same decision.
- **No "Görevli çağır"** (owner decision: the hospital has no staff-call feature; on-site walkthrough item 7). Removed: the booth's header and in-screen buttons, the staff-call sheet and pill (`StaffCall.tsx` and its CSS), the `call_staff` intent (booth reader and `onvizit_protocols.understand`, its eval cases), `POST /sessions/{id}/staff-call` (api route, service, schemas, BFF allow-list), `SessionState.staff_call`, the ops safety view's `staff_calls_today`, the metric `onvizit_api_staff_calls_total`, `staff_call_interval_s`, the i18n keys in tr/en/ar/ru, docs and tests. Signed sentences that named it are removed, not reworded (the intro's "Takılırsanız “Görevli çağır” düğmesine dokunun." and the read-back's "Bir görevli gelsin, birlikte düzeltin."; a replacement line for "Düzeltmek istiyorum" needs owner wording). Old `staff_called` events still replay. `onvizitctl acceptance` gains the row `booth bundle: no staff call`, which fails when any file the booth serves still names it.
- Booth walkthrough items 6, 8–11 (kit gf29989b003) and the owner's "anything else?" screenshot. **Fluid layout from 360 px up**: on a portrait screen the T.C. number, appointments and verification are one grid column (host, words with the dashes, keypad: never overlapping; she shrinks first); the stage scales by height too (`min(3.1vw, 1.75vh)`); the journey capsule gives way to its round controls on a phone; the patient header wraps and drops the "Yazıyı büyüt" words below 40rem (container query); the signature tools wrap; the keys tray has a width of its own on the landscape kiosk; two equal answers ("Evet, anlatayım" / "Bu kadar, başka yok", the booked department pair, the read-back pair) have the same weight and share one grid row with the keyboard key; the report thank-you shows whole under the top band or not at all. The **T.C. keypad takes a physical keyboard** (digits, Backspace, Enter). The patient's **typed or spoken answer stays on screen** after sending (a quiet "Yanıtınız “…”" line above her next words, not announced). Each **question is read once**: the stage's line is one copy (no hidden duplicate), the chat's live region empties after announcing, and answer groups are named "Yanıtınız" instead of repeating the question. **Real consent checkboxes**: the visible box is the native input (state in the accessibility tree, Space toggles, its own focus ring) and a focused card scrolls clear of the sticky "Devam et" bar. Tests: `tests/e2e/layoutMatrix.spec.ts` (every screen at 360×640, 390×844, 768×1024, 1080×1920, 1280×800: no control over the host or the prompt, no card over the host, no overlapping controls, no overflowing header, no toast partly off screen; `LAYOUT_SHOTS_DIR` saves screenshots) and `tests/e2e/walkthrough.spec.ts` (keyboard, echo, axe and accessibility tree, checkboxes, equal answers).
- **Booth: keyboard-first input during the interview** (on-site spec, keyboard flows D3; issue #394 part 3). Voice stays primary; with no field focused and no Ctrl/⌘/Alt held, a printable key opens the typed answer with that character already in it (the microphone and her listening pause while typing, and keys typed as her listening ends are kept after what was heard), the number keys 1–9 pick the tile with that number, Enter presses the tray's one primary key (Hazırım, Devam, the facts card's confirmation), Escape goes back to the voice while typing and otherwise takes the tray's way back, and the arrows move the focus between the tray's keys (mirrored right to left). A focused field or button, a dialog or a sheet keeps its keys; screen-reader names are unchanged (`stage/keyboardFirst.ts`, unit-tested). `tests/e2e/keyboardVisit.spec.ts`: a whole visit by keyboard only (T.C. number to the approved summary) at 1280×800 and 1920×1080, with the focus visible, on the screen and in front of the stage at each step.
- **Booth: final layout, motion and transition pass** (layout, CSS and motion only; no wording changed). A design-regression spec (`apps/patient-web/tests/e2e/designRegression.spec.ts`, `designAudit.ts`) walks every screen (welcome, T.C. number and its errors, appointments, verification, consent, department, story, "anything else?", facts, yes/no, number, options, the collected sheet, body map, read-back, story, end, RED, "Sorun bildir", language fallback) in tr/en/ar/ru at 360×640 to 1920×1080 and 1080×1920, with reduced motion and reduced transparency, and checks overlaps (controls, text, the tray over her words, her figure over text), the screen's edges, 48 px targets (the T.C. keypad 64 px, 48 px on a phone, as tcScreen.spec.ts), 4.5:1 text, corners, layout shift, composited transitions, one animation per property, short fades with reduced motion, and that Viva never reacts without an event. Fixed: the RED screen could not scroll, so on a phone the staff's "Görevli onayı" was below a fold that could not be reached (it scrolls; its script steps down from 30 px on a narrow screen); the consent page's halo scrolled the page 4 px sideways on a 360 px phone; on a short screen with a tall tray (the body map) the question was squeezed into a 56 px scroll box behind the speaker chip, and on the end screen her smallest figure stood over the countdown line: the words now come first and she fades out until there is room (`stage/place.ts` `wordsFirst`); the journey capsule could shrink to a 33 px target beside a long "Sorun bildir" label (Russian); the kiosk keyboard's keys were 37 px wide on a square screen (960×960; the sheet is wide enough for 48 px keys); the words still to be read along were 2.2:1 on the page (4.9:1 now). With reduced motion the tray's morph and her words' glide no longer run (only fades); on a square screen the end screen's figure no longer reaches into the words. The T.C. screen is left to its redesign (#413); the spec's keypad rule is that branch's (64 px, 48 px on a phone).
- **Read-back correction line signed** (owner decision 162): the "Düzeltmek istiyorum" card now says "Özetinizde düzeltmek istediğiniz bir şey varsa muayenede doktorunuza söyleyebilirsiniz." under the existing line (`finish.fixDoctor`); en/ar/ru are signed by owner decision 165 (AI-draft basis of decision 144, Arabic in the formal plural) and shown under `FIX_DOCTOR_SIGNED` (ReadbackScreen.tsx); a language switched off there shows no extra line, never the Turkish. The removal of the two staff-call sentences is signed under the same decision.
- **No "Görevli çağır"** (owner decision: the hospital has no staff-call feature; on-site walkthrough item 7). Removed: the booth's header and in-screen buttons, the staff-call sheet and pill (`StaffCall.tsx` and its CSS), the `call_staff` intent (booth reader and `onvizit_protocols.understand`, its eval cases), `POST /sessions/{id}/staff-call` (api route, service, schemas, BFF allow-list), `SessionState.staff_call`, the ops safety view's `staff_calls_today`, the metric `onvizit_api_staff_calls_total`, `staff_call_interval_s`, the i18n keys in tr/en/ar/ru, docs and tests. Signed sentences that named it are removed, not reworded (the intro's "Takılırsanız “Görevli çağır” düğmesine dokunun." and the read-back's "Bir görevli gelsin, birlikte düzeltin."; a replacement line for "Düzeltmek istiyorum" needs owner wording). Old `staff_called` events still replay. `onvizitctl acceptance` gains the row `booth bundle: no staff call`, which fails when any file the booth serves still names it.
- Booth walkthrough items 6, 8–11 (kit gf29989b003) and the owner's "anything else?" screenshot. **Fluid layout from 360 px up**: on a portrait screen the T.C. number, appointments and verification are one grid column (host, words with the dashes, keypad: never overlapping; she shrinks first); the stage scales by height too (`min(3.1vw, 1.75vh)`); the journey capsule gives way to its round controls on a phone; the patient header wraps and drops the "Yazıyı büyüt" words below 40rem (container query); the signature tools wrap; the keys tray has a width of its own on the landscape kiosk; two equal answers ("Evet, anlatayım" / "Bu kadar, başka yok", the booked department pair, the read-back pair) have the same weight and share one grid row with the keyboard key; the report thank-you shows whole under the top band or not at all. The **T.C. keypad takes a physical keyboard** (digits, Backspace, Enter). The patient's **typed or spoken answer stays on screen** after sending (a quiet "Yanıtınız “…”" line above her next words, not announced). Each **question is read once**: the stage's line is one copy (no hidden duplicate), the chat's live region empties after announcing, and answer groups are named "Yanıtınız" instead of repeating the question. **Real consent checkboxes**: the visible box is the native input (state in the accessibility tree, Space toggles, its own focus ring) and a focused card scrolls clear of the sticky "Devam et" bar. Tests: `tests/e2e/layoutMatrix.spec.ts` (every screen at 360×640, 390×844, 768×1024, 1080×1920, 1280×800: no control over the host or the prompt, no card over the host, no overlapping controls, no overflowing header, no toast partly off screen; `LAYOUT_SHOTS_DIR` saves screenshots) and `tests/e2e/walkthrough.spec.ts` (keyboard, echo, axe and accessibility tree, checkboxes, equal answers).
- Sign-off, owner decision 162 (2026-12-23, clinician role): the booth's T.C. and microphone lines (`boothErrors`, 45 per language) are signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural), recorded in `docs/review/signoff-162-tc-mic.md` and pinned by hash in `tests/unit/tcErrors.test.tsx`. The two lines not on the signed list, the no-speech notice and the screen reader's last-two-digits sentence, stay drafts and are not shown (`BOOTH_ERRORS_UNSIGNED`).
- Booth T.C. and microphone error states, and the glass + squircle primitives (on-site report, items 1 and 2). Every T.C. refusal was invisible on the stage: its line used `.sg-note`, the notepad's class (0 px wide, transparent). Each outcome of the entry, the lookup and the session start (wrong length and check digits, checked on the kiosk before any lookup; not found / no appointment today / service down, which the api keeps as one `404`; rate-limited with a `Retry-After` countdown; network or TLS; api error; kiosk refused; ticket expired; appointment gone; another department; open on another kiosk; start failed; a child's appointment) is now one state in the tray (`stage/tcErrors.ts`, `TcNotice.tsx`): a short title, what to do next, and "Numarayı düzelt" / "Tekrar dene" / "Baştan yaz"; a correctable number is kept for 60 s, masked but for its last two digits. The single "Mikrofona ulaşamadım" line is split into permission denied, no device, device busy, voice consent missing (4403), relay down or closed, and no speech (`MicFault` in `hooks/useStt.ts`, `MicNotice.tsx`), each with typing offered. Codes never reach the patient: they go to the booth event log with a trace id (`lib/boothEvents.ts`, `recentBoothEvents()` for the report flow). Shared primitives `GlassButton`, `SquircleChip`, `GlassDialog` / `GlassSheet`, `GlassNotice` (`stage/GlassUi.tsx`, `glass-ui.css`): every `Dialog` is now a glass squircle with a plain scrim (no full-screen blur), `@onvizit/ui` buttons on the stage take the same look, and the stage's keys, tiles, fields, sheets and tray get the icons' superellipse corners; solid fallbacks for a weak GPU, reduced transparency and more contrast. New patient lines (tr, and en/ar/ru drafts) are under `boothErrors`, PENDING SIGN-OFF.
- Viva's hearing reactions are filmed: `lean_in.mp4` (she leans toward the patient to hear) and `cup_ear.mp4` (a hand to her ear), 1.52 s each, starting and ending in her idle pose, in `public/stage/clips/manifest.json` as the optional clips `lean_in` and `cup_ear`; the `lookback` stand-in now plays only when one is missing or fails to load.
- Viva's hearing lines have her voice clips (decision 162): `hearing_far`, `hearing_close`, `hearing_noisy` and `hearing_unclear` in tr/en/ar/ru, 16 clips in the same voice and settings as her other clips (fingerprint 008b12e1c85864c4), keyed as the booth's `/tts` asks for them. The Turkish phrases drop `review: pending`, so the clip gate (`verify_manifest`) now requires these clips. Media delta on `media/pack`.
- Sign-off, owner decision 162 (2026-12-23, clinician role): Viva's four hearing lines (`hearing_far`, `hearing_close`, `hearing_noisy`, `hearing_unclear`) and the hint and meter words (`stage.hearing`) are signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural). The lines are booth phrases of `content/phrases` (recorded in `content/phrases/SIGNOFF.md`, translations rehashed through `onvizit_protocols.phrases.source_sha256`; Turkish keeps `review: pending` until clips exist), and `hearing.prompts` is now on at install (registry, contract, schema, admin panel fixture). `docs/review/signoff-162-hearing.md`.
- Booth hearing (on-site report items 3 and 5, speech round trip): Viva's listening pose, her writing and her nod follow a voice activity detector on the microphone (energy + zero-crossing with an adaptive noise floor, `lib/vad.ts`; the same detector as the server's), never a timer or the page; she nods only at a pause after a phrase of the patient's own speech, at most once every 6 s (the nod after a settled item is gone). The STT lane has a hearing service (`voice/hearing.py`): per utterance the level (dBFS), noise floor, SNR, clipping %, speech ratio and the endpoint's confidence (`confidence`, mean word `p`, or `exp` of the mean segment `avg_logprob`), and a verdict (`quality`, `distance` far/good/close, `reason`) under the new `hearing.*` settings, sent as `{"type": "hearing"}` after the `final` to a booth that asks (`{"type": "hearing", "on": true}`) and counted in `onvizit_inference_stt_hearing_total{result, reason}`. The listening bar is the meter (live bars, "Dinliyorum…" while a voice is heard, a named quality dot); with `hearing.prompts` (booth, off by default) it says "Biraz yaklaşın" / "Biraz uzaklaşın", and on a poor verdict Viva says a hearing line over the open question with a short lean toward the patient (her `lookback` pose stands in until `lean_in.mp4` / `cup_ear.mp4` are filmed) and the poorly heard words are dropped; the 4 spoken lines and 5 shown strings are drafts pending the owner's sign-off. No partials come from the hospital's `/v1/audio/transcriptions`: `hearing.interim_ms` (off by default) posts the utterance so far as separate requests, measured with a stub at ≤ 0.16 s later finals and 2–3× the STT audio (docs/speech-adapters.md). Numbers: `onvizit_protocols.numbers_tr` and `lib/numbersTr.ts` read Turkish number words and digits both ways ("sıfır ile on" / "0 ile 10", "yedi" / "7", "otuz dokuz" / "39"); the evals' `transcript_wer` scores the round trip through them and a 0–10 answer is read without the scale said back ("on üzerinden yedi" is 7). Admin monitoring rollups: a follow-up once the monitoring PR (#327) is merged.
- **Signed (owner decision 162)**: the language fallback line ("Seçtiğiniz dil bu cihazda şu anda kullanılamıyor. Görüşmeye Türkçe devam ediyoruz.", en/ar/ru as AI translations on the decision 144 basis, Arabic in the formal plural) is shown (`LANGUAGE_FALLBACK_LINE_SIGNED`), and the doctor card's model-down line `DEGRADED_MODEL_NOTICE` is shown above the reason block (`data-degraded="model"`, `DEGRADED_MODEL_NOTICE_SIGNED`) for a visit that ran without the model; with either switch off the line is not shown.
- Site N7 (model service down ~45 min on site): a down endpoint says since when and for how long ("Ulaşılamıyor · 45 dk"), and a red line on every panel page while a core endpoint has failed for more than 5 minutes (`GET /admin/v1/telemetry/alerts`); a visit whose note and story lanes did not answer is flagged in its row (`_onvizit.degraded.model`) and keeps the patient's whole narrative (`_onvizit.narrative_verbatim`; the complaint field and story already held it), the doctor's card line drafted behind `DEGRADED_MODEL_NOTICE_SIGNED`; once the model is back, such visits (today's, appointment not begun, never opened by staff) get its note and story as a new revision, a few a round with the first as the probe, provenance in the write's log entry, progress on Bağlantılar (`GET /admin/v1/telemetry/backfill`).
- Site N1–N6 (on-site "Bağlantılar" findings): the api reads the speech service's lane list once (at the first lane call; the boot still calls only the database) and again after a setting changes, never calls a lane that is off (the ranker on the pod: 243 × 503 `lane_disabled` a round, one round trip a turn), and a deliberate `lane_disabled` answer (`x-onvizit-deliberate: disabled`) is never an error (N2); an endpoint's state is its failed share over five minutes (down above 50 %, "Kısmen hatalı" above 10 %, the hour or day with fewer than three calls), shown with its p95 and success share (N3); every row has an audited "Test et" (`endpoint.probed`): the appointment service's `GET /health` (never a T.C. number; the lookup without a number for a service without it), STT silence, one TTS word, the model canary, the speech service's readiness, and a booth lookup is shown on the api's appointments row (N1); the second voice server reads "Yedek (kullanılmadı)" until used (N4); paid cloud services read "Kapalı (kurum içi)" on-prem, and what is off or not set ("Yapılandırılmadı", "Kapalı", "İstek üzerine") says why in one line, the managed GPU not listed on-prem (N5); the booth offers only languages installed and switched on (pack translations, booth texts, `[booth] languages` in onvizitctl, given to both services; the bundle build fails on a missing translation), a pod start in another language goes on in Turkish (`language_fallback`), and its notice line is drafted behind `LANGUAGE_FALLBACK_LINE_SIGNED` (N6; English was unavailable on the kit because nothing set `ONVIZIT_BOOTH_LANGUAGES`, not because it was missing from the bundle); per-kiosk booth lookup limits in the panel (`lookup.kiosk_limits`, the limit stays on, defaults unchanged), and the panel's `lookup.*` limits now apply.
- Sign-off, owner decision 166 (2026-12-23): the two `boothErrors` lines #363 added beyond the sign-off list, the no-speech notice and the screen reader's last-two-digits sentence, are signed (Russian title "Я Вас не слышу", polite form capitalised) and shown; every line is now in `BOOTH_ERRORS_SIGNED` with its decision, and a line not there is never shown. Fix: the answer tray's content stands on the tray's centre, not its start edge, so while the keypad morphs into a wider state card the card never runs past the screen's edge (it did by up to 8 px at 360 px and 15 px at 768 px for the first frames of the morph).
- Sign-off, owner decision 162 (2026-12-23, clinician role): the booth's T.C. and microphone lines (`boothErrors`, 45 per language) are signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural), recorded in `docs/review/signoff-162-tc-mic.md` and pinned by hash in `tests/unit/tcErrors.test.tsx`. The two lines not on the signed list, the no-speech notice and the screen reader's last-two-digits sentence, stay drafts and are not shown (`BOOTH_ERRORS_UNSIGNED`).
- Booth T.C. and microphone error states, and the glass + squircle primitives (on-site report, items 1 and 2). Every T.C. refusal was invisible on the stage: its line used `.sg-note`, the notepad's class (0 px wide, transparent). Each outcome of the entry, the lookup and the session start (wrong length and check digits, checked on the kiosk before any lookup; not found / no appointment today / service down, which the api keeps as one `404`; rate-limited with a `Retry-After` countdown; network or TLS; api error; kiosk refused; ticket expired; appointment gone; another department; open on another kiosk; start failed; a child's appointment) is now one state in the tray (`stage/tcErrors.ts`, `TcNotice.tsx`): a short title, what to do next, and "Numarayı düzelt" / "Tekrar dene" / "Baştan yaz"; a correctable number is kept for 60 s, masked but for its last two digits. The single "Mikrofona ulaşamadım" line is split into permission denied, no device, device busy, voice consent missing (4403), relay down or closed, and no speech (`MicFault` in `hooks/useStt.ts`, `MicNotice.tsx`), each with typing offered. Codes never reach the patient: they go to the booth event log with a trace id (`lib/boothEvents.ts`, `recentBoothEvents()` for the report flow). Shared primitives `GlassButton`, `SquircleChip`, `GlassDialog` / `GlassSheet`, `GlassNotice` (`stage/GlassUi.tsx`, `glass-ui.css`): every `Dialog` is now a glass squircle with a plain scrim (no full-screen blur), `@onvizit/ui` buttons on the stage take the same look, and the stage's keys, tiles, fields, sheets and tray get the icons' superellipse corners; solid fallbacks for a weak GPU, reduced transparency and more contrast. New patient lines (tr, and en/ar/ru drafts) are under `boothErrors`, PENDING SIGN-OFF.
- Voices chosen by each character's sex (owner decision 164): Viva is female, Vida is male and Vela is female (owner decision 172) (`onvizit_protocols.voices.CHARACTER_SEX`). Each character has a voice setting under *Settings › Voice*: `voices.viva.cloud_voice_id`, `voices.vida.cloud_voice_id` and `voices.vela.on_prem_voice` (empty = `tts.voice`). The sex of each voice comes from the voice catalogue (`onvizit_protocols/voice_catalogue.json`), and a pod lists the voices installed on it in `voices.on_prem_sexes` because the on-prem engine reports no sex. A voice of the other sex is refused when it is saved (422, with the reason in `message_tr`; `onvizitctl settings set` prints it too). Both generators refuse it as well: the cloud clip build, the catalogue's cloud renders and live speech (`voice/characters.py`), and the on-prem endpoint. The clip manifest is checked by `verify_manifest.py` and `onvizitctl verify` (`vida_voice_is_female_not_male`), and `onvizitctl acceptance` gains a `voices by sex` row (`onvizit-admin voices check`). A voice of unknown sex gives a warning, never a pass.
- Dependency scan in the kit build (#401): `build_bundle.sh` scans the kit's Python wheels (uv.lock, no dev group, our own wheels left out) with osv-scanner and the workspace's production npm packages with `pnpm audit --prod` (`scripts/bundle/dep_scan.py`), and stops on a critical or high finding that has a fixed version unless `scripts/bundle/dep-scan-allowlist.toml` accepts it with a reason and an expiry at most 366 days ahead (an expired entry accepts nothing; an unused one is listed). The report, `DEPENDENCY-SCAN.json`, is in the kit (package names, versions, advisory ids, severities, fixed versions, the allowlist's reasons; no path, host or secret) and beside the `.run` file; `--no-dep-scan` writes a `not_run` report instead (the installer tests use it). The bundle workflow installs osv-scanner 2.2.2 (pinned, SHA-256 checked), uploads the report and puts its summary in the job summary. First run (2026-12-23): no finding in the kit's scope (63 wheels, 124 npm packages), so the allowlist is empty.
- Retention rounds in `onvizitctl health` and the admin panel (#401): the api's research-record and trace/line-report rounds and the speech service's session-clip purge leave their last run in `var/run/jobs/<job>.json` (`ONVIZIT_JOB_STATE_DIR`, `onvizit_obs.jobruns`: times, outcome, counts, an error class name; no path or patient data). `onvizitctl health` has an advisory check per round, `retention.research`, `retention.traces`, `retention.session_clips`: `ok ran` (last good run, hours since, what it deleted), `warn overdue` past its period plus one hour, `warn last_round_failed`, `fail never_ran` / `never_succeeded`, `skipped not_scheduled` (the research round without the pre-visit flow); they never change the exit code. A late or failed round is a pod-health alert (kind `retention`), and *Bağlantılar* → *Sunucu durumu* lists every round's last run (*Saklama süresi işleri*). `docs/ops/install.md`: Retention rounds.
- The api's interactive docs are off in the on-prem profile (#401): `/docs`, `/redoc`, `/openapi.json` answer 404 on the pod, as they already did for the speech and metrics services' docs pages, and the speech service's `/openapi.json` is 404 on the pod too; the cloud and development keep them (schemathesis runs on `/openapi.json`). Tests in `test_onprem_boot.py` and the speech service's `test_api_docs.py`.
- Sign-off, owner decision 166 (2026-12-23): the two `boothErrors` lines #363 added beyond the sign-off list, the no-speech notice and the screen reader's last-two-digits sentence, are signed (Russian title "Я Вас не слышу", polite form capitalised) and shown; every line is now in `BOOTH_ERRORS_SIGNED` with its decision, and a line not there is never shown. Fix: the answer tray's content stands on the tray's centre, not its start edge, so while the keypad morphs into a wider state card the card never runs past the screen's edge (it did by up to 8 px at 360 px and 15 px at 768 px for the first frames of the morph).
- Sign-off, owner decision 162 (2026-12-23, clinician role): the booth's T.C. and microphone lines (`boothErrors`, 45 per language) are signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural), recorded in `docs/review/signoff-162-tc-mic.md` and pinned by hash in `tests/unit/tcErrors.test.tsx`. The two lines not on the signed list, the no-speech notice and the screen reader's last-two-digits sentence, stay drafts and are not shown (`BOOTH_ERRORS_UNSIGNED`).
- Booth T.C. and microphone error states, and the glass + squircle primitives (on-site report, items 1 and 2). Every T.C. refusal was invisible on the stage: its line used `.sg-note`, the notepad's class (0 px wide, transparent). Each outcome of the entry, the lookup and the session start (wrong length and check digits, checked on the kiosk before any lookup; not found / no appointment today / service down, which the api keeps as one `404`; rate-limited with a `Retry-After` countdown; network or TLS; api error; kiosk refused; ticket expired; appointment gone; another department; open on another kiosk; start failed; a child's appointment) is now one state in the tray (`stage/tcErrors.ts`, `TcNotice.tsx`): a short title, what to do next, and "Numarayı düzelt" / "Tekrar dene" / "Baştan yaz"; a correctable number is kept for 60 s, masked but for its last two digits. The single "Mikrofona ulaşamadım" line is split into permission denied, no device, device busy, voice consent missing (4403), relay down or closed, and no speech (`MicFault` in `hooks/useStt.ts`, `MicNotice.tsx`), each with typing offered. Codes never reach the patient: they go to the booth event log with a trace id (`lib/boothEvents.ts`, `recentBoothEvents()` for the report flow). Shared primitives `GlassButton`, `SquircleChip`, `GlassDialog` / `GlassSheet`, `GlassNotice` (`stage/GlassUi.tsx`, `glass-ui.css`): every `Dialog` is now a glass squircle with a plain scrim (no full-screen blur), `@onvizit/ui` buttons on the stage take the same look, and the stage's keys, tiles, fields, sheets and tray get the icons' superellipse corners; solid fallbacks for a weak GPU, reduced transparency and more contrast. New patient lines (tr, and en/ar/ru drafts) are under `boothErrors`, PENDING SIGN-OFF.
- Russian patient buttons in gender-neutral wording (owner decision 184, AI-draft basis of decision 144): "Это всё", "Можно начинать", "Мне тяжело продолжать, давайте закончим" (stage and chat view) and the child's "Я буду отвечать на вопросы" replace "Я закончил", "Я готов", "Я устал(а)" and "…сам"; recorded in `content/phrases/SIGNOFF.md`, kept by `tests/unit/ruFeminine.test.ts`.
- Russian: Viva and Vela speak of themselves in the feminine (owner decision 175, after decisions 164 and 172): the 20 assistant lines of `ru.ts` that said "я записал(а)", "понял", "подготовил(а)", "обновил", "расслышал" or "Готов" now say "записала", "поняла", "подготовила", "обновила", "расслышала", "Готова" (AI-draft basis of decision 144; recorded in `content/phrases/SIGNOFF.md`). `tests/unit/ruFeminine.test.ts` fails on any assistant line with a masculine-only or "(а)" past form; the patient's own buttons are left for the owner.
- Booth errors, the patient side (owner decision 168, Turkish signed): the signed T.C. notices stay where the patient can act (number incomplete, number looks wrong, no appointment found, time ran out, appointment no longer shown); every failure the patient cannot fix (too many attempts, connection, server or start failure, another department, open on another screen, kiosk not available or 401/403, anything unknown) shows one calm screen instead: "Şu anda devam edemiyoruz." / "Lütfen bir görevliye başvurun.", one large "Başa dön" (back to an empty number; the lookup ticket is deleted), a small "Kod: B-7K3Q" with the reference code the admin panel finds it by, and a return to the start after 30 s; no staff call, no code, count, status or English (`stage/HaltScreen.tsx`, `tcErrors.HALT`). An error no answer carries (no connection, an unreadable answer) is reported by the booth (`POST /api/v1/booth/errors`) and its code appears once the report gets through. A completed pre-visit for the same appointment says "Bu randevu için ön görüşmeniz tamamlandı." The en/ar/ru drafts are held for the owner; until signed, those screens show decision 162's signed lines closest in meaning in their own language. Copy audit: `tests/unit/errorWording.test.ts` (no status code or error-class name in any rendered booth text; every unfixable outcome routed to the calm screen). Record: `docs/review/signoff-168-booth-errors.md`.
- Admin panel: "Kiosk hataları" (`/kiosk-hatalari/`, beside Bağlantılar, every admin): booth errors by reference code, filters by class, kiosk and time window, the kiosks the lookup limit held and "Bu kiosk için sınırı sıfırla" (`platform_operator` only); today's count is the menu link's badge (read once per page load). A self-contained screen on the panel's tokens, to move into the redesigned shell as it is.
- Kiosk errors (owner request after the booth was held by the per-kiosk lookup limit): every booth error gets a short reference code made on the server (`B-` and four Crockford base32 characters, unique per kiosk and day) and returned in the error body as `error.reference`; one `kiosk_error` row keeps the code, the kiosk (rate-limit key and label), the time, the class (`rate_limited`, `lookup_failed`, `start_failed`, `network`, `server`, `client`), the endpoint's route template, the code and status, and the correlation id (the gateway's `X-Request-Id`, else the trace id), never a T.C. number, an answer or patient text (migration `0034_kiosk_errors`; kept as audit rows are). Normal outcomes get no row (no appointment, an invalid number, a number outside the bounds, staff already called). A failed appointment service is recorded, but its "no result" answer stays byte-identical to "no appointment" (onprem-v1 section 5.3), so it carries no code. The booth reports what no answer carries (`POST /api/v1/booth/errors`: `network`, `client`; a path is stored as a template). Admin API: `GET /admin/v1/kiosk-errors` (search by code, class, kiosk, window; counts; rate-limit hits per kiosk and whether it is held now), `GET /admin/v1/kiosk-errors/summary` (today's count for the menu badge and Genel bakış), and `POST /admin/v1/kiosk-errors/reset-limit` ("Bu kiosk için sınırı sıfırla": `platform_operator` only, audited as `kiosk.lookup_limit_reset`; clears that kiosk's lookup counter, the limits stay).
- Dependency scan in the kit build (#401): `build_bundle.sh` scans the kit's Python wheels (uv.lock, no dev group, our own wheels left out) with osv-scanner and the workspace's production npm packages with `pnpm audit --prod` (`scripts/bundle/dep_scan.py`), and stops on a critical or high finding that has a fixed version unless `scripts/bundle/dep-scan-allowlist.toml` accepts it with a reason and an expiry at most 366 days ahead (an expired entry accepts nothing; an unused one is listed). The report, `DEPENDENCY-SCAN.json`, is in the kit (package names, versions, advisory ids, severities, fixed versions, the allowlist's reasons; no path, host or secret) and beside the `.run` file; `--no-dep-scan` writes a `not_run` report instead (the installer tests use it). The bundle workflow installs osv-scanner 2.2.2 (pinned, SHA-256 checked), uploads the report and puts its summary in the job summary. First run (2026-12-23): no finding in the kit's scope (63 wheels, 124 npm packages), so the allowlist is empty.
- Retention rounds in `onvizitctl health` and the admin panel (#401): the api's research-record and trace/line-report rounds and the speech service's session-clip purge leave their last run in `var/run/jobs/<job>.json` (`ONVIZIT_JOB_STATE_DIR`, `onvizit_obs.jobruns`: times, outcome, counts, an error class name; no path or patient data). `onvizitctl health` has an advisory check per round, `retention.research`, `retention.traces`, `retention.session_clips`: `ok ran` (last good run, hours since, what it deleted), `warn overdue` past its period plus one hour, `warn last_round_failed`, `fail never_ran` / `never_succeeded`, `skipped not_scheduled` (the research round without the pre-visit flow); they never change the exit code. A late or failed round is a pod-health alert (kind `retention`), and *Bağlantılar* → *Sunucu durumu* lists every round's last run (*Saklama süresi işleri*). `docs/ops/install.md`: Retention rounds.
- The api's interactive docs are off in the on-prem profile (#401): `/docs`, `/redoc`, `/openapi.json` answer 404 on the pod, as they already did for the speech and metrics services' docs pages, and the speech service's `/openapi.json` is 404 on the pod too; the cloud and development keep them (schemathesis runs on `/openapi.json`). Tests in `test_onprem_boot.py` and the speech service's `test_api_docs.py`.
- Sign-off, owner decision 166 (2026-12-23): the two `boothErrors` lines #363 added beyond the sign-off list, the no-speech notice and the screen reader's last-two-digits sentence, are signed (Russian title "Я Вас не слышу", polite form capitalised) and shown; every line is now in `BOOTH_ERRORS_SIGNED` with its decision, and a line not there is never shown. Fix: the answer tray's content stands on the tray's centre, not its start edge, so while the keypad morphs into a wider state card the card never runs past the screen's edge (it did by up to 8 px at 360 px and 15 px at 768 px for the first frames of the morph).
- Sign-off, owner decision 162 (2026-12-23, clinician role): the booth's T.C. and microphone lines (`boothErrors`, 45 per language) are signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural), recorded in `docs/review/signoff-162-tc-mic.md` and pinned by hash in `tests/unit/tcErrors.test.tsx`. The two lines not on the signed list, the no-speech notice and the screen reader's last-two-digits sentence, stay drafts and are not shown (`BOOTH_ERRORS_UNSIGNED`).
- Booth T.C. and microphone error states, and the glass + squircle primitives (on-site report, items 1 and 2). Every T.C. refusal was invisible on the stage: its line used `.sg-note`, the notepad's class (0 px wide, transparent). Each outcome of the entry, the lookup and the session start (wrong length and check digits, checked on the kiosk before any lookup; not found / no appointment today / service down, which the api keeps as one `404`; rate-limited with a `Retry-After` countdown; network or TLS; api error; kiosk refused; ticket expired; appointment gone; another department; open on another kiosk; start failed; a child's appointment) is now one state in the tray (`stage/tcErrors.ts`, `TcNotice.tsx`): a short title, what to do next, and "Numarayı düzelt" / "Tekrar dene" / "Baştan yaz"; a correctable number is kept for 60 s, masked but for its last two digits. The single "Mikrofona ulaşamadım" line is split into permission denied, no device, device busy, voice consent missing (4403), relay down or closed, and no speech (`MicFault` in `hooks/useStt.ts`, `MicNotice.tsx`), each with typing offered. Codes never reach the patient: they go to the booth event log with a trace id (`lib/boothEvents.ts`, `recentBoothEvents()` for the report flow). Shared primitives `GlassButton`, `SquircleChip`, `GlassDialog` / `GlassSheet`, `GlassNotice` (`stage/GlassUi.tsx`, `glass-ui.css`): every `Dialog` is now a glass squircle with a plain scrim (no full-screen blur), `@onvizit/ui` buttons on the stage take the same look, and the stage's keys, tiles, fields, sheets and tray get the icons' superellipse corners; solid fallbacks for a weak GPU, reduced transparency and more contrast. New patient lines (tr, and en/ar/ru drafts) are under `boothErrors`, PENDING SIGN-OFF.
- The orb logo in the booth (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit" (Manrope 700), as `BrandMark` (a static SVG: the booth header, the assistant's name row, the selection tick, the icons) and `BrandOrb` (the turning CSS orb, transform only), both in `@onvizit/ui/brand` with the shared halo, palette and frame guard. It replaces the old squircle mark everywhere in the booth (`components/BrandMark.tsx` removed); new favicon (`favicon.svg`, `favicon.ico`) and apple icon. The pod's welcome: the logo arrives with "Merhaba, hoş geldiniz! Ben Viva." (the line of decision 45, in the four languages), and its orb travels to Viva and she resolves out of it (2.2 s, once per page, a tap skips it); the onboarding pages (T.C. number, the appointments, the verification, the consent) change with a 420 ms orb wipe, and have a halo with a shifting teal, lilac and pearl tint and a slowly morphing, uneven edge behind or around their card. Once the pre-visit starts there is no orb and no halo: Viva floats in the page as before. A frame guard shows the still version (a still orb, 120 ms cross-fades) when the first second's p95 frame time is over 20 ms; `prefers-reduced-motion` gives the same, and `prefers-reduced-transparency` drops the translucent layers. Kiosk acceptance: `docs/ops/kiosk-gpu.md` (`chrome://gpu` hardware compositing). The Vivax mark and name are unchanged.
- Media pairing for the site kit: the on-prem stack now carries main's clip manifest (5f82d1007a8f, #262), so its kits pair with the pack on `media/pack`. `install.sh --media` warns at the bundle check, before anything changes, when the pack was made for another clip manifest, and again when it is refused, with the pack that fits ("this kit expects media pack onvizit-media-<id>.tar; download it with scripts/ops/move-kit.sh --media <id>"; `onvizitctl media import` says the same). `scripts/ops/move-kit.sh --media <id>` downloads that pack only, from the tip of `media/pack` or the newest commit of the branch that still holds it, and the kit's `install.sh` never hands a media delta to the installer as the pack.
- Owner decision 159: the booth waits for the model's reading of the story before the first question again, on every profile. The background story reading is now only the pod's admin setting `model.story_reading` (`wait` default, `background`; Settings › Model, live, in the settings registry and the contract), never the default; `ONVIZIT_NARRATIVE_EXTRACTION` is gone and is ignored if still set. The wait is bounded by the extraction lane's deadline (`model.timeout_ms.extraction` + 3 s): past it the turn goes on with the rules' reading, `narrative_wait_cut ... mode=wait` is logged (codes only) and on the pod the model reads the turn again in the background, so no later answer waits for it. A red flag that late reading tells as "yes" is the next question even when the story had closed and its module is not open yet (engine: late-read red flags are pinned like the one that closed the story; ordering only, P2); confirmed, the row is red. Prefetch, the end texts in the background, the speech made ready ahead, `Server-Timing`, `latency-sim` and the fan-out cap are kept.
- Booth latency, measured per step and then cut (`docs/handoff/latency-research.md`). Measure: every booth route answers with a `Server-Timing` header (durations by cause only: `lane-<lane>`, `prefetch-<lane>`, `tts`, `db`, `total`; `ONVIZIT_SERVER_TIMING`), and `onvizitctl latency-sim` (also `scripts/ops/latency_sim.py`, `--local` for the 6 s, 2-slot model stand-in) drives the acceptance test patients through the booth with a reading pause per screen and prints "answer → next screen" and "→ its audio" as p50/p90/p95/p99 per department, split into planner, extraction, judge, TTS, DB and other. Fix: answer-conditioned prefetch (`ONVIZIT_PREFETCH=on`, `prefetch.py`): while the patient reads, the screen's likely answers ("that's all", "no"/"yes"/"I don't know" to the last question, "all correct") are played through the engine on a copy of the log and the lane calls of each future are made ahead at the speech service's background priority (`X-Onvizit-Priority`); the answer takes a prefetched call only when its own call is byte for byte the same, every check still runs on the actual answer, a future with a red flag or another triage level is never played, and calls for another answer are cancelled with their model request (`onvizit_api_prefetch_total{lane,outcome}`). Story turns read in the background (since owner decision 159 only the pod's admin setting `model.story_reading` = `background`, off by default): a turn the story's red-flag rules see nothing in is stored with the rules' reading (`skipped: "streamed"`) and read by the model while the booth goes on, as the R6-M1 late read; the request that ends the questions applies a reading still running, and the planner then runs off the patient's path (`onvizit_api_narrative_extraction_total{mode}`); turns the rules see a red flag in wait as before. Prompts keep the signed prompt first and the patient's words last, so the model server's prefix cache (vLLM `--enable-prefix-caching`, recommended to the hospital) is reused. Against the stand-in over two visits, all steps: p50 0.70 → 0.62 s, p90 1.59 → 0.93, p95 6.62 → 1.09, p99 14.2 → 13.7 (the end-check write, bound by the 12 s text deadline on one background slot; its note and story are now the model's instead of the deadline's templates), over 1 s 19% → 7%. After the site run of 2026-12-22 (17 waits over 10 s, a long story that ended with no answer): a turn the rules see a red flag in, and the end of the questions, wait for a streamed reading `ONVIZIT_NARRATIVE_WAIT_S` (8 s) at most, then go on with the rules' reading (`narrative_wait_cut`), so the booth always answers; the note and the story are made in the background once the end check is done (`ONVIZIT_PREVISIT_TEXTS=background`, no transaction held open meanwhile; the read-back answers `story_not_ready`, the booth's preparing view, until they are in); the speech service asks at most `ONVIZIT_EXTRACT_FANOUT_PARALLEL` (2) chunks of one reading at once; and the lines of the next two questions are made ready while the patient answers. At the site's latencies (extraction 22 s, note and story 20 s each), with the story waiting as decided (decision 159), "that's all" went from 6.5–6.9 s to 3.2–3.5 s and the end check from 13.5–14.1 s to 1.2–1.5 s; the story turn stays about 22 s by the owner's choice (p50 0.56 → 0.55 s, p90 1.12 → 1.51, p95 13.5 → 6.6, p99 22.5 → 22.5).
- Model lanes at the hospital's pace (sim review r31, `docs/handoff/sim-review-r31-live.md`, F1 F2 F3 F6). F1: an answer waits for the model's reading of its words only where it can change what is asked next (`ONVIZIT_REPLY_EXTRACTION=auto`, the default; `always` is the earlier behaviour): a reply the reader used every word of ("hayır", "evet", "bilmiyorum", a number, an option's words) makes no extraction call; free text that names a red flag of the department is read before the next question, as before; any other free text is stored with the rules' reading at once and read by the model after the answer (`onvizit_api.reply_extractions`), its facts added under the session's log lock as pending told facts for the end check (P2), and the answer that ends the questions applies a reading still running, so nothing is lost to a late answer. Against a 6 s, 2-slot model over a dahiliye visit with typed replies the median answer wait went from 6.22 s to 0.18 s (p95 6.29 s to 0.24 s; the one red-flag reply still waits 6.1 s); `onvizit_api_reply_extraction_total{mode}`. F2: extraction sends `model.max_output.extraction` (256; the opening story four times it, at most 1500) and a tighter schema (one fact per item shown at most, a reply 6 facts with 160-character quotes); an answer cut at the budget (`finish_reason: length`) keeps its complete facts, or is asked once more for at most 3 short ones (`onvizit_inference_extraction_truncated_total{action}`); `model_call` logs `completion_tokens` and `finish_reason`. F3: the note prompt `note.v2` is sent only the facts a model sentence may state (the fixed ones never: no `template_only`), with the exact words it may use, every label word of a yes fact, short sentences and a worked example the signed guards keep; `model.note.model_text` (`on` / `off` / `auto`, default `auto` on the pod) stops asking after three notes in a row kept under half of their model sentences (the next 20 are the template text, no model wait); the guards are unchanged. Keep rate on `evals/datasets/note_prompt_drafts.yaml`: note.v1-style drafts (the live round's codes) 1 of 11, note.v2-style drafts 11 of 13; `grounding_drafts.yaml` still 15 of 15; the live keep rate is for the next pod run. F6: 4xx answers of the model endpoint are counted per lane (`/internal/models/live`, the readiness answer, the panel's Bağlantılar page) and after 5 in 5 minutes the lane warns (`model_client_errors_repeated` at ERROR, `onvizitctl health` check `model.client_errors`); the endpoint's own refusals (401, 402, 403, 404, 429) count against the breaker like a 5xx, a 400 the JSON-mode step-down handles does not.
- Media deltas carry mouth envelopes (`mascot/mouth/<clip sha>.json`): `scripts/bundle/media_delta.py --mouth DIR` adds the envelope of every new clip, or, with the same manifest as `--from` and `--to`, makes a delta of envelopes only; `onvizitctl media apply-delta` checks each envelope against its clip's audio, adds or replaces it in the one atomic swap, and the same delta again says unchanged. `media import` refuses a pack whose envelope is not its clip's.
- Media deltas: `onvizitctl media apply-delta FILE|-` adds only the new clips of a newer clip manifest to the pack in use (`onvizit-media-delta-<from>-<to>.tar`, made by `scripts/bundle/media_delta.py`). It checks every hash and reproduces the manifest `<to>` byte for byte, rebuilds the media beside `var/media` with hard links, checks it whole and swaps it in one rename. A refused delta changes nothing, the same delta again changes nothing, and the pack stays bound to the installed release (`release_clip_manifest_sha256`).
- The orb logo in the booth (owner decision 156): the iridescent orb is the body of the Ö of "Önvizit" (Manrope 700), as `BrandMark` (a static SVG: the booth header, the assistant's name row, the selection tick, the icons) and `BrandOrb` (the turning CSS orb, transform only), both in `@onvizit/ui/brand` with the shared halo, palette and frame guard. It replaces the old squircle mark everywhere in the booth (`components/BrandMark.tsx` removed); new favicon (`favicon.svg`, `favicon.ico`) and apple icon. The pod's welcome: the logo arrives with "Merhaba, hoş geldiniz! Ben Viva." (the line of decision 45, in the four languages), and its orb travels to Viva and she resolves out of it (2.2 s, once per page, a tap skips it); the onboarding pages (T.C. number, the appointments, the verification, the consent) change with a 420 ms orb wipe, and have a halo with a shifting teal, lilac and pearl tint and a slowly morphing, uneven edge behind or around their card. Once the pre-visit starts there is no orb and no halo: Viva floats in the page as before. A frame guard shows the still version (a still orb, 120 ms cross-fades) when the first second's p95 frame time is over 20 ms; `prefers-reduced-motion` gives the same, and `prefers-reduced-transparency` drops the translucent layers. Kiosk acceptance: `docs/ops/kiosk-gpu.md` (`chrome://gpu` hardware compositing). The Vivax mark and name are unchanged.
- Booth "Sorun bildir" (RB-57, owner's redesign note): the stage's flag icon is now a labelled "Sorun bildir" button (icon and text, 52 px) at the inline end of the control row, in the same place on every stage screen and never on the RED screen. Its sheet is a real modal dialog (`role=dialog`, `aria-modal`, the page behind inert, Tab kept inside, Escape and the system back gesture close it) that quotes the line being reported ("Bildirdiğiniz cümle", taken when the sheet opens: the line on screen, said aloud or not), with an "Önceki cümle" switch and "Tekrar dinle"; the reasons are seven large single-column cards with icons in a radio group (Ses yok / duyulmuyor, Yanlış telaffuz, Soruyu anlamadım, Yanıtımı yanlış anladı / yanlış yazdı, Çok yavaş / bekletti, Görüntü sorunu, Başka bir şey), never cut short; an optional note of at most 200 characters with a counter and "Adınızı, T.C. numaranızı ya da sağlık bilginizi yazmayın" (de-identified by the api as before); equal-width "Vazgeç" / "Gönder" pinned to the bottom inside the safe area, "Gönder" visibly waiting for a reason (text 6:1, edge 3.9:1); an in-sheet thank-you for 2.2 s, then focus back to the question's answer controls. Works at 360 px and with A+. en/ar/ru are AI drafts (formal address; Arabic in the formal plural) awaiting native review. No voice note. Data (migration `0029_line_report_detail`): `line_report` gains `reported_at` (the full time), `screen`, `app_version`, `kit_version` (the department pack's hash) and `line_key` (repeated reports of one line counted together); rows already kept are backfilled. The admin's *Satır bildirimleri* lists by line by default (`GET /admin/v1/line-reports/lines`): the count, open reports, reasons, first and last time, screens and builds, the latest notes, the clip to play, the question in *Sorular*, "Bu satırı yeniden üret" (the voice quote for that line's catalogue text, started only on confirm) and "Tümü ele alındı" (`POST /admin/v1/line-reports/lines/{line_key}/handled`, one audit row). "Ses yok" reports raise the speech (TTS) row of *Bağlantılar* (`booth_reports` on `GET /admin/v1/telemetry/endpoints`: a warning from one in the last hour, an alarm from three). Contract section 16.1.
- Media pairing for the site kit: the on-prem stack now carries main's clip manifest (5f82d1007a8f, #262), so its kits pair with the pack on `media/pack`. `install.sh --media` warns at the bundle check, before anything changes, when the pack was made for another clip manifest, and again when it is refused, with the pack that fits ("this kit expects media pack onvizit-media-<id>.tar; download it with scripts/ops/move-kit.sh --media <id>"; `onvizitctl media import` says the same). `scripts/ops/move-kit.sh --media <id>` downloads that pack only, from the tip of `media/pack` or the newest commit of the branch that still holds it, and the kit's `install.sh` never hands a media delta to the installer as the pack.
- Booth boot without a flash of the old screen (owner report: "for a fraction of a second the booth loads the old UI, then the new UI"). Cause: the booth drew its chat-view frame and a loading card with the default settings while `GET /api/v1/booth/presentation` was on its way, so the pod painted that frame (and, before it, a page of another colour) before its stage; no service worker or stale cache was involved, the gateway already sends `index.html` as `no-store`, hashed `_next/static/` files as immutable and the rest as `no-cache`. Now nothing of either view is drawn until the settings say which one runs: a boot splash in the first screen's page colour (`apps/patient-web/src/booth/Boot.tsx`) is the exported page itself, its style is inlined in the document head (hash-allowed on the pod, nonce in server mode) and also keeps the body in that colour while the document is still arriving, the stage's chunks load on it, and a session under way loads its state beside the settings and never reads them again. Tests: `tests/e2e/bootFlash.spec.ts` and `tests/static/bootFlash.spec.ts` record every painted frame of a reload at 768×1024 and 1280×800 and fail on any frame that is neither the splash nor the first screen (and on the chat frame or a loading card ever being mounted); `tests/unit/bootGate.test.tsx`; the gateway test `test_a_new_release_is_seen_at_once_and_nothing_of_the_old_one_is_kept`.
- Owner decisions 181 and 183: on the pod Viva's live lines (the summary read-back, a host line with no clip) are said in her own female on-prem voice where `voices.viva.on_prem_voice` names one (speaker `viva`, so "Dinle" moves her mouth there too), else by Vela as before; the api's session speech asks the host's line with no speaker and takes the speaker the speech service names. Vela's cloud clips have her own key (`speaker_clip_sha256(..., "vela")`), are played on the cloud profile only (the pod keeps her on-prem live voice), are allowed by the voice rule as cloud entries, and `verify_manifest.py` refuses one under the host's key; the voice agent's 28 staged Vela clips (7 lines in tr/en/ar/ru) are in `content/clips/manifest.json` under her keys.
- Vida's 184 voice clips (decision 182): his 52 prepared follow-up questions (`voices.asker`, 46 texts) in tr/en/ar/ru, in his male voice ("Ozzano", 2PwDxni9MpXdYqgALrBh, Viva's model and settings, fingerprint b8dbd8a0a9539f65), entered under his own clip keys (`speaker_clip_sha256(..., "vida")`) as `speaker: vida`, so Viva's clips of the same texts stay hers. 10,008 characters; dry run and quote first. Their mouth envelopes travel in the media delta on `media/pack`.
- Vida's clips have a key of their own (`speaker_clip_sha256`: sha256("vida:" + the usual data), i.e. `sha256("vida:" + spoken)` in Turkish and `sha256("vida:<lang>:" + spoken)` otherwise; `onvizit_inference.hashing.clip_key(spoken, lang, "vida")` the same), so Viva's clip of a text both ask stays hers: Vida's question looks up his key (Vela while it is missing), Viva's the usual key. `colleague.mode` now defaults to `video` (owner: "video and voice for Viva and Vida"; his figure only while he speaks); `voice_only` and `off` stay admin choices.
- Who asks (owner decisions 177, 178; docs/contracts/onprem-v1.md 7.6): Viva asks the main questions; Vida, after the hand-over line, asks the department's prepared follow-up questions (`onvizit_protocols.voices.asker`: an item of the department pack itself, in `details`, tier T2/T3, not a red flag; `CompiledPack.own_items`; 52 items in 12 departments), in his own clip of exactly that text, else Vela says it until his clip is rendered; Vela asks only what the model writes. On the cloud and with `colleague.mode: off` every signed question stays Viva's. "Dinle" on the story sheet moves Viva's mouth with the read-back while it sounds (never with Vela's voice). Tests: protocols `test_asker`, api `test_voice_identity` (per kind, his clip or Vela, no colleague on the cloud), e2e `castAv.spec.ts` (Vida introduced, his prepared follow-up with his figure and mouth only while he speaks; a model-written question by Vela, no figure; "Dinle").
- No nod without an event in the call either (owner's rule): her idle loop (`idle.mp4`) dips her head at about 4 s and winks at 3.5 s every 6.16 s, and the colleague's dips twice, so at rest (waiting, looking up to listen) and while she talks with no lip-synced video each stands in their still pose (the idle loop's first frame), breathing a little (reduced motion: still), with the voice-driven mouth over it; the nod clip plays only as the reaction to a settled answer, once. Test: e2e `restNod.spec.ts` (10 s of waiting: no nod frame; one answer: at most one nod).
- Booth playback robustness (`StageScreen`, `Mascot`, `useSpeech.preload`): the next lines of a turn load while the current one is said (their clips and mouth envelopes, or their live speech); the idle loop under her talking mouth keeps running, so her mouth shows from the first sound; a line video stops with its voice (never its last frame left with an open mouth); a long line is no longer cut visually by the 12 s safety net while its voice still sounds; the colleague's mouth moves only with his own voice (a host line held for a stale video no longer moved it). Tests: e2e `avSync.spec.ts` (start, end and drift on the voice's clock, 1280x800 and 1080x1920; a Turkish line with its video, an English line without, a live line) and `castAv.spec.ts` (Vida on stage with his own clip and mouth, Viva's closed; Vela voice only, no figure, no mouth).
- Pod: a line sent to `/tts` with no speaker (the hearing lines, the booth's fixed texts) is Viva's where her pre-rendered clip of exactly that text is on the pod, Vela's only where there is none (it used to be Vela's at once). The shipped clips count although they carry no voice side file, provided the clip manifest (now given to inference as `ONVIZIT_CLIPS_MANIFEST`) lists them as Viva's, and the clip store finds the flat `<sha>.mp3` of a release's or a media pack's clip folder (it looked under `clips/clips/`).
- Voice and video stay in sync in every language (`lib/mouthEnvelope.ts`, `stage/MouthLayer.tsx`, `lib/voiceClock.ts`). A line with no lip-synced video (most en/ar/ru lines, live speech) is no longer said over the free-running speaking loop, whose mouth moved before the voice, through its pauses and after it: the character stays in her rest pose and her mouth opens and closes with the voice, read from the clip's mouth envelope on the voice's own clock (`audio.currentTime`), so it opens with the first sound and is closed whenever the voice is quiet, paused, stalled or over. The open mouths are cut from Viva's and Vida's own speaking loops, aligned to their idle loops' first frame, which is their still (`scripts/media/mouth_sprites.py`, nothing generated; the head track is kept for a mouth over a moving clip); reduced motion keeps two shapes. Envelopes come from the media pack (`mascot/mouth/<clip sha>.json`, made by `python -m onvizit_inference.voice.mouth`, by `onvizit-clipbuild --mouth DIR` and by `media_pack.sh`), else the booth decodes the clip itself with the same rule, else it follows the live playback level. Line videos now start on the voice's `playing` event (not `play`), resync beyond 80 ms at 16 % pace (a jump only beyond 0.3 s; p98 offset 35 ms against 275 ms before, measured on a loaded machine), are taken off after a 100 ms voice stall (no frozen open mouth) and put back on the voice's time after it; when a line video ends, is late or held, the idle face with the voice's mouth takes over. The next line's clip and envelope load while the current one is said.
- Sign-off, owner decision 162 (2026-12-23, clinician role): Vela's introduction (`vela_intro`) is signed as drafted, Turkish and en/ar/ru on the AI-draft basis of decision 144 (Arabic in the formal plural), so the opening now names her and she says it live with her badge. Recorded as a booth phrase template in `content/phrases` (SIGNOFF.md row; translations rehashed through `onvizit_protocols.phrases.source_sha256`) and in the booth's dictionary; `docs/review/signoff-162-vela.md`.
- Booth characters (owner addendum 2026-12-22, items 6 and 7). Vida is on screen while the opening line that names her is said: her card with her tablet by voice, her figure beside the host on video (the hand-over's layout); the signed intro lines are not reworded. Vela, who has no face on purpose, is the voice of every line with no playable pre-rendered clip: the booth asks for her by name (`POST /api/v1/tts` with `speaker: vela`, said only by the on-prem voice, never a stored clip and never the host's voice in her place), including #318's fallback for a clip missing on the pod; on the pod the inference service also gives the booth's own fixed texts to her. The speaker label drives the on-screen mark (`stage/cast.ts`): Viva her figure, Vida her card or figure, Vela a small sound-wave badge; the speaker cards now stand on the stage's liquid glass as squircles. Vela's own opening line is behind the key `vela_intro` (empty until the owner signs it; then she introduces herself, live, with her badge). `onvizitctl acceptance` gains `intro cast` (every character the opening names has a visual or a voice-only badge) and `vela <label>` (an unscripted line resolves to Vela with playable `audio/*`); its `voice` row now asks Vela for a missing clip and fails `not_vela:<item>` on another voice.
- Lip-sync playback follows the voice (`apps/patient-web/src/lib/voiceClock.ts`). The host's line video no longer runs on its own clock:
  - it starts when her voice clip is asked to play;
  - it takes up small offsets by playing up to 8 % faster or slower, and jumps only beyond 0.3 s;
  - it pauses with the voice;
  - if its lips have not moved 350 ms after the voice started, that line falls back to the generic speaking loop (mascot event `late`; the next line tries its video again);
  - the turn's line videos load while the lines before them are said.
  `scripts/bundle/remux_line_videos.sh` re-encodes the existing line videos for the next media pack, with no new render: H.264 Main, no B-frames, a keyframe every 12 frames, +faststart, same length to the frame. `scripts/media/lipsync_measure.cjs` measures the start delay and the A/V offset before and after.
- Booth T.C. screen: Viva introduces herself, then covers her eyes with her hand while the T.C. number is typed. After the patient's first touch she says her signed first intro line ("Merhaba, hoş geldiniz! Ben Viva.", `host.intro_lines[0]`, decision 45) once, with its pre-rendered clip and lip-sync. The stage intro then begins at its next line, so the line is not said twice. Once she has finished speaking, the first keypad key (a digit or erase) plays `cover_eyes`, in which she lifts her hand over her eyes and holds. She looks back (`uncover_eyes`) 1.2 s after the last key, at once when the 11th digit completes the number, and when the screen moves on. With reduced motion the held still `viva-covered.jpg` swaps in without the turn. She never takes input or makes a sound. The two clips are magi_2 renders from the master frame (20 credits, one take each), keyed to pure white, 720x720 H.264 High CRF 23 with a 12-frame GOP, about 1.5 to 1.8 s, preloaded on the screen. Without them in the manifest, her look-away footage from the pack stands in (`stage/eyes.ts`, `stage/useEyes.ts`, `stage/useTcIntro.ts`).
- Research consent, reading data named (owner decision 163): the on-prem research screen's first line now says that "metinleri okuma süreniz gibi ekran kullanım bilgileriniz" are kept for research, signed as revision 163 of the research text (clinician role, 2026-12-23) with `approved_sha256` from `researchTextSha256`; the booth offers joining only while the shown text hashes to it (`researchApproved`), so the old text is refused. The en/ar/ru translations are unconfirmed AI drafts held in `src/i18n/drafts163.ts` and not shown; en/ar/ru keep the decision-149 line, pinned by hash. Tests: `tests/unit/researchConsent163.test.tsx`.
- Research consent, reading data named (owner decision 163): the on-prem research screen's first line now says that "metinleri okuma süreniz gibi ekran kullanım bilgileriniz" are kept for research, signed as revision 163 of the research text (clinician role, 2026-12-23) with `approved_sha256` from `researchTextSha256`; the booth offers joining only while the shown text hashes to it (`researchApproved`), so the old text is refused. The en/ar/ru translations are signed as drafted (owner decision 170, AI-draft basis of decision 144) and shown from each dictionary, each pinned by its own `approved_sha256`; the decision-149 lines are refused. Tests: `tests/unit/researchConsent163.test.tsx`.
- Booth legal texts by deployment (#271 items 4 and 5, PR #322): the KVKK notice, the consent hints and the research screen now come in a `legal.cloud` and a `legal.onprem` variant in every booth language (`apps/patient-web/src/i18n/legal.ts`, `legalFor`), picked from the server's profile, never by the patient: the cloud BFF context carries `deployment` (its `ONVIZIT_DEPLOYMENT`) and `GET /api/v1/booth/presentation` now answers `deployment` (on the pod, where an older answer without it is taken as on-prem). The pod no longer says anything is processed abroad; it says the model and speech run on the hospital's own servers, that the summary and the doctor's note are stored there and passed on to the doctor, who may see it, retention by the hospital's policy, and that research audio is kept in the patient's own voice. The cloud text no longer says the summary is "only shown to you on this screen" (staff see it) and now says the voice goes abroad for speech-to-text and needs the AI consent. Consent hashes follow the variant shown. `LEGAL_FACTS` records what each profile does and `tests/unit/legal.test.tsx` reads the claims out of every shown text (stored, who sees it, to the doctor, abroad, in the hospital, voice converted) and fails on a claim the profile does not hold or on two texts that contradict; the pod's texts are scanned for abroad wording in all four languages. On the pod the booth's speech no longer waits for the AI consent (`speechAllowed` in the booth, `consent.speech_needs_ai` in the api: TTS of session text, "Dinle" and the STT relay); the model lanes keep it and the cloud is unchanged. Signed by the owner as drafted (owner decision 149, 2026-12-22: `signoff` filled in in every variant; en/ar/ru on the AI-draft basis, `review: ai_draft_native_review_pending`); KVKK requests go to the hospital's patient rights unit and no ICD-suggestion disclosure is added. The Arabic consent, KVKK and research screens now address the patient in the formal plural (decision 146's rule). The default consent text version is bumped to `kvkk-aydinlatma-v2` (`DEFAULT_TERMS_VERSION`, `.env.example`, compose, the acceptance and pod clients).
- On-site fixes 4 (kit gf29989b003, after the forms import): the admin panel's "Olay akışı" card works on the pod: `GET /admin/v1/events` (every admin role) gives the card's shape from the admin audit chain (24 hours, newest first, topics; no actor, no detail value, no visit access), and the card reads it inside the pod's panel instead of the cloud console's `/bff/ops/events` (was `http_404`). Text to speech: `audio_speech` sends only `input`, `response_format` and `model` when set; `voice` only when `tts.voice` names a voice other than `default`, `language` and `speed` only when set (`tts.strict_fields`, on by default; off gives the earlier body; `template` stays the escape hatch). Batch voice and video rendering: every render passes one gate per kind and provider, `media.render.max_parallel` (2) at once and `media.render.pace_ms` (250) apart; a 5xx answer is its own reason (`server_error`) and is tried again after 2 s and 6 s; lines whose last render failed stay listed (`GET /admin/v1/catalogue/media/failed`, "Üretilemeyen satırlar" on the Sorular page with "Yeniden üret"). "Ses/video eksik": the count includes the installed media pack's line videos (`line_videos.json` next to its clip manifest), so a line the pack covers is neither counted nor planned; on a pod with no paid provider the banner says videos are made on the offline path (Soru yönetimi › Klipler › "Klip talebi dışa aktar"), that missing lines are read live in the on-prem voice and that nothing paid is started; no provider balance is asked for then. Bağlantılar: a changed endpoint setting starts a "since the change" view (state `changed` until its next call, calls, error rate, last OK and last error since), so a fixed endpoint no longer reads "Hata" for the rest of the hour. inference.log: the modules' own loggers (`onvizit_inference.*`) write through the same formatted, redacting handler (they reached only Python's last-resort handler: no INFO line, bare warnings), and every catalogue render and endpoint probe writes a line; a test launches the service under the real supervisor and finds the `model_call` line in the log file.
- On-site fixes 4, voice (kit gf29989b003, "no voice at all"): the booth on the pod speaks again. The api's on-prem profile answers the two booth paths that the patient web server answers in the cloud and the static booth sends through the gateway: `POST /api/v1/tts` (speech for the session of the booth cookie, the rules of `POST /sessions/{id}/tts`) and `GET /api/v1/clips/<sha>.mp3` (the clip from the speech service); both were 404. The speech service's on-demand clips (`POST /tts`) and catalogue renders follow `tts.adapter`: the clip cache uses the same adapter as the live speech, swapped with it from the panel, and never asks ElevenLabs when the adapter is `http` or `fake` (502 `no_api_key` before). Vela's live lines are kept per text and played again while the endpoint's settings are unchanged. Tests: every address in the booth's api client is a route of the pod's api (OpenAPI and WebSocket) and passes the booth gateway; a question of a real visit is spoken by the real speech service through an http text-to-speech stub and played through the api; `/tts` never reaches ElevenLabs with another adapter.
- Booth boot without a flash of the old screen (owner report: "for a fraction of a second the booth loads the old UI, then the new UI"). Cause: the booth drew its chat-view frame and a loading card with the default settings while `GET /api/v1/booth/presentation` was on its way, so the pod painted that frame (and, before it, a page of another colour) before its stage; no service worker or stale cache was involved, the gateway already sends `index.html` as `no-store`, hashed `_next/static/` files as immutable and the rest as `no-cache`. Now nothing of either view is drawn until the settings say which one runs: a boot splash in the first screen's page colour (`apps/patient-web/src/booth/Boot.tsx`) is the exported page itself, its style is inlined in the document head (hash-allowed on the pod, nonce in server mode) and also keeps the body in that colour while the document is still arriving, the stage's chunks load on it, and a session under way loads its state beside the settings and never reads them again. Tests: `tests/e2e/bootFlash.spec.ts` and `tests/static/bootFlash.spec.ts` record every painted frame of a reload at 768×1024 and 1280×800 and fail on any frame that is neither the splash nor the first screen (and on the chat frame or a loading card ever being mounted); `tests/unit/bootGate.test.tsx`; the gateway test `test_a_new_release_is_seen_at_once_and_nothing_of_the_old_one_is_kept`.
- On-prem fixes 5 (site retest on g20c2b547b6): the ranker stays off on the pod by design (its 0.8 s deadline is shorter than the pod model's answers; `ONVIZIT_RANKER_ENABLED`), and the api now reads the speech service's lane list (`GET /internal/models`, once a minute) and calls neither the ranker nor its plan while it is off; a `lane_disabled` answer is the outcome `disabled` (INFO), never http_5xx or `lane_failed`. The note and story guards: the identifier check ignores tokens that are the note's own reporting words or a cited label's words ("Hasta …" for a made-up "Ornek Hasta", "ateşi" for a surname Ateş; the model never sees a name), and the term and qualifier checks read the vowel-dropped forms of karın, omuz, göğüs, boyun, ağız, alın, oğul ("karnım" grounds "karın"). Signed guards otherwise unchanged. `evals/datasets/grounding_drafts.yaml`: 23 drafts in the pod model's style; keep rate 6/15 before, 15/15 after, all 8 planted drafts still dropped. The acceptance patient's default name is "Deneme Kabuloğlu" (not "Test Hasta"). A pre-visit note or story cut by `ONVIZIT_PREVISIT_TEXT_DEADLINE_S` now has its `inference_call … detail=previsit_deadline` line in api.log.
- On-prem fixes 4 (site report on gd5fc929e94): the speech service is given the release's `ONVIZIT_PACKS_DIR` and `ONVIZIT_LEXICON_DIR` like the api (it had none, and extraction answered 500 when the body-site lexicon was looked for relative to its working directory), and `default_lexicon_dir()` finds `<release>/knowledge/content/lexicon` from the installed code or the interpreter, never from the working directory. Each service loads its lexicons at start and logs `content_unreadable` (file, error class); `onvizitctl health` runs each content-loading process's self-check (`python -m onvizit_protocols.content_check`) with that process's environment from `/` and fails with `content_unreadable` (service, file). Any unhandled error in the speech service is one ERROR line (`unhandled_exception`: path, error class, file:line:function) with the frames-only traceback; a lane's 5xx is `lane_failed` (lane, status, closed code); a call refused before reaching the model (`model_call_refused`: open breaker, full queue) and a breaker that opens (`model_breaker_opened`) are logged. Installer test: the self-check from another working directory, with and without the folder variables. The speech service's application log handler writes to stderr as it is at each line (a stream kept from an earlier start made logging print its own error report, with the message of the exception being handled), redacts a copy of each record and drops an unwritable line with a fixed notice; its lines carry error classes and file:line:function only.
- On-prem fixes 3 (site retest): extraction is no longer cut at 7 s on the pod (the fan-out deadline `ONVIZIT_EXTRACT_FANOUT_DEADLINE_MS` defaults to 0, so each chunk has `model.timeout_ms.extraction`, and a lane's own key wins over a shorter `model.timeout_ms.interactive`), and a `partial` extraction is a MEDLOG response. A note or story the guards replaced entirely is the outcome `rejected` with `schema_valid` true (it fitted its schema), a sentence that is only too long no longer counts towards the 30 % share that voids the others, a wrapped closed choice gets at least 32 output tokens, and the guards' codes are logged (`text_sentences_rejected`, `extraction_chunks_late`). The api logs each lane call (`inference_call`: lane, path, deadline_ms, outcome, latency, degraded) and each note and story text (`model_text`: outcome, mode, JSON pointer and check, guard codes) in `var/log/api.log`, never text. An end-to-end test runs the api's client against the speech service and a vLLM-style server (two answers at a time, 4 s extraction, 6 s note and story).
- On-prem fixes 2 (site report on the adapters kit): endpoint addresses (`*.url`) may be host names that resolve to loopback, RFC 1918 or ULA addresses only, checked when set and on every connection (resolved, every address checked, connected to a checked address with SNI, the `Host` header and certificate verification on the name; `onvizit_obs.onnet`), with an optional `[network] allowed_hosts` list of exact names in the bootstrap file. The `chat_completions` lanes send OpenAI fields only: structured output as `response_format` `json_schema` (strict; a closed choice as `{"answer": ...}`) instead of the vLLM-only `structured_outputs`, a schema without keywords guided decoding refuses (`uniqueItems`, the planner's, gave a 400 in ~0.1 s), a step down to `json_object` or the schema in the prompt after a 400 (`model.json_mode`), fenced and `<think>` answers unwrapped before validation, and the note and story keep an answer whose one over-long sentence the guards drop. Per-lane model timeouts `model.timeout_ms.planner` (20000), `.extraction` (25000) and `.summary` (45000), sized for a ~6 s model; the api waits for each lane its timeout plus 3 s instead of a fixed 8 s (extraction timed out at the api first), and a caller's own short deadline (the ranker's) no longer counts against the endpoint's breaker. Each model call is one log line in `var/log/inference.log` (`model_call`: lane, JSON mode, HTTP status, error class, latency, attempts; `model_schema_invalid`: JSON pointer and keyword; never text). `onvizitctl health` checks `endpoint.model/stt/tts/appointments` as the live settings table has them (`source=settings`). `secrets set` / `settings set --from-file` is opened by the machine's `onvizitctl` as the invoking user (root's 0600 file works) and handed over as `--from-file -`. `auth clock-offset --from-ntp|--from-browser` takes `--yes`, and the prompt reads `y` or `yes`, typed or piped. `docs/ops/install.md`: what each lane sends, host names, the new keys.
- On-prem adapters: the appointment service is bridged by settings when its shape differs from the canonical one (contract section 5.1, "Services of another shape"; *Ayarlar → Randevu servisi*): `appointments.auth_header` and `appointments.auth_prefix` (the key stays the write-only `appointments.api_key`), `appointments.request_template` (a JSON body with `{tc}`, `{date}`, `{date_fmt:<strftime>}`), `appointments.method` (`POST`/`GET`, the number never in the address), `appointments.patient_scope` (patient fields inside each appointment, the root as fallback), `appointments.date_formats`, `appointments.doctor_optional` and `appointments.synthesize_id` (a stable `OV1-` SHA-256 id of number, day, time and department, no number in clear, so one row per appointment holds). Every default is the canonical shape; a panel change of one key keeps the start values of the others. A 400/405/415/422 answer is the new outcome `request_rejected`, and `/healthz/profile` names the configuration fault (`appointments_fault`: `auth`, `request`, `response`); the connection test sends the configured method, header and body without a number. The panel takes nested JSON for an object setting with no value limit. `onvizitctl settings get|set <key> [value|--from-file]` sets runtime settings from the shell with the panel's checks and audit row (realm `local-cli`), and `onvizitctl secrets set <name>` writes the panel's secret store for a dotted name. `onvizitctl auth clock-offset --from-ntp [HOST]` measures the offset from a time server (SNTP, UDP 123, standard library) and applies it after a typed `yes`; with `[auth] ntp_host` the API measures it at start and hourly, takes it when it differs by more than 5 s (bounded ±3600, logged, audited as `auth.clock_offset`), keeps the last value when the server fails, and `/admin/v1/auth/info` and `onvizitctl health` show the source (`none`, `bootstrap`, `ntp`). `docs/ops/install.md`: the appointment service by settings, settings from the shell, the offset from the time server.
- Admin panel global search (owner request 13, migration `0031_admin_search`): a top-bar search (`/`, Ctrl/Cmd+K) over pages and safe actions, settings (key, Turkish/English name and help; opens the row marked), questions, department forms (service name, `medicalServiceId`, pack code), ICD codes, prompts, accounts, media jobs, line reports, the audit log, and traces and pre-visit rows by id, appointment id, day, department, red/not red and completion (never by T.C. number or name; such a search is audited). Grouped results with counts, keyboard navigation, type/department/date filters and links that survive a reload; role-aware; on the pod's PostgreSQL with Turkish folding (`onvizit_fold`, full-text and `pg_trgm` indexes, pure-SQL fallback without the extension); 50 000 rows answer in under 100 ms.
- Read-only SQL explorer in the admin panel ("SQL gezgini", `/veritabani/`, `/admin/v1/sql`, migration `0030_sql_explorer`), for `platform_operator` and `auditor` only: a tree of the masked views, a CodeMirror 6 editor (PostgreSQL highlighting, autocomplete of keywords, views and columns, Ctrl+Enter runs; bundled, MIT, nothing fetched), a result grid (sort, resize, keyboard cell navigation, copy) with CSV and JSON export made in the browser, saved queries per account and the account's query history, light and dark. Three layers: a gate (one SELECT/WITH/VALUES/TABLE statement, no writing or locking word, a closed list of pure built-in functions, so `pg_sleep`, `set_config`, file, lock and sequence functions are refused), the explorer's own login `onvizit_explorer_login` on its own pool (NOINHERIT, a member of the NOLOGIN role `onvizit_readonly` only, read-only by default, so `SET ROLE`, `set_config('role', …)`, `RESET ROLE` and `SET SESSION AUTHORIZATION` never reach the main login), each query in a READ ONLY transaction as `onvizit_readonly` (SELECT on the `explorer` views only) with `statement_timeout` (`ONVIZIT_SQL_EXPLORER_TIMEOUT_S`, 10 s) and a row limit (`ONVIZIT_SQL_EXPLORER_ROW_LIMIT`, 1000), and the views themselves (`onvizit_api/sql_explorer_views.py`: every column of every table classified; TC number and appointment id as a keyed pseudonym, names as initials, patient text, JSON documents and files as lengths, secrets and token hashes left out; rebuilt after every migration run). Every query, run or refused, is a `data_access.v1` audit row (account, roles, SQL text, outcome, rows, duration) written before any row leaves the api. The installer makes the login and its random password (secrets file, `ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD`) on the bundled database (`onvizitctl db init-local`, `onvizitctl db explorer-login` on upgrades) and on a database it creates; `scripts/sql/explorer_role.sql` stays as the manual fallback for a database set up by hand. The explorer never unmasks: the records viewer keeps the identity reveal of the Kayıtlar page.
- Admin panel monitoring without a monitoring server (migration `0027_monitoring`): the api writes per-minute rollups (`metric_rollup`, counts and durations only, kept `ONVIZIT_METRICS_RETENTION_DAYS`, default 90) from its own counters, both services' outbound calls, the model pool's usage rows and the media queue, read back by `GET /admin/v1/metrics/series?metric=…&from=…&to=…&step=…` (and `/admin/v1/metrics/catalog`). New page İzleme › Gösterge paneli (`/izleme/`, the panel's landing page): visits per hour/day, completion vs drop-off, per-lane model latency p50/p95 (extraction, planner, judge, story, note), answer → next question p50/p95 (new histogram `onvizit_api_answer_next_question_seconds`), error rates per lane/endpoint/route, the red count (no yellow or green anywhere), endpoint health (model, STT, TTS, appointments) and the media render queue; time range 1 h / 24 h / 7 d / 30 d / custom, auto-refresh off / 30 s / 1 min / 5 min (paused after 5 minutes without input so an unattended panel still signs out); the bundled SVG charts with one validated palette, a legend, tooltips and a table view. Endpoint drill-down: `endpoint_call` keeps 7 days (at most `ONVIZIT_ENDPOINT_CALLS_MAX_ROWS`) of every call of both services and of the api's own routes (method, route label, parameter names, status, length, size, retry, the lane or step that called, error code, request and error body shapes, never a value), read by `GET /admin/v1/endpoints/calls?endpoint=…&status=…&route=…&from=…&to=…` with a timeline; Bağlantılar shows it in a tab with filters and a per-endpoint timeline chart. Navigation in five collapsible groups (İzleme, Klinik içerik, Kayıtlar, Test ve kabul (badged, with a test band on its pages), Sistem), the open groups remembered; new pages Hizmet hedefleri, Bölüm eşlemesi, Değerlendirme çalıştırmaları and Anahtarlar split out of Bağlantılar, Bölüm formları and Ayarlar; every warning (plain HTTP, clock skew, missing media, question alerts) in one notifications list behind a bell instead of stacked banners; a responsive shell (sidebar ≥ 1280 px, rail of icons 768–1279 px, drawer below, checked 360–2560 px) with its breakpoints in `apps/ops-web/src/layout/breakpoints.ts`. The pod's pre-visit that reached its end now counts as completed in `onvizit_sessions_completed_total` (it has no signature).
- Admin panel global search (owner request 13, migration `0031_admin_search`): a top-bar search (`/`, Ctrl/Cmd+K) over pages and safe actions, settings (key, Turkish/English name and help; opens the row marked), questions, department forms (service name, `medicalServiceId`, pack code), ICD codes, prompts, accounts, media jobs, line reports, the audit log, and traces and pre-visit rows by id, appointment id, day, department, red/not red and completion (never by T.C. number or name; such a search is audited). Grouped results with counts, keyboard navigation, type/department/date filters and links that survive a reload; role-aware; on the pod's PostgreSQL with Turkish folding (`onvizit_fold`, full-text and `pg_trgm` indexes, pure-SQL fallback without the extension); 50 000 rows answer in under 100 ms.
- `move-kit.sh --no-media`: a kit with no media pack, for a hotfix that pins the pack the server already has (nothing downloaded, packed or copied; the kit's `install.sh` only runs `--upgrade`, without `--media`, and the installer says the installed pack is kept, or warns when it does not fit). Media parts are resumed and retried with growing waits (`curl -C - --retry 5 --retry-all-errors`), each checked against `.parts` before the join, and taken from the git blob API when the raw file host keeps failing (`docs/ops/install.md`, `scripts/tests/test_move_kit.py`). `--media ID` keeps working the same way (that pack, from the tip of `media/pack` or the newest commit that holds it), now downloaded the same way, and is refused together with `--no-media`.
- move-kit takes the media pack named after the install file's clip manifest (`BUNDLE.json` in the `.run`). Branch `media/pack` keeps the current pack and the one before, plus deltas, so the first file by name is no longer the right one. A kit with no matching pack is not made.
- Clips for the signed "siz" wording (decision 125): new Viva clips for the 15 changed localisation lines and the 3 changed opening prompts, with 15 new lip-sync videos; the clips and videos of the replaced texts are retired from the clip manifest and the video index, so no old wording can play.
- Viva voices the signed localisation lines and the N12 read-back (decisions 103, 120, 123): the place question, its help line and the RB-60 questions carry `speaker`/`clip_url`/`clip_sha256` (and `help_*`) from the clip manifest, so the booth plays her clip with its lip-sync video (76 line videos now), else her note pose; the told-place check and any line without a rendered clip stay Vela's, live.
- RB-58 pain localisation (signed by the clinical owner, decision 123; on): when a pain or complaint that needs a place is told, in any department (head, face, eye, ear, neck, chest, upper and lower back, flank, abdomen, groin, each limb and joint by side, skin), the booth asks where it is after the red flags and before the department's other questions; a place the story told is checked, not asked again; the answer fills the pack's location items where the form has a field and is written in Öykü and Yakınma ("sağ şakakta, tek taraflı"). Owner decision 122: one anatomical region model (the nine abdominal regions, the head's regions), anatomical Turkish terms in the record ("sağ temporal bölge, tek taraflı"), plain words for the patient. Signed overlay `content/overlays/localisation_tr.yaml`, hash-gated (a changed word switches it off); runtime setting `localisation.enabled` (on). `POST /sessions/{id}/localise`, `state.localise`.
- RB-59 body map (signed, decision 123; on): line art on an accurate open-source outline (react-body-map 1.1.0, MIT, vendored with its licence in `apps/patient-web/src/stage/vendor/`, nothing fetched at run time): dashed region boundaries inside the outline, a solid accent fill for the chosen ones, a segmented Ön | Arka pill; a camera that zooms from the tapped point into the head, abdomen (nine regions), an arm, a leg, the hand or the foot and back out, and turns front ↔ back (transform and opacity only, none under reduced motion); front and back; head and face, abdomen, arm, leg, hand and foot views, large keyboard-accessible regions, several at once, a gentle pulse and the region's name read back, never over the characters and never mirrored in Arabic; setting `localisation.body_map` (on). The spoken or typed answer still works.
- RB-59b body-map modes (signed, decision 124; on: `content/overlays/body_map_modes_tr.yaml`, setting `localisation.modes`): a baby's jaundice in a children's department recorded as a Kramer zone with its approximate bilirubin range, and a burn recorded as % of the body surface (Lund–Browder by age band, the rule of nines from 18); record only, no triage rule reads them; text and region codes only (works with the text-only on-prem model). The signed list: `docs/review/signoff-r26b-kramer-burns.md`.
- RB-60 next questions from the place (signed, decision 123; on): `content/overlays/localisation_ddx_tr.yaml` orders the signed discriminators and up to four new questions per path (one-sided headache: migraine vs cluster; both sides; a temple pain over 50; each abdominal region; the flank; the chest), red flags always first, the differential never shown or stored; setting `localisation.ddx` (on); persona evals per path (`evals/localisation`). The signed list: `docs/review/signoff-r26-localisation.md`.
- Formal "siz" in the place questions and three opening prompts (owner decision 125; waiting for its signature: the three overlays carry `approved_sha256: PENDING` and stay off until signed): "Ağrı karnınızın neresinde?", "şikâyetinizin", "Ağrılarınızın"; a parent in a children's department is asked about "çocuğunuzun" body and a relative who types for an adult about "yakınınızın" body (`question_child`, `question_relative`, spoken live, no clip). The list to sign: `docs/review/signoff-r27-siz.md`.
- Offline move kit (RB-56): `scripts/ops/move-kit.sh` downloads the install file (newest main build or a release) and the media pack (branch `media/pack`), checks both and copies them to the server with scp; the server needs no GitHub access. `--bundle` packs everything into one file, `onvizit-kit-<version>.tar`, whose `install.sh` checks every file and installs offline with the bundled PostgreSQL and the media pack (`--upgrade` for later kits); proved by installing it in a network namespace with no outside network.
- Department routes from the appointment service's department list: `onvizitctl department-route import FILE [--dry-run] [--columns code=SERVISKODU,id=ID,name=SERVISADI,active=AKTIF] [--pack-column P]` reads the list (CSV; comma, semicolon or tab; UTF-8 or Windows-1254) and gives each department in use a route to its question pack (the pack column, else its name: exact, an alias or a part of a pack name, or the form import's default), its numeric id and its imported examination form (same service code, else the form's medical service id, else the same folded name); an alias of each name; inactive rows skipped. The dry run prints the table and changes nothing; the real run is one `forms.service_import` audit row and one `department_service_imports` row (migration `0026_department_services`, which also adds `department_form_routes.service_id` and `form_code`). The panel's *Bölüm formları* page shows the last import: departments with a form, without a form and without a pack, and the forms no department names. The appointment's numeric department id has a field of its own, `appointments[].department.id` (ids and service codes overlap), matched before the code; the route that matched selects the form, so a department linked to a form under another code is written with it. The import's automatic pack counts a pack name in parts ("İç Hastalıkları" is "Dahiliye (İç Hastalıkları)"). With department discovery (#284): an imported route wins over an automatic alias, the import replaces automatic aliases of its names with its own and marks those discovered departments routed, and discovery (which now sees the department id too) never adds an alias for a department a route already matches. Contract sections 5 and 10.5.
- Admin question management ("Soru yönetimi", `/soru-yonetimi/`, migration `0025_question_admin`): every department's questions as a tree (sections, modules and the follow-up rules that open them, red flags, RED/YELLOW rules and RED scripts read-only, signed status and hashes, clip status per line), search and filters (`GET /admin/v1/catalogue/departments/{d}/tree`). Structure revisions (`onvizit_protocols.revision`): switching a question or follow-up off and changing a follow-up's condition is a draft per department that reaches a patient only once a clinical approver signs the exact change set (`approved_sha256` = `revision_sha256`), after the protocol checks pass (red flags, RED-rule inputs, core questions and follow-ups that open red flags are locked; P10: every red flag stays reachable; the department must compile). Rollback to the previous signed revision is one action; sign-offs are write-once and every step is audited. Wording drafts now pass the signed-template checks (`onvizit_protocols.wording_check`: "siz" in every patient line, "sen" only for the child who answers, no diagnosis language), a red-flag question's wording is signed only with its warning acknowledged, and a wording rollback goes back to the previous signed wording. Clips for changed wording on a pod without internet: the line is spoken live at once and marked "Klip güncel değil"; "Klip talebi dışa aktar" writes a request (line ids, text, voice and lip-sync settings, no patient data) that `scripts/media/render-clip-requests.py` renders on a connected machine (dry run and quote first, no spend without `--confirm`) into a media delta, which the panel imports with every hash checked (`/internal/media/import` on the speech service). Alerts: a tracking card, a reminder on every page and the "Uyarılar" view (drafts awaiting sign-off, signed changes since the last kit, outdated clips, switched-off questions, protocol-check failures, departments without routes).
- Admin panel design pass (`apps/ops-web`): design tokens in one place (`src/app/tokens.css`: neutral scale, the patient screen's brand blue, success/warning/danger, one radius scale, 4 px spacing, type scale, elevation, one 2 px focus ring) and one component set in `src/components/ui` (`Button` with primary / secondary / tertiary / danger and sm / md / lg, loading and icon; `Field` and `Input`; `Card`; `CodeInput`), used on every page in place of the ink pill buttons, the underlined link-buttons and page-local field styles; notices, refusals and confirmations share one inline message shape with an icon by tone. Sign-in: one full-width primary action per step, a step indicator and a back button, the first-time path a quiet secondary "İlk kez mi giriyorsunuz? Tek kullanımlık şifrenizle başlayın" (admin UI wording, unsigned), the one-time code as six boxes over one input (paste of "123 456" or "123-456" lands whole, autofill kept), inline polite errors that mark the field (`aria-invalid`, described by the message), and the first sign-in in two columns (the authenticator and key on the left, the new password and code on the right). Test patients get a proper two-column form; row deletes and the account close confirmation are the danger style; per-setting Kaydet / Varsayılana dön are small. Behaviour, CSRF and the API calls are unchanged; covered by the unit tests, the on-prem e2e with axe (a new keyboard-only sign-in with a pasted code) and the console e2e.
- No-IT on-prem paths (the hospital IT does nothing for us). Kiosk access: kiosks reach the pod by IP and port; the installer's own CA (`etc/tls/ca.crt`, made once) issues the server certificate for every address the panels are reached on (interfaces, `--bind`, `--public-booth-url`/`--public-admin-url`, `localhost`) and issues it again with the same CA when an address is added, so a kiosk trusts the CA once (`onvizitctl access ca` prints it with its fingerprint); `install.sh --bind ADDRESS` (default every interface); `docs/handoff/kiosk-access.md` (trusting the CA on Windows, macOS, ChromeOS and Linux, Chrome kiosk flags and the microphone policy) with the SSH tunnel fallback `scripts/kiosk/kiosk-tunnel.sh` / `.ps1` (local forward of the booth only, reconnect with backoff, restricted per-device key, launchd and Task Scheduler autostart). Department discovery (migration `0024_department_discovery`): each lookup that returns appointments records the departments named (code and name only, day granularity), a name equal to a pack's name or part of it, or a known other name, is routed by an automatic alias (`source=auto`, audited, *Geri al* on *Bölüm formları*), the rest are listed as *Yeni görülen bölümler* with the suggested pack one click away and by `onvizitctl department-route discovered`. Certificate expiry of the hospital's https endpoints: `onvizitctl health` and *Bağlantılar* warn 21/7/1 days ahead; an expired certificate fails closed unless an admin pinned its key (`<endpoint>.tls_pin_sha256`, SPKI SHA-256; the chain and name still verified; `onvizit_obs.tlspin`), and a failing speech service leaves the booth to typing.
- Release verification matrix (`docs/handoff/release-verification.md`): every issue, RB item, phase step and owner decision 1–132 mapped to where it lives (main, an open PR or nowhere), the CI test that proves it, the live evidence (sim round, cloud pod, on-site report) and a status, with the gaps to close before v1.0.0 ranked by risk. Docs only.
- RB-62 round 5 fixes: the journey capsule gives way in a full top row (its section name ends in an ellipsis) so the round controls and the report control never run under the logo on the portrait kiosk; the notepad's clock takes her clip's time when it is first seen late in the lift (on a busy screen the page stood at the start for good); where the notepad's scroll comes to rest no line is left cut at the top (it measured in whole layout pixels and left a sliver under the edge; its listeners are now attached once, not on every render of the stage); the scene e2e records every phase as it is set instead of polling for phases shorter than its poll gaps.
- RB-62 round 5, her notepad: the page is written in the earlier summary sheet's design (owner: "similar to the one available before"): the title, the time left and the close button, then the journey, a line per section with the station's own mark (the Önvizit tick, a blue ring with a dot for the section asked now, an amber ring for one passed over with something missing, an empty grey ring for what is to come), and under each section reached the notes she took, the label small and the patient's own words large, with what is asked now, skipped or still to check in the signed status words and "Sırada: …" for what comes next (also under the first section to come). A tap on a section's name folds its notes; what does not fit scrolls with a round "Devam" arrow under it. The round-3 bar, index, missing box and answers button are gone, and with them three unsigned words (`docs/review/rb62-strings.md`). On a screen 900 px wide or more the notepad is about half the screen wide (round 4), readable at arm's length on the kiosk. RB-61: Viva walks to the printer and watches it print in her own clips (`walk-to-printer.mp4`, `at-printer.mp4`, 720 px on white like the idle loop; `docs/review/media-quote-rb61-62.md`), in place of the drawn sway and walk; the second plays to its end so she faces the patient when the idle loop takes over.
- RB-62 round 3, her notepad: her face stays in the picture while she holds it up (her eyes over the notepad on every screen, her whole head on the portrait kiosk), and her clip is never shown past 1.35 times its own resolution, so her scarf and fingers are as sharp as the type over them (the page is about 220 px wide on a phone and 310 to 320 px on a tablet or portrait kiosk, 13 to 19 px type, the rest scrolls). The page is written only while her notepad clip is the picture on screen and once the notepad is square to it (no summary over her writing pose: the floating card of the round-2 words frames); a clip that has not painted after 3 s gives her still. The camera eases in over the whole lift. The reading speed and "Yoruldum, burada bitirelim" stand under the notepad on the stage, solid. How far the visit is stays pinned at the top with a chip that goes to what is missing; each section row has its chips on a second line and counts the rows told and still to check as answered ("Ağrınız 2/3", "Kontrol edilecek (2)", "Atlandı (1)"); the box of what is still missing shows in every mode under the rows (signed words: "Atlandı · Kontrol edilecek (3)"); the way on has a row of its own ("Yanıtlarınız ↓"); each section's name stays pinned over its answers and a scroll that comes to rest never leaves an answer without its question; one chip colour and one glyph size per state. The journey capsule names the section asked now, as the notepad does (`currentSectionIndex`). The e2e fixture serves the Arabic patient's words in Arabic and, for a child, the signed paediatric ear module in place of the adult "Ağrınız" section. The unsigned `open` word is dropped and `answers` ("Verdiğiniz yanıtlar") added in `docs/review/rb62-strings.md`, still behind `notepad.new_words` (off).
- RB-62 round 2, her notepad: only the section of the question on screen is "Şimdi soruluyor" (a skip that moves the visit on leaves the earlier section with its gaps, marked "Kontrol edilecek" or "Atlandı", never asked now), and the bar marks it in blue; what the patient told in the story shows with his words as "Kontrol edilecek", never under "Sırada"; one compact row per section so every section is seen at once, each section's part below, a "more below" cue, the reading speed and "Yoruldum, burada bitirelim" pinned under what scrolls, the close button whole. The camera moves in with the lift itself and out over the way down; on a phone the page is three quarters of the width so her hands and smile stay in view, on the portrait kiosk four fifths with 28px labels and 34px answers, centred; while she holds it a sharper picture of the held pose (`/stage/viva-notepad-hold.jpg`, twice the clip's resolution around the page) lies over her figure. Arabic lists use the Arabic comma. The e2e fixture now serves the panel as the api does: labels and titles in the session language, told facts as `to_check`. Six new words (what follows a skip, the told rows' note, a section passed over, who answers for a child) wait unsigned in `docs/review/rb62-strings.md` behind `notepad.new_words` (off).
- The booth's last scenes (RB-61, RB-62; `apps/patient-web/src/stage/scene.ts`, `useScene.ts`, `ScenePieces.tsx`, `src/app/scene.css`). The story read-back opens with Viva gathering her notes and walking to a drawn clay printer, the stage camera following her (the printer and the room slide in), and the printer printing the patient's story onto a sheet in the booth's outline (it waits, warming, until the story is ready). Approved without research, the sheet folds into a paper plane and flies off under the signed line "Anlattıklarınız doktorunuza iletildi.", then the finish as before. Approved with research (on in the panel and the line ticked), the sheet drifts down onto a table and the camera zooms in; the story's research read-aloud (RB-37, takes held until the research answer, unchanged) now happens there, after the approval, the research screen waiting until the patient taps Devam or Atla; while a sentence is read, word timings from an RB-64 source (`{word_index, start_ms, end_ms}`, `WordTimingSource`) light the words read so far, and without one the sentence stays whole. During the visit Viva shows her notepad (RB-62): her own clip (`/stage/clips/notepad-show.mp4`, magi_2 generation 01dbbaef, 15 credits, background whitened, the lift played backwards at the end of the file for the way down) plays in her figure, the summary is written onto the page as it turns to the screen (multiplied into the page, so her fingers and the paper's shading stay, nothing written where her fingers hold it), and the stage camera moves in until the page fills the reading area, all driven by the clip's own clock; closing, the camera moves out and she lowers it. The page shows, as the earlier panel did, how far the visit is (a bar with a segment per section and "6/12 tamamlandı"), every section with its state (Tamamlandı, Şimdi soruluyor, Sırada) and count, what the patient told in their own words, what is asked now, what was skipped (Atlandı) or is to check, what is no longer needed, and what is still to come ("Sırada: …", "+N daha"); signed words only. Two new headings (the missing rows gathered at the top, the sections still to come) wait unsigned in `docs/review/rb62-strings.md` behind the new presentation setting `notepad.new_words`, off. A tap skips the lift, a tap beside the page or Escape closes it; reduced motion, a weak device, clips off or the clip broken show the same close-up on her still (`/stage/viva-notepad.jpg`) with a short fade; without her on the stage the plain sheet. Covered by `tests/e2e/notepad.spec.ts`, `tests/unit/notepad.test.ts` and the RB-49 check of the summary. Every scene is skipped by a tap (or Escape, Space, Enter), ends in the same layout as without it, stays within about 6 s (printing 3.25 s, plane 1.7 s, drift 2.4 s), moves only transforms and opacity, is a plain fade under reduced motion or on a weak device, is mirrored in Arabic and needs nothing from the network. No new patient-facing words; endpoints unchanged. The story's two-key tray is now one primary key with the way out under it, and "Yeniden dinle" sits on the sheet. Optional `scenes` clips in the clip manifest (`walk_to_printer`, `printer`) replace the drawn motion once rendered: quote in `docs/review/media-quote-rb61-62.md` (2 magi_2 clips, about 30 credits, not spent; `notepad_show` is rendered and wired). Covered by `tests/e2e/scene.spec.ts` and the RB-49 no-overlap check of the printed story and the table at every kiosk size, left to right and right to left.
- On-prem fixes 1 (the hospital server's first bring-up, #271): a server clock minutes behind no longer blocks the admin sign-in. Root sets a bounded offset for one-time codes only (`onvizitctl auth clock-offset <s>`, ±3600 s, `[auth] totp_clock_offset_s`, the API restarts with it; the window stays one step), or measures it from a browser (`--from-browser`: a one-time link to the sign-in page, applied only after a typed `yes`); health warns while it is set and every sign-in audit row carries `offset_s`. The API logs why a sign-in step failed, never the code (`totp_rejected reason=no_match nearest_drift_steps=-21`, `password_rejected`, `otp_expired`, `enrol_pending`), and the admin panel shows a quiet note on the sign-in page and in the panel when the server's clock and the browser's differ by more than 60 s (`GET /admin/v1/auth/info` now gives `server_time`). `onvizitctl admin reset --username` is documented as the way to restart an enrolment. The move kit packs on macOS without AppleDouble files or extended attributes, with owner and group 0 (bsdtar or GNU tar), uses `shasum -a 256` where `sha256sum` is missing, and its `install.sh` skips `._*` files. The installer takes `--public-booth-url` / `--public-admin-url` (kept in the bootstrap file, shown by `onvizitctl access links` and the summary beside the inner addresses) for a container whose platform maps the panel ports elsewhere; installs no dead `@reboot` line where no cron daemon runs and says so; offers `--boot-hook profile` (the `/etc/profile.d/onvizit-boot.sh` login hook for the prefix in use); and prints its commands without `sudo` when run as root. Sign-in on the server: the built-in supervisor now builds a process's environment again at every start, so `auth clock-offset` followed by the API restart really reaches the API (it kept the environment read when it started, so the offset never applied); `onvizitctl health` fails with `offset_not_applied` when the running API (`/auth/info` `totp_clock_offset_s`) and the bootstrap file differ. The pending authenticator secret is reused on every first-login begin (a reload or second tab no longer invalidates the scanned QR code; *Yeni kare kod oluştur* asks for a new one). `onvizitctl admin enrol` finishes an enrolment at the terminal and `admin disable` closes an account. The API's application loggers write at INFO to `var/log/api.log` (`[logging] levels`, `onvizitctl log-level`). From the shell too: `onvizitctl acceptance-patient add|list|remove` (owner decision 99; the T.C. from a file or standard input, checksum enforced) and `onvizitctl department-route set|list|remove`. Department routing from the appointment service is Turkish-aware ("KARDİYOLOJİ" = "kardiyoloji"), leaves out "Polikliniği"/"Kliniği"/"Bölümü" and numeric codes' leading zeros, tries the name when the code is unknown, takes admin aliases (a code or a name → a pack, migration `0023_department_aliases`, on the panel's *Bölüm formları* page, now in the pod's panel menu), and counts what still reaches the general pack: health and the panel list the last 7 days' unmapped codes with counts. The installer tests no longer kill other processes of a reused uid (the CI Postgres service died with the bundled-database test's teardown). `docs/ops/install.md`: run as root, `tar --no-same-owner -xf`, the port mappings a container needs (SSH tunnel for testing), `--prefix /data/onvizit`, the no-cron case and "Clock behind and no NTP yet".
- RB-67 endpoints and settings in the admin panel: speech to text takes `stt.model`, `stt.language` and `stt.response_format`, text to speech `tts.model`, `tts.speed` and `tts.language` (OpenAI-style `/v1/audio/transcriptions` and `/v1/audio/speech`), the model endpoint `model.auth_header`; each is sent only when set, so every default is blank and an endpoint set up before is unchanged. `model.timeout_ms.interactive` / `.background` were in the panel but not applied; they now are. Keys stay write-only in the secret store and "Bağlantıyı dene" tests each endpoint with one short call (latency, ok or the error code). The booth's patient idle time, its warning and the done screen's countdown (`booth.*`), the read-back's fewer taps on the pod (`readback.lean_confirm`) and the answer tiles' icons (`options.icons`) are live settings with tr/en admin texts. "What we heard" (`voice.confirm_heard`, on at install; its words signed, owner decision 127, `docs/review/rb67-strings.md`): the stage view puts a spoken reply in the answer field under "Söylediklerinizi böyle anladık. Doğruysa gönderin, değilse düzeltin." for the patient to correct or send ("Böyle gönderin", "Yeniden söyleyin"), and exactly that text goes to the model; en/ar/ru are drafts pending native review.
- RB-63 partial saves (migration `0022_partial_saves`): every pre-visit write sets `previsit_record.completion` (`complete` / `incomplete`, also on the revision) and, for a stopped one, `stopped_at` (reason `finish_early` / `abandoned` / `timeout`, last screen and question, minute, questions put and answered). With the new setting `previsit.save_incomplete` (on at install, owner decision 126: the card's new doctor-facing mark "Tamamlanmadı" is signed) a session that is left or goes quiet past the idle window writes what was gathered (template texts, no model call, no ICD), `_onvizit.completion` is in the JSON and the hover card shows the mark; a patient's own finish-early is `incomplete` either way. A research read-aloud stopped mid-way keeps its takes with `research_reading.completion` and `stopped_at_word`; a withdrawal still deletes everything (decision 96). Contract sections 1, 3.1, 3.2, 4.3, 8, 10.4, 10.6.
- RB-64 word timings for the research read-aloud: each kept take stores per-word `{word_index, start_ms, end_ms}` in `research_word_timing` (research id only), from the STT relay's word times the booth sends with the take (`stt_words`), else a proportional alignment; `GET /story` lists each sentence's `words`; `POST /sessions/{id}/research/story-align` answers the same shape for the booth's live highlight and stores nothing. The admin research record shows each take's timing. Contract section 4.3.
- RB-65 participation and drop-off: admin page "Katılım ve bırakma" (`/katilim/`, `platform_operator`) and `GET /admin/v1/telemetry/previsit` / `/research` (date and department filters): pre-visit completed / left / timed out / in progress, churn rate, the question and minute where patients stop with questions put and answered until then, completion time distribution; research participants, takes, minutes, words read, words per minute, churn rate and the story word at drop-off. Counted from the anonymised traces and readings; no new telemetry table. Contract section 16.2.
- RB-66 session lock: after each patient the booth always ends on the T.C. entry, and no earlier page or patient data can be reached again. Every end (done, idle, "not me", staff reset, RED acknowledged, a render error) goes through `resetBooth`; while the booth runs Back, Forward, a swipe or `history.go` stay on the current screen (a sentinel history entry), and a page restored from the back/forward cache is reset at once. HTML is `Cache-Control: no-store` in the standalone build and from the on-prem gateway. The new `POST /api/v1/booth/reset` ends the session of the booth cookie sent, so a replayed cookie or session id gets 401; the BFF calls it on `/bff/reset` and after a RED acknowledgement, and the pod (no BFF) calls it directly. Closes #261.

- Conversation traces (RB-50): the admin page "Görüşme izleri" (`platform_operator` only) shows each booth session as an anonymised trace: screens, each question (wording id, speaker), the patient's reply de-identified before it is stored and how it was read (unread, re-ask, premise denial, needs a check), what was recorded, red, and every model call (lane, latency, validator verdict, answer shape; no text, no model name). Random trace id with no link to the visit (the session link is cleared when the session ends, at the latest after 24 h; a consent withdrawal deletes the trace); filters, a summary of the most unread / re-asked questions, a JSONL export (audited). Migration `0020_conversation_traces`; settings `traces.enabled` (on) and `traces.retention_days` (90). Docs: contract section 16.
- Line latency and line reports (RB-57): the booth measures each line's time to first audio (pre-made clip or live Vela speech) and each speech-to-text turn, kept as ids and milliseconds in the anonymised trace; the "Görüşme izleri" page shows p50 / p95 per day and route (model lanes too) and the slowest lines. A small "report a problem" control in the stage's top band (48 px, never over a character, right to left in Arabic) sends the line's ids, the trace id and an optional de-identified note, with a quiet thank-you; its tr/en/ar/ru texts are signed (owner decision 121) and `reports.enabled` is on by default. New admin page "Satır bildirimleri" (filters, a link to the line in the question catalogue, an audited handled mark). Migration `0021_line_reports`. Docs: contract section 16.1.
- The patient's questions in Turkish on the pre-visit record (owner decision 118): in a session not in Turkish each `_onvizit.patient_questions` entry gets a machine translation for the doctor (`text_tr`, `machine_translated: true`) beside the patient's own words (`text`), from the on-prem model through the new translation lane (`POST /internal/translate`, prompt `translate.v1`, job `translate`), a translation only, checked in the lane and again in the API (`onvizit_protocols.translation`: not empty, at most 200 characters or twice the question's length, no markup or address, no added sentences, no identifier). Asked once per question and kept for the session; no AI consent, the lane off, down, refused or later than 2.5 s: `machine_translated: false` and the original alone, the write never fails or waits longer. The hover card shows the Turkish first, the patient's words small and muted below it and "makine çevirisi", or the patient's words and "Türkçe çevirisi yok". A translation without its mark is refused at the write (`bad_patient_questions`). Turkish sessions are unchanged.
- RB-52 Arabic font: Arabic text in the booth uses IBM Plex Sans Arabic (a typeface drawn for Arabic interfaces; 400–700, self-hosted under `/stage/fonts` with its SIL OFL licence, Arabic block only via `unicode-range`, nothing fetched at runtime), added to the stacks only where the language is Arabic, with no tracking and taller lines for the large captions; Latin and Cyrillic are unchanged.
- RB-51 claymorphic answer options: the one- and many-choice tiles (allergies and the rest) and the quiet "none / I do not know" capsules are soft clay in CSS only (light from the top start corner, highlight rim, inner shade, layered drop shadows, a lifted icon); pressing pushes the clay in, a chosen tile is raised accent clay with the Önvizit check (a drawn check on the capsules). A tile with no icon of its own shows a small soft accent bead instead of the fallback solid black disc. Sizes, grid and places are unchanged (≥ 48 px targets); focus ring, AA contrast, right-to-left light, reduced motion, more-contrast and forced-colours fallbacks.
- RB-53 note notch: the card that flew from the answer to her notepad and the journey on every answer is replaced by a compact Dynamic-Island-like notch at the top centre that opens to the item's short label with a check, holds and settles back (it never crosses the page); the answer that completes a section gets the fuller form: the same notch turns from "noted" into the section's line with the green disc and one ring, and is the only confirmation on screen (the separate section line under the journey is gone; a brief acknowledgement such as "Teşekkürler." stays as a caption, for patients who cannot hear it). Reduced motion and after a red flag: shown in place by a fade, in ink; a non-answer keeps the quiet dash form.
- RB-54 Vida's tablet: while the patient answers Vida's question there is no paper and pencil sound; a sparse, soft tablet tap (synthesised with Web Audio, quieter than the pen, following the pen-sound setting) instead. Viva, and Vela's questions that Viva notes, keep the notepad sound.
- RB-55 who is speaking: when Vida or Vela speaks, a speaker card above the caption shows the name and a live voice meter driven by the playing audio (its analysed level; a generic wave where it cannot be analysed); Vida in teal with her tablet (a slate with note lines and a stylus), Vela in violet as an off-screen voice (a source and sound arcs), each on a small clay disc, no face, no picture. Viva, who is seen, has no card. The card follows who is really heard: Vida only through one of her own cached clips; her line without one is Vela's (owner decision 103), on the card, in the history and for the figures.
- Hardening drills for the on-prem pod (issue 15), each with a recorded run in `docs/runbooks/`: `scripts/ops/load_test.py` (N virtual kiosks of synthetic visits, p50/p95/p99 and errors per route, refused unless the pod is commissioning), `scripts/ops/chaos_drill.py` (model lane and speech-to-text set unreachable through the admin settings: the booth must go on and the telemetry show the outage; settings restored), `onvizitctl db drill --yes` (canary rows, backup, restore, checks) and `onvizitctl slo` with the admin panel's "Hizmet hedefleri" card: the lanes' error and latency burn over 1 h and 6 h from MEDLOG, paging at 14.4 / 6 like the cloud rules, without Prometheus.
- Cloud lip-sync settings (owner decision 112): the Higgsfield model path, its two input names (`video_url` / `audio_url` by default; `sync_so` uses `input_video` / `input_audio`) and `sync_mode` (bounce, loop, cut_off, silence, remap; bounce by default) are live settings of the admin panel; "Bağlantıyı dene" checks the key with a status read, spends nothing and says `model_unknown` until the path is set. `onvizitctl` now gives the speech service the booth's line-video folder, so a regenerated voice marks its old video stale.
- Media quality (owner decision 110): every generated voice clip and video keeps its master (voice: the best ElevenLabs output the account allows for `media.voice.quality` standard/high/studio, stepping down when refused; video: the provider's download, a 1080 px copy or the 720 px copy, `media.video.quality`) next to the booth's unchanged playback copy. Manifest entries, video index entries and catalogue assets carry `master: {object_key, sha256, format, …}` (`null` for earlier clips; `verify_manifest` checks it); migration 0018. "Daha yüksek kalitede yeniden üret" for a line, a department, every department or from the banner, quoted and confirmed first, same text and speaker, old copies kept until the new ones verify. A video made from a since-regenerated voice is "Video yeniden gerekli" and the booth shows the listening pose for that line.
- RB-22 follow prompts and RB-40 eval thresholds: up to two signed follow prompts per department after the opening one, each only while the story leaves its `covers` untold, never a red flag or RED input (shipped off, `content/overlays/open_prompts_follow_tr.yaml` awaits sign-off); `onvizitctl eval --lane <lane>` (and `acceptance --evals`) runs a lane's eval set against the configured model and `evals/thresholds.yaml`, exits non-zero on fail, and the admin panel's "Bağlantılar" page shows the last run per lane ("Model değerlendirmesi").
- RB-22 (owner decision 99): a signed opening prompt for each adult department (`content/overlays/open_prompts_tr.yaml`, clinician sign-off) and an ask-direct list (pregnancy, allergies, blood thinner) that is asked at once even when told. `ONVIZIT_OPEN_PROMPTS` (on by default) switches it off.
- Acceptance test patients (owner decision 99): the "Test hastaları" admin page (`platform_operator`, audited, T.C. checksum, masked). The booth lookup answers them without the appointment service. Their rows are `is_test` (migration 0017) and are kept out of the records list, its counts and research. `onvizitctl acceptance` reads them from the database.
- Pod research (owner decisions 55 and 96): the original voice is stored (the pitch-shift transform is removed), the intake speech is in the research record again in the booth's format, and "Araştırma" downloads ticked records or a date range as one audited zip with a manifest.
- Bundled PostgreSQL 16 for a server without one (owner decision 100): `build_bundle.sh --with-postgres` (default) compiles a relocatable build for glibc 2.28+ from the pinned source; `install.sh --local-db` (prompt choice 3) creates it under `var/pgdata` as the service account (SCRAM, 127.0.0.1 only, generated passwords in `etc/`), runs it as the supervised `postgres` process before the API, and keeps it across upgrade, rollback and uninstall (`--purge-data` deletes it); `onvizitctl db backup|restore`; `onvizitctl boot` for containers without systemd, with an idempotent `@reboot` crontab line (`--boot-hook cron`, the default there).
- Pod speech adapters for the hospital's own services (decisions 101-102): speech to text in form, raw or contract shape (file field, extra fields, audio format converted with ffmpeg, key header, transcript path found among the common keys or set as a dotted path); text to speech with a JSON body template and answers as audio, base64, a same-host URL or a file under an allowed folder, normalised to MP3/WAV, with a second endpoint as fallback. Every part is a live admin-panel setting.
- Admin "Bağlantıyı dene" for speech shows the request and answer shape it found, latency, the text or the audio's format and length, and "Bunu kullan" saves it; speech calls are recorded per endpoint (`stt`, `tts`, `tts_secondary`) even on one loopback host.
- Optional de-identification service for research texts (`research.deid_mode`, `research.deid_url`; off by default, a failure keeps no text) with its own probe. Docs: contract sections 7.4 and 7.5, install guide "Connecting the hospital's local services".
- Voice identity (owner decisions 103, 104): every clip records its `speaker` (viva, vida, vela) and `provider`; `verify_manifest` refuses a cloud character with an on-prem clip and the reverse; each session pins its characters' voices; a line with no clip of Viva's own cloud voice (or a model-phrased line) is said by Vela, a third, off-screen character in the on-prem voice, with Viva listening and a "Vela soruyor" caption, never lip-synced.
- Admin panel banner "Ses/video eksik: N satır — kredi olduğunda tamamlayın" (owner decision 106): counts lines without Viva's cloud clip (questions and the booth's signed lines) or lip-sync video, quotes characters and credits, shows the ElevenLabs balance and greys out "Kalanları tamamla" when it is short.
- Admin panel: `vela.name` setting; the question catalogue shows each wording's speaker and provider, and every quote lists the lines that stay Vela's while the cloud voice is off.
- Clinical sign-off revision 23 (owner decisions 84–86): sisters and brothers, for adults whether there are children, how many by sex and a child's ongoing health problem, the family history asked (with high blood pressure, stroke, cancer and a detail), the family block last and outside the question budget with a bridge line; the paediatric siblings, past and family history; the pregnancy question for women 18 to 60; the abdominal gynaecology module and the ectopic weight to 60. Record items only, no rule reads them; 1,418 new spoken characters await clips. Merged the round-24 reader fixes (S1, S2, S5, S8, R1, not-measured fever).
- Booth dialogue (owner decisions 98, 99): side questions ("bu ciddi mi?", "ilacımı içebilir miyim?", "doktor ne zaman bakacak?") get a line that guides to the doctor (never an answer, never a "yes"), then the same question; off-topic remarks a gentle redirect; restated complaints an acknowledgement; "why are you asking?" a reason for every item (its own or its section's); "karnım ağrımıyor ki" passes the item over. Side lines are said by Vela, the off-screen voice (never Vida, decisions 103, 104); on the pod the model may vary them, guarded (`dialogue.side_reply.*`), recorded in `_onvizit.side_replies`. The lines are signed (clinician role, owner decision 105); a denial against the patient's own earlier yes gets one check by Vela ("Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?"), whose "Evet" is an audited correction.
- Pod (owner decision 106): the closing question before the story read-back ("Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım."); its answers and the side questions open the pre-visit JSON (`_onvizit.patient_questions`) and HTML as "Hastanın doktora soruları".
- Pod research read-aloud (RB-37): with research on, the patient may read their story aloud sentence by sentence (16 kHz mono); takes are sent only after the research consent, the voice is transformed on the pod, kept in dated folders with no link to the visit, deleted after `research.retention_days`, and listed and played in the admin panel's "Araştırma" page.
- Admin panel: write-only keys for every service, a live "test connection" probe per endpoint, and the "Bağlantılar" telemetry page for 14 endpoints.
- Admin panel: "Erişim adresleri" (links per address plus the Chrome kiosk line) and "İstemler" (versioned prompts with rollback).
- Higgsfield lip-sync adapter (off until a model path is set), the missing-video banner, and per-department "Kalanları tamamla" with a credit quote.
- Department examination forms: admin import with versions, activate/roll back, service-to-pack routing; rows written as each department's form takes them.
- ICD tables accept the hospital's ICD-10 JSON export and the forms file's ICD catalogue.
- Pod booth: T.C. entry starts the session; story read-back with correction and approval; lip-synced line videos play with the voice.
- Model-phrased follow-up questions on the pod (guarded, within budget, spoken by the colleague, recorded for the doctor).
- `onvizitctl acceptance` go-live table; README guide for moving to the pod; bundle `--videos`.
- Pre-visit story field (9900_TC): each fact is filed under the sub-heading of its own topic (an unknown allergy under Alerjiler, age and sex with the complaint, only declared height and weight under Beyan edilen ölçümler); one line per heading, so a line break in a reply cannot forge a heading.
- Form builder: multi-choice values in the form's option order; notes filed under their fixed heading as a sentence and only when the story does not already state the fact (no duplicated height/weight, onset or pain-quality lines); the patient's own words for 'Diğer' reach 4231_LM_D; a 'don't know' is no longer reported as unmapped; the unit field names the unit item as its source; new source status `template`.
- Form maps: one map per department. A department file extends the general map or is a whole map; FormMapRegistry selects by department code with the general map as fallback; new field rules text, flags and date; the map says when a visit is obstetric.
- Pre-visit content: the _onvizit block is now built (red from the signed RED rules only with the answers that fired them, pack, session language, unanswered questions, told-but-unconfirmed facts) and checked before a write (contract keys, red agreeing with the column, no identity-number shape in a text, story field shape).
- Pre-visit page: a self-contained HTML page rendered from the content, its field map and the row's identity columns, red first, carrying the hash of its content; structure fixed in the contract (section 10.4).
- JSON Schema per form map (form_schema.content_schema); the contract schema's _onvizit block gains language, unanswered, pack.requested and the template source status, and requires pack and language.
- Note and story texts: a staff-only fact in the note no longer makes both texts fall back to templates; texts are stored without identity, phone or long numbers and on one line per sentence; the template complaint keeps capitalised words and dates.
- previsit_output: one checked path from confirmed answers to the row (build, write_output); a page that was not rendered from its content, an unchecked content and a content that hides a latched red are refused. Not yet called at session finish.
- scripts/form_to_field_map.py: converts a handed-over department form (kept outside the repository) into a draft neutral department extension, every field fill: never. scripts/form_map_report.py: which map each department uses, which items reach a field or only the text, and the schema of a department's rows.
- Field-map guard: department files are checked together with the map they extend; only .yaml maps and a README may be under content/forms.
- PackRegistry.resolve finds a pack by its code or Turkish name in another spelling before falling back to the general pack.
- Docs: onprem-v1.md sections 3.1, 3.5 and 10 (10.4 the page, 10.5 department forms); new docs/ops/department-form-maps.md.
- Pre-visit record: the patient's own words for an "other" answer and a reply a department form places as free text are now scrubbed (identity number, phone, e-mail, protocol number, other long number) before they fill a form field; an identity number in such a reply no longer makes the whole output refused.
- Pre-visit form: a field that takes the patient's words for an "other" answer holds at most 200 characters where the form map gives it no length; the builder cuts to it, the last check refuses a longer value and the content schema states it.
- Pre-visit record: a dose is never masked. A long number followed by a unit is kept in every text, and medicine and allergy facts are no longer subject to the long-number rule, so the doctor's note, the page and the patient story state a confirmed medicine or allergy exactly as confirmed.
- Pre-visit record: an identity number said in groups or digit by digit ("100 000 001 46", "1 0 0 …") is masked in every stored text and refused by the last check before a write; one detector serves both.
- Contract section 10 updated: which paths are scrubbed, how a spoken identity number is recognised, that doses are kept, and the 200-character bound.
- ICD tables can be imported, replaced, activated, rolled back and deleted from the admin panel (page "ICD tabloları"): ICD-10 list, ICD-11 list and the ICD-10 to ICD-11 map, each with a recorded source statement; the WHO map can be fetched with its pinned sha256. Migration `0012_icd_tables`.
- A fresh install runs the ICD lane on the built-in WHO ICD-11 list (release 2026-01, Turkish titles, 18,375 stem codes; licence copy and notice alongside) with ICD-11-only suggestions; ICD-10 is absent until imported. `icd.enabled` stays off by default and can be switched on only with the active tables loaded and their self-check passed.
- The inference service picks up the active ICD table version with no restart and applies the `icd.*` settings from the panel. Every ICD-11 suggestion carries code, title and WHO URI.
- One ICD importer for panel and command line (`onvizit_protocols.icd_import`, `scripts/fetch_icd_sources.py`), with size, row and zip guards and no macros or formula evaluation.
- Side list for diagnoses (right / left / both): 318 ICD-10 categories derived, seven wrongly marked ones removed from tier A; owner approval of the ICD prompts, scope rule, test-set codes, editions and side list recorded by role in `docs/review/icd-signoff-2026-12-19.md`.
- Research recordings are kept for 10 years on the pod: `research.retention_days` defaults to 3650 (editable in the admin panel); the cloud profile is unchanged and research capture stays off by default.
- New `onvizitctl preflight`: detects the pod's C library (glibc or musl and its version) and refuses, with a clear message, a machine older than the installed wheels need; the health report carries it as `libc`.
- `onvizitctl migrate` and the health check `database.owner` verify that the pod's login owns the pre-visit tables, which the erase command needs; a from-scratch install by a non-superuser login is covered by a test.
- Recorded by role (clinician and pharmacist, 2026-12-19): the examination-form map is marked signed, and the grounding check's closed word lists are approved and pinned by digest (`docs/review/onprem-signoff-2026-12-19.md`).
- Admin panel (on-prem): sign-in with password and one-time code (authenticator app, QR enrolment at first sign-in) against local accounts; sign-out; return to the open page after a session ends; Turkish and English.
- Admin panel (on-prem): Accounts page (add, reset, close and reopen, roles, end sessions, optional two-person approval), My account page, and a Settings page generated from the runtime settings registry with Turkish/English names, help and plain-language bounds for every setting.
- Admin panel (on-prem): read-only "Kayıtlar" page to check the pre-visit rows written to the database (form JSON, stored page in a locked frame, patient story, ICD block, revisions); TC masked in the list, full identity on request for one row, limited and audited; new role `records_viewer`; no export.
- API (on-prem): `/admin/v1/accounts*`, `/admin/v1/auth/password`, `/admin/v1/auth/totp/*`, `GET /admin/v1/previsit`, `GET /admin/v1/previsit/{id}`, `POST /admin/v1/previsit/{id}/reveal`; every change and view audited with ids only.
- Admin panel (on-prem), records page: one implementation of the read-only pre-visit check. An opened row also carries `checks` (the write path's history, form JSON, page hash, red, story approval and ICD checks run again on what is stored), the list takes a `day` filter, `GET /admin/v1/previsit/{id}/revisions/{n}` returns one stored revision whole, and the `auditor` role reads too; every call audited, no export (contract section 12).
- Admin panel (on-prem): question catalogue page "Sorular" (RB-45, owner decision 72). Every department's questions with their wording, voice clip, video and follow-ups; a changed wording is a draft until a `clinical_approver` approves it (write-once sign-off, rollback to the signed text); voice and video regeneration after a quote, through the cloud providers when their keys are connected in the panel, otherwise the on-prem endpoints, with daily caps; a per-question switch for model follow-ups. New settings `media.voice.provider`, `media.video.provider`, `media.daily_cap.*`, `followup.blocked_items`; new role `clinical_approver`; migration `0014_question_catalogue`; contract section 14.
- On-prem booth (flow 2, owner decisions 1 and 76): an interview starts from an appointment lookup ticket; a signed RED rule only latches the `red` column and the interview goes on; at the end of the questions the pre-visit row is written (form JSON, page, patient story) with the ICD-10/ICD-11 suggestions as a later revision; the patient hears the story and approves it or not (`GET /api/v1/sessions/{id}/story`, `POST .../story/decision`); a failed write is retried in the background. The general form map is signed (`content/forms/muayene.yaml`, `muayene-1`). Contract sections 10.4 and 10.6.
- Paediatric visits (RB-47, owner decision 75): who answers is chosen at the start (parent or child); signed parent and child wordings (overlay, hash-gated), child mode with age bands, playful decorations, a star path and the child cheer clip, a parent check of the child's red-flag, medicine and allergy answers, and child-reported facts marked for the doctor. Rules, red flags and question order are answerer-blind (property P16). Settings `child.*`, off by default.
- Booth stage view (owner decisions 71, 77-80): a call with Viva (`ui.mode: stage`, the chat view stays), the colleague's voice-only hand-over, no overlaps (she peeks over what covers her), and a motivation layer with one celebration gate (`celebrations.level`; nothing celebrates after a red-flag fact).
- On-prem installer (RB-13, RB-42): one self-extracting bundle and one command; preflight before any change, the release's Python environment built offline, database login and tables, keys, free ports chosen and the two access links printed (`onvizitctl ports assign`, `onvizitctl access links`); re-run, upgrade and rollback. It uses `onvizitctl preflight` and the health check's table-ownership check.
- Round-24 flow: the told-medicine check is confirmed by "evet" with the told medicine's name; the RED-core words reach the staff lines (cloud flow).
- ops-web: one typed `/admin/v1` client and a page registry for further on-prem panel pages; the cloud console is unchanged.
- Removed dead code across the repo (no behaviour change): unused helpers, constants and superseded ops queries in the API; unread fields, an unused method and a duplicate probe script in inference; unused helpers, constants and root re-exports in the protocols and observability packages.
- Metrics service: removed four unused catalogue queries (catalogue version 4), their metric declarations, fixtures and test doubles, an unused upstream method, the unused `python -m onvizit_metrics` start module and an ignore file Docker never read.
- `metrics_catalog.yaml`: removed 19 entries that no service emits and nothing queries (117 to 98 metrics).
- UI package: removed unused animation helper objects, the `tokens` aggregate, unused CSS and type-size variables, the unused `@fontsource/manrope` dev dependency and the accent of the removed clinician app.
- Booth app: removed unused component props, exports, type aliases, i18n keys (all four languages) and CSS for elements no longer rendered. Ops console: removed two unused imports, a type and a CSS rule.
- Infra and CI: removed configuration keys nothing reads (`SESSION_COOKIE_NAME` for patient-web, `PUBLIC_ORIGIN_PATIENT`, `PUBLIC_ORIGIN_OPS`, `AUTH_HOST`), two duplicate CI test steps and the unlocked `uv sync` fallback; the sync is now always `--locked`.
- Removed 27 lint suppressions for rules that are not enabled, keeping their explanations as plain comments.
- Docs: repository tables now list the packages that exist (gateway, ctl, devtools, knowledge, config, tests/sim) and no longer the removed clinician app and proposals folder; ADR 0001 marked superseded in part; the rebuild plan's status and contract path corrected; dead links in the DDx design record fixed; `packages/protocols/HISTORY.md` removed.
- Removed the first baseline eval records of 2026-12-10 (unreferenced; they carried a model identifier and an endpoint host name).
- On-prem: runtime settings registry and store (RB-11). Every changeable value is one typed key with bounds, default, admin page and the process that applies it; changes are versioned, audited and kept in a write-once history (migration `0011_runtime_settings`). New routes: `GET /admin/v1/settings`, `PUT /admin/v1/settings/{key}`, `GET /api/v1/booth/presentation`, `GET /internal/settings`. The inference service pulls the settings every 15 s and applies model pool and speech changes with no restart.
- On-prem: host and colleague settings from the owner decisions of 2026-12-19: intro lines, colleague name and mode (`video` / `voice_only` / `off`, default `voice_only`), hand-over and return lines, mascot clips switch, pen sound switch and volume (low by default). (RB-11)
- `onvizitctl` (new package `packages/ctl`): renders `etc/onvizit.toml` and the owner-only secrets file to each process's environment, supervises the API, the inference service and the two gateways without Docker or systemd (restart with backoff, signals passed on, rotated logs, core dumps off), and writes systemd units where the operator has them. (RB-12)
- `onvizitctl health` (JSON report; stand-in endpoints warn in the commissioning phase and fail in production) and `onvizitctl verify` (knowledge directory, clip coverage and prompt index against `KNOWLEDGE.json`); also `keys init|check|export`, `secrets set`, `migrate`, `admin`, `device` and `selfcheck`. Full bootstrap example in `config/onvizit.example.toml`. (RB-12)
- On-prem: pre-visit store (`previsit_store`). Before an interview it answers whether a row already exists for that person and day, one entry per appointment; a session is bound to exactly one row and every write checks that binding on the row and in the session's chained start event, so two appointments of one day cannot mix. Every write adds a full revision (initial, part, restart) with the date and time of writing; red only goes up; the previous-visit context is read, never written. Not used by today's flow. (RB-18)
- On-prem: `onvizit-admin previsit verify | erase | retention`. Erasure of one person is an operator procedure (TC read from standard input) that blanks the row and its revisions, deletes lookup tickets and linked research files, and leaves an audit row; retention (`ONVIZIT_PREVISIT_RETENTION_DAYS`) is unset by default, so rows are kept. The daily audit checkpoint covers pre-visit revisions once one exists. See `docs/contracts/previsit-sql.md`. (RB-18)
- On-prem booth: TC-only appointment lookup (`POST /api/v1/booth/lookup`) returning all of the day's appointments for the verification screen, with a 10-minute lookup ticket, per-kiosk and global rate limits, one audit row per lookup and a "this is not me" reject route (RB-19).
- Appointment service adapter with a field map setting (`appointments.*`, `lookup.*`); runs against the stand-in server until the real service is handed over, and `/healthz/profile` shows the adapter and its last outcome (RB-19).
- Inference lanes (RB-23): extraction fan-out over catalogue chunks (off in the cloud profile, 60 items in the on-prem profile), red-check and context-flag lanes, and a model-gateway guard that removes TC numbers from every lane's payload.
- PII scrub: a TC number is removed when read out in groups, digit by digit, as digit words or a mix, including next to commas, slashes and line breaks; decimals and ratios such as 38,5 and 140/90 are kept. (RB-23)
- RB-27: a model may word the doctor note and the patient story, but every sentence is checked against the confirmed facts (numbers, clinical words, polarity including the privative suffix, qualifiers of a fact's label, forbidden wording, identifiers); a failed sentence is replaced by its signed template sentence, and the whole text is the template text when the model is down.
- RB-27: negatives, "don't know" answers, red-flag items, RED-rule inputs, medicines, allergies, pregnancy, family history and values with numbers are never model-worded (safety property N3).
- RB-28: offline ICD-10 / ICD-11 code tables with a hash-checked manifest (`onvizit_protocols.icd_tables`, `scripts/build_icd_tables.py`, a synthetic fixture in `knowledge/codes`) and the ICD suggestion council in the inference service (`POST /internal/icd`): parallel seats through the model pool, table check, fixed scope (symptom codes plus conditions the patient stated), quorum, one verify call per kept code, parallel ICD-10 and ICD-11 items marked as suggestions. Off by default; never suggests from the synthetic tables unless a development setting allows it.
- RB-28: `GET /internal/icd/status` and `POST /internal/icd/self-check` report whether `icd.enabled` may be switched on (licensed tables present and a passed self-check); new metric `onvizit_inference_icd_codes_total{stage}`; eval set `evals/datasets/icd_tr.yaml` (every stored code is in the tables).
- Research panel (ops "Araştırma"): batch download. The admin role selects records or a date range and gets one ZIP archive with the voice-converted clips, the anonymised transcript chunks (JSON and text) and a manifest (research ids, dates, durations, sizes, SHA-256; no name, identity number or session). Same access rule as a single read; one `research.batch_downloaded` audit entry per download lists what was included; streamed on every storage backend, including the on-prem sealed folder. (RB-43)
- New setting `ONVIZIT_RESEARCH_BATCH_MAX_RECORDS` (default 200): a larger selection is refused with a message that states the limit; an empty selection or empty date range is refused with its own message. (RB-43)
- CI gates for the on-prem rebuild (RB-06): a PHI canary job (a planted TC-shaped number, name and phrase may appear only in the columns the contract names), a raw-form guard, the safety-property index check, and Semgrep PHI rules; `make gates`, `make guards` and `make phi-canary` run them locally.
- The web server's own log lines no longer print the text of an unhandled error in the api, metrics and inference services (the inference service uses a small filter of its own); the access log is off in every launch command.
- On-prem gateway (RB-09): new `services/gateway`, one Python process per panel (patient booth, admin panel) that serves the static export, sets the security headers and the hash-based CSP, hands `/api/v1/**` or `/admin/v1/**` to the API on loopback unchanged, and relays the speech WebSocket. No Docker, no Node; logs carry method, status and time only.
- Gateway access by address and port: HTTPS with a hospital-supplied certificate or one generated once on the pod and reused, or plain HTTP with the kiosk browser flag printed at start; optional address list per panel; a taken port or an unusable setting stops start-up with one clear line.
- On-prem: local admin accounts and sessions inside the API (password plus one-time code, throttle and lock, CSRF and Origin checks, `__Host-` cookie over HTTPS and a standing warning over plain HTTP), first part of migration 0009, and the `onvizit-admin` command for the installer's first admin (one-time password, changed at first login). The cloud profile is unchanged. (RB-10)
- On-prem: optional booth device tokens (`booth_require_device_token`, off by default); two-person approval is a setting that is off by default on the pod. (RB-10)
- Model pool (on-prem): priority classes with reserved interactive slots, live-resizable parallel limit (1..256), bounded queue waits, a circuit breaker with half-open trial, per-call usage rows and /internal/models/live; a waiter that gives up in the same step as a release no longer costs a slot (RB-15).
- On-prem speech: STT and TTS now sit behind adapters with closed error codes and a conformance suite (`http`, in-process `fake`, and today's cloud provider as the unchanged default). The STT relay listens without a talk button in front of a request/response endpoint: it commits on a pause and sends one final per utterance, with partials when the endpoint streams its answer.
- Live speech for lines with no pre-rendered clip (model-phrased follow-ups, the patient story): written out with the no-numeral rule, synthesised within a deadline, held in memory for that visit only, cancellable for barge-in, removed when the visit closes. Speaking rate is never sent to synthesis. See `docs/speech-adapters.md`.
- On-prem: migration 0008 adds the pre-visit table `previsit_record` (one row per TC and appointment, plain readable columns for direct SQL, red latched by a trigger, never cleaned automatically), the append-only `previsit_revision` history and the short-lived `lookup_ticket` with its sweep function. Additive: no existing table changes.
- On-prem: optional `scripts/sql/previsit_roles.sql` creates a read-only role and a previous-visit-context writer role for the owner's service (skips with a clear message when the database user may not create roles); `onvizit_api.tc` validates the TC number's form and check digits before any query.
- RB-26: neutral field map of the examination form, a CI guard against the raw form extract, and a pure form JSON builder and validator (never-fill fields, fall risk positive only, diagnosis rows always empty, onset date arithmetic).
- RB-26: answers that have no form option are appended to the story as their own line and are skipped only when that exact line is already there; a start date without a count is refused unless it is the visit date itself (the "today" answer).
- Simulator in the repo (RB-39): `tests/sim` with `simctl` (run, serve, agent, replay, report; scripted, agent and pod modes; `--parallel`), a booth driver that starts from TC entry against the appointment stand-in, 14 synthetic personas, nine automatic log checks and a fixture booth API for the flow-2 endpoints that are not merged yet.
- Review panel and findings ledger (RB-39): reviewer briefs for the medical officer, UX tester and ML reviewer, one findings schema, a report template, `docs/review/findings/` with a generated `LEDGER.md`, and `scripts/ci/check_findings.py`, which refuses to close a finding that does not name a regression test in the repository. First round report: `docs/review/sim-review-f2-r1-2026-12-19.md`. New CI job `simulator` (tests and ledger on every change, scripted round nightly).

- **On-prem rebuild plan (RB-01).** `docs/roadmap/onprem-rebuild.md` (goals, the owner decisions of 2026-12-19 with
  the risk of each, pod architecture, milestones, the issue list after the decisions, test-first strategy, agent
  team, simulator loop), `docs/roadmap/team-charter.md` (roles, who reviews what, how disagreements end) and
  `docs/contracts/safety-properties-v2-draft.md` (P1–P15 as holds / changes / retired, new properties N1–N11).
  `docs/GOALS.md`, `docs/DEFINITION_OF_DONE.md` and `docs/ROADMAP.md` point to the plan and mark what it
  supersedes; `docs/contracts/safety-properties.md` is unchanged apart from a pointer. Documents only: no code,
  content pack or test behaviour changes. Checked by `scripts/tests/test_rebuild_docs.py`.
- **Clip store preserved for the on-prem move (RB-03).** `scripts/bundle/collect_clips.py` (standard library
  only, no network, read-only on the source store) checks every entry of `content/clips/manifest.json` against a
  clip folder by size and `audio_sha256`, writes a `sha256sum`-compatible hash index, and moves the store as
  plain folders: `export` writes `clips/<sha>.mp3` (+ voice fingerprint sidecars), the manifest and
  `SHA256SUMS`; `import` checks that folder and rebuilds the filesystem clip store layout. Only manifest clips
  are copied, so on-demand session clips never leave the store; a missing or changed clip exits non-zero and
  nothing is written. Steps in `docs/RUNBOOK-onprem.md`.
- **Developer tools for the on-prem rebuild (RB-05):** new workspace package `tools/devtools`
  (`onvizit-devtools`, test code only, never in the pod bundle; service source may not import it). Loopback
  stand-in servers for the Responses-style model endpoint, STT, TTS and the appointment lookup, each with
  selectable behaviours (slow, error, malformed, over ceiling and per-server extras), added latency and an
  in-flight counter with a ceiling (default 256); they bind to loopback only, mark every answer with
  `x-onvizit-stub` and write nothing to output. A seeded generator of synthetic identities (TC numbers made at
  run time with valid check digits, role-word names only; a person's age always agrees with the birth date
  on the reference day). One contract kit per adapter (model, STT, TTS,
  appointment lookup) that runs against the stand-in or, by environment variable, a real endpoint, and fails
  on an empty adapter. Start from a pytest fixture (`onvizit_devtools.fixtures`) or
  `python -m onvizit_devtools serve <kind>`. CI runs the package in the python matrix (coverage gate 85 %).
- **On-prem runtime profile for the api (RB-07)** (`ONVIZIT_DEPLOYMENT=cloud|onprem`, default `cloud`; the
  cloud profile is unchanged). `onprem` runs `services/api` with PostgreSQL only: no Keycloak admin API, no
  OpenBao, no object store, no outbound call. Keys come from key files through the existing local key
  provider (`ONVIZIT_LOCAL_KEK_FILE`, `ONVIZIT_LOCAL_SIGNING_KEY_FILE`; outside test/dev each must be a regular
  file owned by the service user with mode 0400 or 0600, and keys in the environment are refused). Recordings
  and research files are a plain folder of sealed files (`EncryptedFilesystemStorage`: per-object envelope
  encryption with the object key bound in, owner-only files, write-then-rename; a changed or moved file fails
  with `storage_integrity`). All settings can come from one file named by `ONVIZIT_CONFIG_FILE` (TOML with
  `[deployment]`, `[database]`, `[keys]`, `[storage]`, `[api]`, or `ONVIZIT_*=value` lines); the environment
  wins over it, `postgresql://` connection strings are accepted and `ONVIZIT_DATABASE_PASSWORD` fills in a
  password the string does not carry. `GET /healthz/profile` reports the profile, the key source, the storage
  kind and whether the storage folder sits on a dm-crypt/LUKS volume. Settings validation errors no longer
  print the values they saw. A database password with characters that are escaped in a connection string
  (`@ # / : %`, a space) works for the migrations as it does for the app. Example and notes: `infra/onprem/`.
- **Model client seam and Responses-style adapter (RB-14)** (`services/inference/src/onvizit_inference/model/`).
  Every model call of every lane now goes through one `ModelGateway` (`complete(lane, ModelRequest) ->
  ModelResult`). Provider `openai_compatible` is the existing chat client, unchanged (same request, same
  answer, same error codes). New provider `openai_responses` posts `{model, instructions, input}` to
  `.../responses` and reads either the flat `output_text` or the nested `output[].content[].text` answer;
  reasoning items and `<think>` blocks are dropped; token counts are read when reported, never estimated.
  Per-call timeout; bounded retries (connection error, 429, 502, 503; never a timeout) with jittered
  exponential backoff and `Retry-After` up to 2 s; a limit on calls in flight (1 to 256, changeable while
  running); structured output checked on our side (first JSON object, JSON Schema or a fixed choice list) with
  one repair call that names a reject code only. Settings: `ONVIZIT_LLM_PROVIDER`, `ONVIZIT_LLM_MAX_PARALLEL`,
  `ONVIZIT_LLM_RETRIES`, `ONVIZIT_LLM_BACKOFF_MS`, `ONVIZIT_LLM_REPAIR`, next to the existing base URL, model
  and timeout. The retry count and backoff apply to `openai_responses` (lane calls included,
  unless a lane sets its own count: the ranker lanes never retry); `openai_compatible` lanes keep their one
  fixed retry. Probe: `onvizit-model-probe --endpoint http://127.0.0.1:8790/v1/responses --model <name>`
  (also `services/inference/scripts/probe_endpoint.py` and `POST /internal/probe/{lane}`) sends a fixed
  content-free canary and prints reachability, latency and which optional request fields the endpoint takes.
  Telemetry: `onvizit_inference_model_{requests_total,latency_seconds,tokens_total,in_flight,retries_total,
  repairs_total}` with lane and code labels only, no prompt or response text.
- **Static export of both frontends (RB-08):** `scripts/bundle/build_static.sh` builds `apps/patient-web` and
  `apps/ops-web` as plain files (`ONVIZIT_STATIC_EXPORT=1`, output in `out/`) that need no Node runtime; the
  server build stays the default and is unchanged. The static build leaves out every route handler, `proxy.ts`
  and `instrumentation.ts`; the console's session check and login reason move to the browser
  (`GET /bff/session`, to be answered by the gateway). Each app reads `/runtime-config.json`
  (`api_base`, `api_port`; same origin by default) before its first API call, so one build runs behind any
  address and port. `scripts/bundle/csp_hashes.py` writes `csp.json` for a hash-only Content-Security-Policy.
  CI: `scripts/ci/no_new_route_handlers.sh`, export checks (no absolute host, no server route) and a browser
  run of the exported files with zero CSP violations. Contract: `docs/static-export.md`.
- **Speaking rate (RB-31).** The booth's voice (stored clips, synthesised speech, the summary read aloud) plays
  at 1.2x by default. A "Konuşma hızı" control in the composer's helpers ("Daha yavaş" / "Daha hızlı", five
  stops from 0.8x to 1.6x, the pace shown as a word) changes what is playing at once, without a restart and
  with the pitch kept; the pick lasts for this patient's session (sessionStorage, cleared by the booth reset).
  The first "say it again" or "I did not understand" slows the voice one stop, once, and never after the
  patient picked a speed. Clips are not rendered again (`content/clips` is unchanged).
- **Mascot pipeline, code only, no generation and no spend (RB-34).** Closed animation states (`idle`,
  `speaking`, `listening_notes`, `look_up`, `checking_notes`), behaviour per line type, the barge-in contract
  and the fallback ladder for a line with no cached video (`video` → `pose_audio` → `pose_text`) in
  `onvizit_protocols.mascot_states`; rule-based `expression_for()` (`neutral`, `warm`, `concerned`,
  `encouraging`, `celebrating`; careful rules first, no pack text is ever celebrating, a red session never
  celebrates) in `onvizit_protocols.expression`. In `onvizit_inference.mascot`: video cache key (text hash,
  language, voice fingerprint, rate, state, expression, character revision), file layout, the generated index
  `assets/mascot/video_manifest.json` with overlay lookup and a check against files and the signed clip
  manifest, the `MascotVideoGenerator` adapter with a dry-run implementation, and QC. `python -m
  onvizit_inference.mascotbuild --dry-run` prints count, seconds and estimated credits and spends nothing; any
  other run needs `--yes`, a `--max-credits` ceiling and the approval record in `assets/mascot/approval.json`
  matching the base frame at `ONVIZIT_MASCOT_BASE_FRAME` (the image is not in the repository). A rehearsal
  with the dry-run generator needs a scratch `--index` and never lowers a later estimate: its clips count as
  present only for another rehearsal. Described in `docs/mascot/PIPELINE.md`.
- **GlitchTip provisioned on every deploy** (`infra/aws/glitchtip-provision.sh`, `infra/glitchtip/provision.py`,
  called from `pod-userdata.sh` after the stack is up; idempotent, never fails a deploy). Creates if missing a
  service identity that cannot log in (unusable password, not staff, no alert mail), the organisation `onvizit`,
  the projects api, metrics, inference, patient-web and ops-web, and one API token with read scopes only
  (`project:read`, `event:read`, `org:read`). The token goes straight from the GlitchTip container into OpenBao
  (`secret/onvizit/glitchtip#api_token`; the OpenBao token is passed on stdin) and is never printed, logged or
  written to `.env`; a stored token GlitchTip still accepts is kept. The server-side DSNs
  (`http://…@glitchtip-web:8000/<id>`, including the new `GLITCHTIP_DSN_INFERENCE`) and `GLITCHTIP_ORG` are
  written to `.env`; services whose env changed are recreated and metrics restarts when a new token was stored.
- **Legacy TTS clip clean-up (compliance A7):** `python -m onvizit_inference.voice.purge_legacy --manifest …`
  deletes clip objects that are neither static (in `content/clips/manifest.json`) nor session-marked. Dry run by
  default, `--apply` deletes, prints counts only, refuses without a non-empty manifest. Command in
  `infra/aws/README.md`.
- **Write-once (WORM) audit trail without AWS storage.** Migration 0007 removes `UPDATE`, `DELETE` and `TRUNCATE`
  from the owning application role (and PUBLIC) on every audit, ledger and hash-chain table (`audit_log`,
  `events`, `medlog`, `consent_ledger`, `pii_vault`, `signed_documents`, `recordings`, `pack_promotions`,
  `stats_reset`, `gpu_usage`, and the new checkpoint tables), on top of the existing refusal triggers (now with
  a WORM detail and hint; `gpu_usage` gets its triggers here). Tested as a non-superuser owner role.
- **Daily chain-head checkpoints.** The api writes once a day (hourly check, `ONVIZIT_AUDIT_CHECKPOINT_INTERVAL_S`,
  advisory-locked, idempotent) the head of `admin_audit.v1`, `data_access.v1`, `medlog` and the event chains (one
  digest over all session heads) to the write-once `audit_checkpoints`. `GET /internal/ops/chains` gains
  `checkpoints` (latest checkpoint, verification against the chains, time-stamp status), so a consistent
  rewrite of a whole chain by a database superuser is detected. Metric `onvizit_api_audit_checkpoints_total`.
- **Qualified RFC 3161 time-stamps (BTK / ESHS, A18).** With `ONVIZIT_TSA_URL` set the checkpoint digest is
  time-stamped (TimeStampReq over SHA-256, `application/timestamp-query`, optional basic auth from OpenBao
  `secret/onvizit/tsa`); the token is stored write-once after its status, imprint, nonce, signed attributes and
  signature are checked. Unset: status `not_configured`, nothing is sent. Adds `asn1crypto` (DER/CMS parsing).

- **Ops "Araştırma" screen: research corpus monitor.** Counts by day, language and department, and per record its
  consent (terms) version, which anonymisation rules ran (counts per rule, never the text; `anonymise_report`,
  `text-anon.v1` stored with each new record), the voice conversion outcome and the retention due date. The
  anonymised transcript and voice-converted clips open only for the admin role `platform_operator` (owner decision
  2026-12-14: research is the admin panel; there is no `researcher` role), one request per read or play, each
  written to `data_access.v1`
  (`research.corpus_viewed`, `research.transcript_viewed`, `research.audio_played`); only keys of the known shapes are
  served, never raw audio. A consent check reports records without valid research consent as errors and hides
  them: a missing consent version, an unfinished record, an unexpected object, an overdue record, and more records
  than granted research consents (then no record is listed or served at all). `ONVIZIT_RESEARCH_RETENTION_DAYS`
  sets the due date; expired records are purged at session creation (`research.record_expired`).
- **Staff record of the patient's acceptance and signature** (`GET /api/v1/sessions/{id}/records`, staff JWT): every
  consent entry with terms version, time and language, verified against the audit chain; the signed document's
  signature and payload hash verified again; the event chain; the retention due date from
  `ONVIZIT_RECORD_RETENTION_YEARS`. Audited as `session.records_viewed`.
- `docs/legal/compliance-review-2026-12.md`: technical compliance review for the hospital's lawyer and data
  protection officer (KVKK, cross-border transfer, Ministry of Health, research, e-signature, medical device,
  audit and accessibility), with open actions by role. Not legal advice and not a sign-off.
- **On-prem contracts v1 (RB-02).** `docs/contracts/onprem-v1.md` is the one contracts document for the pod
  rebuild after the owner decisions of 2026-12-19: the pre-visit table with plain columns (unique per TC and
  appointment, revision history, reader and context-writer roles, SQL for the owner's service), the appointment
  lookup adapter and its fake, the Responses-style model endpoint (timeouts, up to 256 parallel), the STT and TTS
  adapters with the 1.2 default speaking rate, the runtime settings keys edited from the admin panel, ports and
  printed access links, the form JSON keyed by field ids, and the ICD suggestion block. JSON Schemas are in
  `docs/contracts/schemas/`; `packages/clinical-schemas/tests/test_onprem_contract_doc.py` validates every JSON
  example in the document against them (dev dependency `jsonschema`). Documents and one test only.

### Changed
- T0 red flags follow the told complaint (site finding 2026-12-22, item 4: a stroke story with no headache was asked "worst headache" and "thunderclap" before anything else neurological): the frontier orders the eligible T0 red flags by how well the told complaint names them (the chief complaint and the labels of the items told "yes", read with the shared item vocabulary `item_vocab.term_score`; a negated or hedged clause tells nothing; a single label word is too weak), ties in the signed pack order (`frontier.t0_red_order`). Only the places the T0 red flags already hold are refilled, so the same items are asked under the same rules; nothing named keeps the pack order. The decision model's priority pool keeps only the best-named T0 red flags (`decision_model.complaint_named_first`), so its information-gain pick cannot ask a headache flag first either. Every T0 red-flag question logs `t0_order` with each eligible flag's reason (`told`, `named`, `pack_order`) and score: item ids and numbers only, never the patient's words. The order is a function of the log (P15).

- Clinical sign-off revision 30 (owner decision 131, sim review r30 T1, docs/review/signoff-r30.md, items A1 to A4): in dahiliye a told cough is recorded on the signed item "Öksürüğünüz var mı?" (`cough_present`, module `cough_told`, asked only as its told-check) and the trigger `t_cough_breathing` asks `breathless_at_rest`, `chest_pain_present` and `coughing_blood` before prompt 2 (both red flags before the bleeding screen unless told); a "yes" to coughing blood or to breathlessness at rest is RED with the signed RED script, coughing blood left unknown is YELLOW (`y_red_flag_unknown`, "Yanıtlanmadı: …"). `coughing_blood` and `r_coughing_blood` move unchanged from gogus_hastaliklari to `common` (module `cough_red_flags`, opened by no common trigger; script `s_red_cough`, the signed RED text, same clip); gogus_hastaliklari keeps it always asked (T0 `tier_overrides`). dahiliye 0.1.11, common 0.1.15, gogus_hastaliklari 0.1.10; every department hash but pediatri re-signed; en/ar/ru moved with the items and re-pinned, no new translated text. The optional A5 alert rows were not part of the signed T1 and are not built. No new patient-facing wording.
- Clinical sign-off revision 29 (owner decision 130, sim review r29, docs/review/signoff-r29.md): S1, the booth switch `R29_TOLD_INJURY_KEPT` is on, so after a sprain or blow told in the story and a repeated "düşmedim" at the told-check a "Bilmiyorum" keeps the told injury (checked again at the end) and the limb red flags are asked; never after a signed denial of the injury itself. S2, the staff line "Yanıtlanmadı: {yanitlar}" on the eight YELLOW rules raised by an unanswered red flag (`common_cocuk`, the 18 department packs with `y_red_flag_unknown`, `common`, `common_genel`, `psikiyatri`, `ddx_chest_pain`, `ddx_headache`, `ddx_abdominal_pain`; each version bumped, every department hash re-signed, en/ar/ru re-pinned with no translated text changed). Staff only; no rule's `when` or level changed; L1 and the read-back line not signed, not built.
- Sim round 29 N12 display: "orta" / "hafif" said to a 0–10 question (stored as the signed "Bilmiyorum") now shows the told word, the signed option label of the verbal severity ("Orta", "Az"), in the receipt under the reply and on the end check and summary the patient signs. The stored answer, triage and the staff view are unchanged; no new words.
- Clinical sign-off revision 25 (owner decision 117, sim review r27 N11): the urology uncontrolled-colic rule and its staff line also read a 0–10 pain score of 8 or more, and the urology decision table no longer covers the pain score by the severity, so it is asked after a told severity too (uroloji 0.1.11, decision table 0.1.4, translations re-pinned). Escalation only; no patient-facing text changed (no clip).
- RB-48, owner decision 119: the pre-visit hover card leads with why the patient came today and what is red. First the reason for the visit (`data-block="reason"`, "Başvuru nedeni"): the chief complaint in the patient's words, taken from the form field that `_onvizit.sources` says the booth item `chief_complaint` filled and cut after three lines, with its onset from the map's `onset` fields ("Başlangıç: 2 gün önce · 19.12.2026"). Then the red alert, as a solid banner from edge to edge. Then the patient's questions (how many, the first two) and one chip per must-know kind (`CHIP_KINDS`: blood thinner, allergy, pregnancy, child-reported), each showing the item that says more than yes / no. The red-flag answers (the red alert names them), the medicines and the other important items stay in `content_json`. New attribute `data-reason`; `IMPORTANT_SHOWN` is gone and `QUESTIONS_SHOWN` is 2. The look is the owner's pick of three directions, "Calm health" with banners across the window: a white band with the Vivax mark and the complaint large, a soft grey ground with white cards and pills, one accent and red, two weights of the embedded Inter, no shadows, gradients or glass; printed, the banner is a red outline and nothing is cut. It replaces the gradient band and the glass cards below. Contract section 10.4, the guard tests (`Page.reason`) and the sample in `docs/samples/` follow.
- RB-48, owner decision 115: `previsit_record.html` is now the doctor's hover card in the agenda, about 400 px wide with no scrolling for a typical visit: the red alert, "Hastanın doktora soruları" (first after the red alert, decision 106), the important items (one row per kind, the first three of each) and a one-line footer with the written time; a long list ends in "+N daha". The form's parts, the owed / told / unanswered lists, the ICD suggestions and the story leave the page and stay in `content_json` (unchanged) and the admin panel's record view. Contract section 10.4 and the sample in `docs/samples/` follow. The card reads at a glance: a 14 px base, the red alert as a banner with an alert mark, the questions as speech bubbles, a tinted tag per kind of important item (label muted, value strong), and the written time in Türkiye time (dd.mm.yyyy HH:MM). Owner decision 118: the card has no identity line (name, age, sex and appointment time come from the appointment service and are in the EHR already); `previsit_html.render` takes no header and `previsit_output.header` is gone. Section titles carry a count badge (questions, important items), the translation notes are quiet pills, and a non-Turkish session's footer says the important items keep the patient's own words. It reads as a small report: the Vivax mark and "Ön vizit raporu" on top (CSS only), frosted liquid-glass cards with squircle corners over a soft tinted backdrop; plain when printed. The Vivax mark is the booth's own logo and the font is the booth's Inter, both embedded as data: URLs (about 38 KB per row; still nothing loaded); the important items are hairline-divided rows (label muted left, value strong right) under a tinted kind tag. A brand gradient band carries the mark and the title; the red alert is solid red with white text and floats over the band; titles are bold sentence case; each kind of important item is its own card with a coloured edge.
- RB-49 (owner decision 116): on the booth stage no button, field, answer tray, patient tile or way-out key lies over Viva or Vida any more. On the phone, tablet and portrait kiosk she stands whole above the controls, sized from her real figure (the clip manifest now gives each character's torso width) to fill the room between her words and the tray; on the landscape kiosk every tray stands in the column under her words, beside her. Sheets still cover her and she peeks over them (decisions 77, 78). Option tiles use two columns where two fit (three on the landscape kiosk, three options in one row); on the tablet and the portrait kiosk the answer trays take the screen's width; the keyboard key shares the last row instead of a row of its own; the appointment rows stay inside the screen; the round header controls are 52 px targets on the phone. `tests/e2e/mascotClear.spec.ts` fails on any overlap or target under 48 px on every booth screen (first screens, intro, department and its picker, story, check, yes/no, number, options, voice, history and summary, colleague, finish, child mode) at 1080x1920, 1920x1080, 820x1180 and 390x844, in Turkish and Arabic.
- Pre-visit HTML redesigned in the booth's look: red banner and important items on top, story last; no level wording.
- The research switch and its retention are read live on the pod.

- **Pack revision 20 (owner-approved, 2026-12-19), signed content.** The 11 items drafted from the simulation
  review of round 23, all approved by the clinical owner at their default recommendation (item 1 as option A; item
  4 as "do not lower 84"), signed by roles only (the clinician, the pharmacist for the medicine check, and Vivax
  Teknoloji) on the clinical owner's instruction (docs/review/clinical-signoff-r20-2026-12-19.md,
  content/packs/SIGNOFF.md). Decision tables: the kadin_dogum obstetric alert row is three rows, each naming its
  own red flag (bleeding, reduced or absent fetal movement, fluid leak), so "bebek kıpırdamıyo" alerts the staff
  from the story and the reply "hiç kıpırdamıyo" is a checked yes; a moving baby no longer alerts. With the new
  cues (verb stems with no "bebek" word), "bebeğim" beside a fetal-movement cue is read as the patient's own baby,
  not as another patient, so "bebeğim hiç hareket etmiyor" tells the red flag too. A
  gogus_hastaliklari row for a reliever that no longer helps closes the story and asks the signed question first.
  uroloji: the colic YELLOW and its staff line also read the current severity of 8 or more. ortopedi staff line
  "Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin". Medicine checks 1.3.0: "Diüretik kullanırken
  kısa sürede kilo artışı: kalp yetmezliği açısından değerlendirin". New questions: the verbal severity question
  ("az / orta / çok", asked only after "Bilmiyorum" to the 0–10 question; "Çok" is YELLOW) and the open closing
  question of the RED core (never asked outside it). New phrases: the bridging sentence before the RED-core
  questions and the two endings of the yes/no read-back. The reliever threshold of 84 a week is unchanged. The
  English, Arabic and Russian translations are signed with it. No RED or YELLOW rule was lowered or removed. Clips
  to render: 1392 characters (381 new, 1011 of the relative's wordings of revision 19).
- **Pack revision 20, the code of the approved items.** "N saatte bir" is counted over the 24 hours of a day, so a
  reliever used every two hours is 84 a week and meets the signed threshold (it was 56 over 16 waking hours; the
  tests that fixed 16 hours change with the owner's approval). The ortopedi RED core asks the signed weight-bearing
  question after the head-injury questions (`red_core_started.told_open_slots`). The RED core ends with the open
  closing question, once, after its slots and inside its six questions (`red_core_started.closing_item`; a core
  that uses all six on its slots does not ask it); the reply is stored and shown to staff word for word and no rule
  reads it. In a relative's session
  (`narrative_submitted.informant: proxy`) every question that has a signed third-person wording is shown and
  spoken with it, and the clip build and the manifest gate read `text_proxy_tr`. The Turkish read-back of a yes or
  a no names the fact ("Yani bebek hareketlerinde azalma yok, doğru mu?"); 28 labels that do not read in that frame
  keep the old form by the build's choice, until the owner's read-through of the 198 labels listed in the record. The signed bridging sentence is said once before the first RED-core question. Decision tables:
  an alert row that names no red-flag item and no RED-rule input is rejected; four signed gate-only rows are exempt
  by name until their next sign-off. Older session logs replay as they were. Round-23 personas 3, 4 and 8 are
  replayed end to end through the API (`services/api/tests/test_signoff_r20_wiring_api.py`). Items 5, 6 and 10 are
  partly built (reasons in the record).
- **Pack revision 20, the review of the build.** Code and records only; no signed content changed. A baby that
  does not move is read in every tense and form in the story and in the reply ("bebek hiç kıpırdamadı", "bebeğin
  hareketleri çok azaldı", "bebekte hareket yok", "kımıldamıyor", "hissetmiyorum": the signed cues are present-tense
  stems), by the reader's own second layer; an affirmative "-mış" past ("bebek bugün çok oynamış", "hareket
  etmişti", "işe yaramıştı") no longer matches a negated cue stem, in any table. A reliever rate that is a doctor's
  advice, the past, a condition or the relief is not the patient's use now and pre-alerts nobody; a range is read
  on its frequent end ("2-3 saatte bir" is 84 a week); hours with no "bir" are no rate. The RED core's closing
  question is inside the six questions (the first build asked it as a seventh). The record no longer claims an
  owner read-through of the read-back labels, lists all 198 for it, and lists four new sign-off items the review
  proposes (not built). `signoff.at` of the three translated phrase files is 2026-12-19.
- **Pack revision 21 (owner-approved, 2026-12-19).** The four new sign-off items the review of revision 20 proposed
  (N1 to N4) and the seventh RED-core question, signed by roles only (the clinician and Vivax Teknoloji) on the
  clinical owner's instruction (docs/review/clinical-signoff-r21-2026-12-19.md, content/packs/SIGNOFF.md). N1: ten
  more fluid-leak cues in kadın doğum ("sularım geldi", "suyum boşaldı", "kesem patladı", "alttan su geliyor"). N2: a
  second reliever row of 109 cues in göğüs hastalıkları ("fısfıs", "pompa", "hiç işe yaramıyor", "spreyin etkisi
  azaldı") and a deny list, a new field of an alert row, for the sprays that are no inhaler ("burun spreyi işe
  yaramıyor" no longer tells a failing reliever). N4: in the story the fetal-movement cues need the baby in their
  sentence and never read a first-person verb ("yerimden kıpırdamıyorum" alerts nobody); the reply reader is
  unchanged, and a story that says the pregnancy or names the baby keeps its alert through the reader's own layer.
  N3, partly built: the uroloji colic staff line also needs a flank pain; the YELLOW rule is not narrowed, because
  that would take a worst pain of 8 or more with vomiting and no flank site from YELLOW to GREEN (for the owner).
  The RED core's closing question is always asked last and may be a seventh question; the clinical slots stay at
  most six (`red_core_started.closing_beyond_max`; a revision-20 log replays as it was). Decision tables kadin_dogum
  0.1.4 and gogus_hastaliklari 0.1.3, pack uroloji 0.1.9. No patient-facing text changed: no clip is needed.
- **Pack revision 21, review of the build (2026-12-19).** Two independent reviewers ran the build against
  revision 20; what code could fix is fixed and no signed text changed (table and pack hashes as they were). A
  regression on a red flag: a story that says the pregnancy and calls the unborn baby "çocuğum", "oğlum" or
  "kızım" ("hamileyim, çocuğum 2 gündür kıpırdamıyor") no longer closed; the reader's own layer now tells the
  flag there and where "karnımda" stands beside the verb. The waters broken with another symptom denied ("suyum
  geldi sancım yok") told nothing in the story and read as a no in the reply; both are the flag now. The approved
  cue "suyum gelmeye" no longer matches "gelmeyecek" / "gelmeyebilir". The reliever question read the signed rows'
  own words ("yetmiyor", "hiç etki etmiyor") as a confident no; they are a checked yes (a property test pins
  it). The deny phrases are read in the forms a patient says ("burun sprey", "burun spreyleri"). The movement
  question reads "hiç yok" and "yok ama bugün biraz az gibi" as a checked yes, "fark etmedim" as unsure and
  "normal hareket ediyor" as a checked no. Another symptom denied beside the bleeding or movement flag
  ("hamileyim kanama var ağrım yok") no longer denies the flag. A "böğrüm" typed with its letters is no longer
  quoted to staff as "göğsüm". A red flag said with "kızım" to the listener ("nefes alamıyorum kızım") gives its
  story alert again (round 24 S2), and a test fails on any new module-level name bound twice. The records no longer say the owner approved N1
  to N4 "exactly as listed": the baby-in-the-sentence condition of N4 is the owner's decision beyond the proposal
  text, its stem "bebe" the build's choice, and its cost a build consequence for the owner. Eight items that need
  signed text are proposed for the next revision (docs/review/clinical-signoff-r21-2026-12-19.md, P1 to P8).
- **Pack revision 22 (owner-approved, 2026-12-19).** The items SC2 to SC9 drafted from sim review r24 and the
  items P1 to P8 the review of revision 21 proposed, signed by roles only (the clinician and Vivax Teknoloji) on
  the clinical owner's instruction (docs/review/clinical-signoff-r22-2026-12-19.md, content/packs/SIGNOFF.md). On
  the pod only the red column changes (decision 1); staff lines, the RED script and the RED core are the cloud
  flow's. Internal medicine: a reduced-urine red flag (`low_urine`, the signed urology question), RED with a fever
  or a confusion and YELLOW alone, its story cues, and the fever question in the RED core after a confusion RED;
  the low-urine questions read "normal yapıyo" as a no and "hiç yapmadı sabahtan beri" as a yes (it was a no on a
  red flag). Urology: blood in the urine, nausea and stone history weigh in the order and are never cut. Chest:
  "konuşurken nefesim yetmiyor", "cümle kuramıyorum" with "nefes" are the breathing-at-rest red flag. Cardiology:
  how many kilos and over how long, "Kalp yetmezliği" in the history list and in `y_hf_pattern`. Two staff lines
  may read told facts in a RED session, marked "(doğrulanmadı: …)". A relative's RED script and RED-core bridge.
  A told "no" on an item that is no red flag is checked as "Anlattığınıza göre ateş yok, doğru mu?". Aliases
  "içmem" (with "pek / fazla / her gün içmem" as "Ara sıra") and "hep aynı şekilde / şiddette"; a bare "hep aynı"
  read in code. More words for the unborn baby, 30 more leak cues, the "safra" guard (new alert row field
  `not_after`), 11 more sprays and pumps that are no inhaler, 20 more reliever cues, the sided "yan", "böbrek",
  "boşluk" as the flank, a relative's report of no fetal movement, and "evet hareket ediyor" asked again.
  486 characters of new Turkish spoken text await render (not rendered here).
- **Pack revision 22, review of the build (2026-12-19).** No independent reviewer could be started from the build
  session; the builder's own clinical-safety pass (408 sentences against revision 21) and rule-compliance pass
  fixed in code: little urine said with "az" or "tuvalete gitmedim" is a yes, never a no; "nefesim yetmiyor" beside
  the speech cue no longer hides the told red flag; "gözümün suyu geldi" is no leak; "var gibi, ölçmedik" is a yes
  and "ölçmedim" alone an "I don't know". Nine items are proposed for the next revision (Q1 to Q9).

- **Pack revision 19 (owner-approved, 2026-12-18).** The 12 items drafted from the simulation review of round 22
  ("Approve all 12"; item 2 decided as "YELLOW + staff line"), signed by roles only (the clinician and Vivax
  Teknoloji) on the clinical owner's instruction (docs/review/clinical-signoff-r19-2026-12-18.md,
  content/packs/SIGNOFF.md). A T2 input that would complete a half-armed RED rule is asked first too, and a failing
  reliever opens the asthma-control questions (the night waking and reliever uses come next). An uncontrolled colic
  in uroloji (worst pain 8 or more with nausea or vomiting) is YELLOW with the staff line "Kontrolsüz kolik ağrısı:
  erken analjezi/antiemetik"; dahiliye has the staff line "Ateş + bilinç değişikliği: sepsis/İYE açısından
  değerlendirin". Decision tables: uroloji stone cues, dahiliye dialect confusion cues ("sacmaliyo", "tanimiyo",
  story only), ortopedi `aggravating_activity` / `daily_limits` cover each other. The kardiyoloji RED core asks the
  signed radiation and nausea items after age and sex. Sided ankle aliases of the foot sites; the staff story says
  "Geçirilmiş kalp krizi.". New item field `text_proxy_tr`: the signed third-person wordings (en/ar/ru translated)
  for a relative who types, not yet shown. Items 6, 7 and 8 partly built, 10 (the fall-premised question) not
  built. No RED or YELLOW rule was lowered or removed. No new spoken text is in use, so no clip is due.

- **Pack revision 18 (owner-approved, 2026-12-16).** The 9 items drafted from the simulation review of round 21
  ("Approve all 9"; item 6 decided as "3 options"), signed by roles only (the clinician and Vivax Teknoloji) on the
  clinical owner's instruction (docs/review/clinical-signoff-r18-2026-12-16.md, content/packs/SIGNOFF.md). Passing
  out, drowsiness or confusion, and vomiting after a blow to the head are red flags, each RED (NICE CG176); a
  reliever that no longer helps is RED with night waking or use every two hours (the YELLOW stays). The injured-limb
  question has three answers (normal / zor ama / hiç), YELLOW only for "Hiç basamıyorum ya da kullanamıyorum" (help
  included, as the former "no"); the decision table reads its signed row through the new `yes_codes`. The
  cardiology cold-sweat and duration story cues name the red flags `cp_cold_sweat` and `cp_rest_20min` (story only).
  New pack field `staff_lines`: staff-only "Doktor dikkatine" lines for heart-failure signs, a sepsis picture, a
  blood thinner with a blow to the head, and chest pain with a cold sweat (with diabetes and smoking as risk
  factors). Staff label "Yakınının sözleri" for a relative's story; the composite pre-alert wording is signed for
  the r21-flow code. Items 4, 5, 7 and 9 partly built, 8 (gestational weeks in place of the pregnancy question) not
  built. No RED or YELLOW rule was lowered or removed. The 3 new Turkish clips (123 characters) are not rendered yet.

- **Pack revision 17 (owner-approved, 2026-12-15).** The 18 items drafted from the simulation reviews of rounds 19
  and 20 ("Approve all 18"; item 1 decided as RED), signed by roles only (the clinician and Vivax Teknoloji) on the
  clinical owner's instruction (docs/review/clinical-signoff-r17-2026-12-15.md, content/packs/SIGNOFF.md). A blood
  thinner with a blow to the head is RED, and a head strike opens five head-injury questions; four fever severity
  questions in urology (confusion, fainting on standing, cannot keep fluids down, very little urine) are each RED;
  the split rigid-abdomen question is a new red flag. New YELLOW rules: the heart-failure pattern (night-time
  breathlessness or orthopnoea with leg swelling or exertional breathlessness, from 60 or with a heart, blood
  pressure or diabetes history) and a failing or very frequent asthma reliever (staff line); a stated pregnancy with
  its week answered is `y_pregnancy_known` (still YELLOW). New questions and options: night-time breathlessness,
  weight gain and breathing at rest in cardiology (leg swelling always asked), the measured temperature in urology,
  "Kaç haftalık gebesiniz?", the onset option "Dün", sided flank sites and wrist aliases, arm and grip options. A
  told pregnancy is asked before age and sex; no inflammatory-joint questions after an injury. Decision tables:
  breathlessness is no chest-pain alert, clot and confusion story cues (new `reader: false` alert rows), the visual
  questions and the orthopaedic site imply each other (new `implies` form `contains`). Staff text "Gebe olduğunu
  belirtiyor." for a stated pregnancy. Items 1, 11 and 16 partly built, 13 (proxy wording) and 18 (painkiller "as
  needed") not built. No RED or YELLOW rule was lowered or removed. The 21 new Turkish clips (926 characters) are
  not rendered yet.

- **Pack revision 16 (owner-approved, 2026-12-15).** The 18 items drafted from the simulation reviews of rounds 17
  and 18 ("Approve all 18"), signed by roles only (the clinician, the pharmacist and Vivax Teknoloji) on the
  clinical owner's instruction (docs/review/clinical-signoff-r16-2026-12-15.md, content/packs/SIGNOFF.md). New
  YELLOW rules: uncontrolled asthma, a swollen joint with fever, fever with flank pain or chills in urology, the
  right-lower-quadrant pattern, an injury on a blood thinner from 65 or with a head strike, and itching, rash or
  swelling after a medicine from the allergy group; the raised-pressure headache rule also fires on a progressive
  headache and lists the answers that made it fire. New questions: joint fever, head strike and fainting in a
  fall, medicine reaction, fever and chills in urology, and record-only department history (ENT, cardiology,
  urology). A GI bleed with a bleeding-risk medicine gives a staff check line (medicine checks 1.2.0). Bearing
  weight only with help is a checked "no"; "sızlama" is a pain quality; gradual-onset replies to the
  thunderclap questions are a checked "no" in neurology, neurosurgery and internal medicine; new pain sites,
  labels and a no-fever wording for the neck question. The booth's static fallback never asks a capped
  discriminator of a mild secondary pain. No RED or YELLOW rule was lowered or removed.

- The story reader names the throat ("boğazım ağrıyor") as the new "Boğaz" pain site where the pack lists it, no longer "Diğer".
- **Research access is the admin role** (owner decision 2026-12-14). The "Araştırma" transcripts and
  voice-converted clips are read by `platform_operator`; the `researcher` role is removed from the ops realm,
  ops-web, services/metrics and services/api. Consent check, per-view and per-play audit, ethics reference
  requirement and no-store headers are unchanged. Compliance review: A15 resolved, A7 tooling ready.

### Fixed
- Fluid booth layout matrix (`tests/e2e/layoutMatrix.spec.ts`): the first screens (consent, T.C. number, appointments, verification) are also checked at the landscape kiosk (1920 × 1080) and a square window (960 × 960), the sizes of the kit hotfix 3b check; and no screen may scroll sideways. That found the consent card's orb halo running 4 px off a 360 px phone (the page scrolled sideways): on a phone its band is now 12 px (`brand/booth-orb.css`).
- Viva no longer nods to nothing on the idle T.C. screen (hospital report on kit 2b; the kit line has it in hotfix 3b). The onboarding showed her `idle` state, whose clip (`idle.mp4`) dips her head and winks every 6 s; on these screens she now stands in her still pose with a slight breath (none under reduced motion). New check `tests/e2e/vivaIdle.spec.ts`: 10 s idle, no clip plays; one key press, at most one nod.

- Admin date filter: typing a start or end date no longer breaks the page (the value is read before the update runs). Bağlantılar keeps each endpoint's calls with filters and the certificates below the board, readable in dark, and the calls table scrolls in its box. The phone drawer's search says its name.
- Site round 6 on the P0 kit: a story reading cut at the request's budget is no longer cancelled. It finishes in the background (inside the concurrency cap) and its facts are merged as the turn's late read with its run (`extraction_late_merged`), keeping only what still applies (nothing answered, skipped, asked or told is asked again or skipped); after the end check has begun nothing is merged (`extraction_late_dropped`). The cut is logged at INFO (`extraction_deadline`), and the model server no longer logs cancelled calls as errors. Tests: `services/api/tests/test_site_late_merge.py`.
- Site P0 (real patients, 2026-12-22): the story step answered `no_body` after the booth's 30 s, with a long complaint and, with two kiosks, with short ones (the model server queueing; the turn's reading and a late read in the same request). One request now waits at most `ONVIZIT_EXTRACT_REQUEST_DEADLINE_S` (18 s) for the models in all (extraction, then the planner with what is left); a call past it is cancelled and never waited for, and the request goes on with the rules' reading (the complaint kept in the patient's own words; `extraction_deadline` / `planner_deadline` logged with the session id only). After a failed or cut reading the late read waits its pause, so one request never asks the model twice. A visit has one extraction call at a time (`extraction_busy`), an api process at most `ONVIZIT_EXTRACT_MAX_CONCURRENT` (2) on the model server, first come first served, and story words resent are never sent again (`skipped: repeated_words`). Tests: `services/api/tests/test_site_p0_deadline.py` (two booths at site latencies, 20 to 25 s per extraction).
- Late extraction facts that still apply are kept (site walkthrough on gf29989b003, items 2 and 3): the engine refused one fact of a `facts_extracted` event on its own (here the free text the pod's model put in the RED core's closing item, which no story may tell) and the api took that as a refusal of the whole event (`engine_rejected_event type=facts_extracted`), so the turn's reading failed (`optional_step_failed step=turn_reading`, `SafeError`), the rules' reading stood alone and the late read of the same words failed the same way (`step=late_read`, `SafeError`), retried on later requests; what the patient had said was asked again. Each fact the engine refuses now names its place in the event (`rejected_events[].fact`, and `related` for a derived value), and the api stores the event without those facts (`BoothService._admitted_facts`; reasons only are logged, `engine_dropped_facts`), so the others are told facts as any (P2): deferred to the end check, red flags among them still asked directly (P6/P9), never answered from the story. A refusal of the whole event (the story closed, the end check begun) is a conflict as before. When the model read the same start as the rules ("iki haftadır": `weeks`), the number it left out (`onset_weeks_count`) is still filled. Tests: `services/api/tests/test_site_late_facts.py`, `services/inference/tests/test_site_facts_shape.py`, `packages/protocols/tests/test_late_facts.py`; eval case `kardiyo_site_stairs_two_weeks` (`evals/decision`). The same loop lost the told complaint, so "Sizi bugün buraya ne getirdi?" was asked after it (site retest on gd8e1c458d8, finding 4, k4). Extraction calls per visit (finding 5: 36 calls of up to 13.7 s in one typed visit): a question-phase reply that is a bare yes, no, "bilmiyorum" or number is read by the rules only (a typed "hayır" cost a model call each time), the same reply words are never sent twice in a visit, at most `ONVIZIT_EXTRACT_MAX_REPLY_READS` replies (default 8) are sent per visit, and a story turn is read by the model at most twice in all (at the time and one late read); after that it is logged as read with nothing (`origin: late`, `skipped: lane_unavailable`, `onvizit_api_ai_late_reads_total{outcome="given_up"}`), so no request waits on it again. Repeats (finding 4, k2b): the common red flag "Öksürürken ağzınızdan kan geldi mi?" answered "no" covers the chest-pain set's T2 "Son günlerde öksürürken ağzınızdan kan geldi mi?" (`told_derivations.same_concept_covers`, `item_covered` rule `code:same_concept`); a "yes" leaves it asked (its own "yes" opens the signed bleeding screen). The sibling and children questions in a cardiology visit are the signed general history block (pack revision 23, `frontier.HISTORY_BLOCK`), asked last and outside the budget, never the planner's; unchanged. Tests: `services/api/tests/test_site_retest.py`, `packages/protocols/tests/test_site_retest_repeats.py`.
- Sim round 30 fixes: (T2) the contact masking of the stored and traced patient text (`anonymise.mask_contacts`, used by the story, replies, answers, the vault and, before the cross-border anonymiser, `traces.deidentify`) also masks a phone or identity number said digit by digit, in groups with a lone digit ("0 500 000 00 00", no stray "0" left) or in number words ("sıfır beş yüz …"), and an e-mail address with spaces around "@" or said aloud ("… at / et … nokta com"); a run of measurements, a date, an age, a duration, a dose or a temperature is never read as one ("3 gündür", "500 mg", "38,5 derece", "38 5 120 80 72"); synthetic canaries in `test_r30_flow.py` and the PHI canary suite. (T3) a masked contact and a request to use it ("telefonum [KİMLİK]", "e-posta adresim [KİMLİK]", "sonuçları oraya da yazabilirsiniz") are left out of the complaint the story fills; the medical words of the same sentence stay ("telefonum [KİMLİK] öksürüğüm de var" → "öksürüğüm de var"); the verbatim story stays the evidence. (T4) a verbal severity confirmed at the 0–10 read-back ("orta") replaces one told earlier ("hafif": "Az"), last confirmed wins (`Fact.replaces`). (T5) the staff story reads a 0–10 item answered with a word with the signed "fact" template and the patient's words under the signed staff label ("Şikâyetin şiddeti: Hastanın sözleri: orta."), no longer among the things the patient does not know; no new template or staff phrase. Owner draft `docs/review/signoff-r30.md` T1, signed as revision 30 (owner decision 131; see Changed): a told cough in dahiliye opens the signed breathing-at-rest, chest-pain and coughing-blood questions.
- Sim round 29 fixes: (N12) "orta" / "hafif" to a 0–10 question (severity, worst severity, pain score) is read once with the signed verbal-severity words: the signed "Bilmiyorum" on the 0–10 item and the word kept as the told verbal severity (checked at the end), so the question no longer loops and the verbal question is not asked cold; a number said with it is still the answer. (S3) noroloji and beyin_cerrahisi no longer ask the diabetes question after "no long-term illness" once the stroke red flags are answered "no": the F13 "no" may fill a triage input only when every RED/YELLOW rule that reads it is already settled false on the confirmed answers (`told_derivations.settled_input`); a number is still never copied (urology asks the pain score). (R4) phone numbers, e-mail addresses and TC-like or identity numbers in the patient's own words are masked (`[KİMLİK]`, the token kept) before the story, replies and answers are read or stored (`anonymise.mask_contacts`, `vault.PATIENT_TEXT_KINDS`), so the complaint and staff story no longer carry them. (S1) behind `booth_service.R29_TOLD_INJURY_KEPT` (off until signed): a "Bilmiyorum" after a re-asked "düşmedim" keeps the sprain told in the story, unless the injury itself is denied with a signed verb ("burkmadım"). Owner draft `docs/review/signoff-r29.md`: S1 switch, S2 doctor line "Yanıtlanmamış uyarı belirtisi: {yanitlar}" for the eight unknown-red-flag YELLOW rules, L1 carried.
- Sim round 28 safety fixes: (R1) a code derivation never fills an item a signed RED or YELLOW rule reads (`told_derivations.triage_inputs`, decision 117), so in urology a numeric severity is no longer copied into the 0–10 pain score and the pain question is asked (colic, vomiting, pain 9 is YELLOW `y_uncontrolled_colic` again); the same guard now also keeps the pediatric fever from the highest temperature, the cardiology pain-now from a headache, the neurology and neurosurgery diabetes from "no long-term illness", and the two vomiting items of dahiliye and endokrinoloji asked, unless a signed decision-table `implies` row names the pair. (N9 remainder) a bare "düşmedim" to the recent-injury question no longer overturns a sprain or blow told in the story: no reading, the told yes stays, the limb red flags are asked. (R5) the trace de-identifier masks a third person's first name after a relative word or a title and before an honorific ("kızım Ayşe", "eşimin adı Selin", "ali bey"). Clinical sign-off revision 28 (decision 128, clinician role; `docs/review/signoff-r28-ped.md`): a child's dehydration, lethargy, breathing or seizure red flag left unknown is YELLOW `y_child_red_flag_unknown` (`common_cocuk` 0.1.6, translations re-pinned); "gözyaşı geliyor / akıyor" denies the tears part of the dehydration red flag (L2); "incittim" is a recent-injury verb (V1). L1 ("su içiyor") was not signed and is not read. Test fix: `test_free_text_answer_is_encrypted_in_events` checks the full plaintext fragments, not a 2-byte prefix that random ciphertext can contain.
- Sim round 27: the signed injury verbs (decision 114, W4) told in the story with the patient's own body part ("dizim burkuldu", "ayağım burkuldu", "dizim incindi") or in the first person ("maçta sakatlandım") are a told recent injury for the patient's check, so the limb red flags it opens come before prompt 2; a bare "düşmedim" to "… bir düşme, çarpma ya da kazadan sonra mı başladı?" denies the fall only and is a checked "no", never a confident one. A clause of a follow prompt's answer answers an item only when it names one of the item's words or its reading needs no word ("sezaryen oldum"): "tiroidim var, levotiron içiyorum, ameliyat olmadım" no longer tells an operation, and the items another fill already read still compete for their clause. After Vela's check is answered "yes, no pain now" on a red-flag question (the earlier yes stays there, decision 105), a premise denial on an ordinary item that takes that pain for granted passes it over (`premise_gone`); an item asked again after a premise denial is asked at most twice, then its answer buttons are offered (`offer_answers`); "Bu ağrı başladığından beri …?" takes the pain for granted, so "aslında ağrım yok ki" there is a premise denial, never a confident "no". Prompt 2 also waits for a gate two steps in front of a red flag (kadın doğum: the sex opens the pregnancy question, which opens the obstetric red flags). The question budget keeps room for an input of a YELLOW rule that the known answers half arm (uroloji: the worst severity once the nausea is said, for the uncontrolled-colic rule): another optional question gives way first. Who brought the patient ("kızım getirdi beni", also before "ama" in the same clause) is no part of the chief complaint: a relative's doing is never read as a change in the patient. A bare "yok" to a history checklist ("Daha önce size bunlardan hangileri söylendi?": `chronic_conditions`, `heart_history`, `exposure`) is "Hiçbiri", checked, as for the family history; a told or answered "no" long-term illness implies "Hiçbiri" for the department's conditions list too (checked at the end), never beside a "yes" for diabetes or high blood pressure. After a told verbal severity the 0-10 question can be asked with a read-back line that confirms it and asks for the number (owner decision 2026-12-21, option b; signed word for word in the clinician role and switched on, decision 120: `content/overlays/severity_readback_tr.yaml`, `ONVIZIT_SEVERITY_READBACK` on, used only while its words match the signed hash; docs/review/signoff-r27-n12.md).

- Admin panel "Bağlantılar" on a server where every service is on loopback (found by the issue 15 chaos drill): endpoint telemetry was keyed by host only, so the model's and the api's calls were filed under the endpoint named last and an outage could show as up; names are now keyed by host and port. A buffered speech-to-text session whose every utterance failed is now recorded as failed (it was `ok`).

- Sim round 26: RB-22 prompt 2 no longer reopens the story while a red flag is due: one still to ask or held, one the story told and is waiting for its check ("bebek kıpırdamıyo" at 34 weeks, the Coumadin head strike), or one a T0 question still to ask could open (sex, pregnancy, `headache_present`, `recent_injury`); a new P6 invariant holds it. The signed injury verbs (W4) answer only the recent-injury question, never "Düşmeden önce bayıldınız mı …?". The chief complaint keeps a clause that tells a change in the patient ("uykularım kaçtı, çok gerginim"). A follow prompt's answer is read for that prompt's own items by their reply readers ("orta şiddette", "beş gibi", "sezaryen oldum", "ameliyat olmadım", "hastalığım yok, ilaç kullanmıyorum") as told facts for the end check, so they are not asked again cold, and the answer to prompt 2 no longer joins the chief complaint. A premise denial that contradicts the patient's earlier "Evet" gets Vela's check (decision 105) at the first denial, on a red-flag question too; there the earlier yes stays and the red flag is asked again, and a red-flag denial that contradicts nothing is asked once more as before.

- Sim round 25: the API image now copies `content/overlays` and `content/forms` (no open or RB-22 follow prompt, child or parent wording was ever served by the image); a two-part red flag ("… az çiş yapıyor mu, ya da ağzı çok kuru …?") reads "bugün az yaptı" as a checked yes and the booth offers the answer buttons after a second unread reply; "aslında"/"artık"/"şu an" no longer stop a premise denial; an injury verb after "düşmedim" is never "no recent injury"; the onset comes from the clause naming the symptom; an answer said with a side question or "neden soruyorsunuz" is kept and read back; "… mı bilmem" ends its clause and one week is one onset bucket. Dialect cues ("başım dönüyo", "midem ağrıyo", "dalga dalga") and the injury-verb yes wait for sign-off behind `item_vocab.R25_WORDS_SIGNED`.

- Installer: a pod installed with `--service-manager none` on a machine booted by systemd now stops and restarts; `onvizitctl status | stop | restart` follow the manager recorded in `deployment.service_manager` instead of asking systemd whenever the machine has it.

- **ICD suggestions that never reached the pre-visit row.** The suggestions job was started when the
  checkpoint's savepoint was released, not when the request committed: SQLAlchemy fires `after_commit` for a
  released savepoint too. On a busy server the job could read the session's log before the commit, find the
  interview unfinished and drop the suggestions, so the row kept the "unavailable" ICD block. The job now
  starts only on the outermost commit (and a savepoint rollback no longer counts as the transaction's end).

- **The square around the round voice control (RB-31).** Round booth controls (microphone, record confirm and
  cancel, "+", number stepper, newest-message button, the orb's stop button) draw their keyboard focus ring as
  a `box-shadow`, which follows the radius on every engine; an `outline` is a rectangle on older WebKit and
  Chromium. A transparent outline keeps the ring in forced-colours mode. The newest-message button and the
  voice pill that holds the orb are opaque (no `backdrop-filter`, which a software compositor does not clip to
  the radius). New `tests/e2e/shape.spec.ts` reads the corner pixels of each round control at rest, with
  keyboard focus, pressed and while listening, in normal and forced colours (Chromium; WebKit with
  `E2E_WEBKIT=1`). The cause was found in the code, not reproduced: in headless Chromium and WebKit the
  shape test passes before the change as well as after it, so this is a hardening and the defect stays open
  until it is checked on the booth's own screen (or a photo of it shows what is drawn).
- **Sim review r23, reply reader (code only; no pack, decision table or lexicon changed).** The baby not moving said
  with a negated verb ("hiç kıpırdamıyo", "bebek oynamıyor", "hareket etmiyor": `item_vocab.NEGATED_SYMPTOM_CUES`) is
  a checked yes on `preg_reduced_movements`, never the "no" it read, with a leading "evet" too (C2); "kimseyi
  tanımıyo" is never a "no" to confusion. An end-check edit the reader abstains on lifts a red flag's recorded "no"
  to unknown with the words kept (C3, `read_yes_no_edit(previous=)`). A "no" against the story's own alert cue
  (`ItemTerms.story_alert`, set by the booth) is read only from a bare no word, checked and kept for the end check;
  any other denial abstains (`Understanding.story_conflict`, C4). A yes to a told number check is the told value
  (`ItemTerms.told_value`) and a current rate wins over a "normalde" baseline (M4). In a proxy story the relative
  written for is the patient at every question (`ItemTerms.proxy`, `understand.proxied_relative`, M5). "bilmiyorum"
  with content after it is a checked unknown (M9); "birden değil, hep öyle" to a "birden …?" question is a checked
  no, never on a red flag (M10); "ilk hamileliğim" is 1 and "hiç / hiç yapmadım" to "kaç kez …?" is 0, checked (M11);
  "yok düşmedim ki, sadece ayağım döndü" is a checked no, and the normaliser writes "ayağım döndü", "hep aynı",
  "taş düşürdüm" (m2).
- **Sim review r23, reply reader, after review (code only).** Four of those readings were too wide and are
  narrowed; each reply named reads again as it did before round 23. "hareket yok" is the baby not moving only as
  the exact word with "yok" right after it (`item_vocab.NEGATED_SYMPTOM_PHRASES`): "hareketlerinde azalma yok",
  "yok hareket ediyor" are a no again, not a yes (C2). "birden değil / hep öyle" never lowers a swelling said new,
  worse, lasting or of the face and hands, nor when "hep öyle" is denied or a "but" brings more ("hep öyle değildi,
  yeni şişti", "aniden olmadı ama yüzüm çok şiş"); "eskiden beri" is no longer a cue (M10). "yok düşmedim" decides
  the head-strike red flag only when nothing or another body part follows; the face, a "but" or another blow
  ("top geldi suratıma", "ama duvara tosladım") is asked again (m2). "ilk" is 1 pregnancy only when said plainly:
  "ilk değil ikinci", "ilk hamileliğimde düşük oldu" give no reading (M11). A yes in a clause of its own beside a
  relative's clause ("he doğru, dedem kimseyi tanımıyo") is a checked yes with or without a proxy, as "evet, dedem
  sürekli uyuyo" already was; the tests now exercise the proxy path with one-clause replies (M5).
- **Sim review r23, story extraction and medicine list (rules only).** A night lost to the chest ("gece oksuruk
  tutuyo uyuyamiyorum") is a told night waking (1, the least the words say); "hiç basamıyorum" / "zor basıyorum"
  tell `cannot_bear_weight` ("basabiliyorum" alone tells nothing); "34 haftalık" in any reply of a pregnancy story
  is `gestation_weeks`; a past stone ("taş düşürmüştüm") is `kidney_stone_history`; a sprained site ("sol ayak
  bileğimi burktum") is where the complaint is (`pain_location`). All pending told facts the patient checks (P2).
  A hypothesis cue followed by a negated verb of occurrence ("dalga dalga gelmiyo") is not said. Medicine list: a
  class word right beside the drug of its class, across a comma too ("coumadin, kan sulandirici"), and the blue
  spray beside the one named reliever are one medicine and no extra "as told" row; "adını bilmiyorum" after a
  named list is no entry; two supplements joined by "ve" stay two ("hamilelik vitamini, demir").
  Review of the branch: the week is taken only when "haftalık" ends the clause or stands before hamile/gebe
  (never "2 haftalık gecikmem / izin / ilaç"); "her gece" tells 7 and a denied chest verb ("tıkanmıyor") tells
  nothing; "sıcak basıyor zor basıyor" is no step; a class phrase after a break said as one more medicine
  ("kan sulandırıcı iğne", "… de var", a list of described pills) stays its own entry.

- **Sim review r23, the flow (M3 alert part, M6, M8, M11, m7, m8, time caps, C1 code part).** A told medicine
  list that names a blood thinner is checked once ("Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru
  mu?", the signed template with the lexicon's names): a tapped or bare "Evet" answers the medicine gate and
  confirms the list, so the anticoagulant + head-strike RED fires on the second answer after the story (it
  was the third); a yes with other words answers the gate alone and the list follows as the same one-tap
  check, no longer a cold question. The medicine list question is that check wherever the told list holds
  only names the lexicon reads exactly. The RED core in ortopedi asks the signed head-injury red flags
  (vomiting, loss of consciousness, drowsiness) after a confirmed head strike, and gastroenteroloji's signed
  orthostatic slot (revision 15 item 28), which the engine had dropped as a red flag, is now asked; every
  RED-core staff item carries the reply verbatim, and what the reply tells for other items is listed as "Hasta anlattı (doğrulanmadı)". The story
  pre-alert also counts a told number of a RED rule's input (reliever use, nights woken), and the ops
  safety view lists every told input of the rule (`item_ids`, `rule_id`). The worst-severity follow-up is
  not asked once the patient said there is no pain (never in uroloji, where the colic rule reads it). Words
  added to the complaint at the end check are read like a reply ("3 kilo aldım" tells the weight gain). A
  story turn queued for a warming GPU with no AI wait open pauses the story's time cap and the pack's time
  budget until the story closes or the model reads it (new event mark, so older logs replay as they
  were). A decision table's alert row that names no red-flag RED-rule input is logged as a warning at
  load (never rejected), and a story-alert eval row can state the item the staff alert must name
  (`alerted`, new rows only). Second review of the branch: after a confirmed head strike the RED core asks
  the medicine gate and list right after age (the head-injury follow-ups had pushed them past the
  six-question limit, so an untold blood thinner was never asked); a core reply to a list question or its
  opener is never kept as another told list ("penisilin" to the allergy list was shown as a told medicine);
  a "no" with words to the gate shown as the told-list check is not the gate's "Hayır" (no `no` candidate
  from `/interpret`); the pain denial that skips the worst-severity follow-up also checks the words after it
  ("ağrım yok değil", "ağrım yok şu an …" are no denial); "Şu anda ağrı: Hayır" alone no longer skips it.
- **Sim review r23, AI availability and staff view hygiene (C5, m6, m9).** A rules-only intake is now visible:
  each story turn records the AI state the session saw (`narrative_submitted.ai_state`, `ai_eta_s`), the staff
  summary has an `ai` block (`intake: rules_only|ai`, the recorded state, a staff line), and the session state
  carries a staff `ai_notice` while a session is opened when the AI is unreachable or its estimate is beyond the
  signed story time limit. The estimate for a cold GPU is the warm-up observed (the controller's new
  `cold_start_s`, else what the API saw), no longer a fixed 510 s. Nothing starts or keeps the GPU running; no
  schedule or spend changes. An onset candidate carries `said_label` ("1 hafta önce" for "bi hafta oldu") and
  the booth shows it instead of the bucket. Staff text: a reply's words are shown once beside its note, a
  relative's clause in a proxy session reads "Yakınının sözleri", a condition the list names is not stated
  twice in the staff story, and the question count at the end check already holds the told facts shown there
  and the values they state with them (the amount and unit of "3 gündür"). Known limit: the count assumes
  every told fact is confirmed, so a rejected one lowers it on the summary. A reply word written with its
  Turkish letters is not taken as repeated by a different word that only folds the same ("açıyor"/"acıyor").
- **Hypothesis cues respect a denied verb.** With the revision-19 stone cues "kasığa vur" and "kasığa in", the
  denied forms ("kasığa vurmuyo", "kasığa inmedi") no longer name the stone hypothesis. Alert cues are unchanged,
  because their finding can be the denied verb ("bebek kıpırdamıyor"). The story-alert eval lists the two new
  dialect confusion cues of revision 19.

- **Sim review r22, cue matching and story reader (rules only):** the decision tables' alert, hypothesis and
  cover cues are matched on the folded text and on its written form (`normalise_tr`), each cue also in its
  spoken forms ("sacmaliyor" → "sacmaliyo", "kasiga vuran" → "kasiga vuruyo", "kaybed" → "kaybettim"); deny
  cues are unchanged. A no word or a child word inside a signed alert cue ("gozyasi yok", "bebegim hareket")
  no longer hides it. The confusion told "2 gundur sacmaliyo, bizi tanimiyo" pre-alerts staff in the story
  turn (the `drowsy_confused` cue guard knows the signed stems). A story eval covers every alert cue of every
  table in an ASCII and a dialect form. Story reader: the start told after a known condition ("astimim var 3
  gundur cok kotu") and never a rate ("2 saatte bi"); the told illness list by its lexicon name ("Astım");
  no joint swelling from a head swelling ("alninda sislik"); own vomiting (`uro_nausea`) and a pink or red
  urine (`abd_red_urine`); orthopnoea ("oturarak uyuyorum", "geceleri yatamıyom") and an own past heart
  attack (`heart_history`); the reliever every N hours (about 7 × 16 / N a week) and this week's night
  wakings; a medicine that ran out ("vardı o bitti") is no current medicine and a stopped cortisone inhaler
  is the controller stopped. A reply to the head-strike questions never tells the faint before the fall.
- **Sim review r22, flow and reader (rules only).** A told medicine list naming a blood thinner, where the
  department's RED rules or staff lines read `on_blood_thinner`, is asked in the RED core right after age and
  never passed over as told (`red_core_plan`/`red_core_skip_told`, copied into `red_core_started`, P15), so
  "Antikoagülan + başa darbe" can show; a rule-level story pre-alert not yet fired stays beside the RED trigger
  (`trigger.story_alerts`, staff RED text; signed wording). The source of a derived RED input
  (`medicine_list` → `on_blood_thinner`) completes a half-armed RED rule and, told, is asked (with its gate)
  before the further head-injury flags; a told "yes" red flag still comes first. A told blood thinner that
  opens the signed bleeding screen is checked before the end check, so the bleeding question is not asked
  after it. Reader: per-week counts said as rates ("2 saatte bir" 56, "günde 10" 70, "haftada N" N; rates that
  disagree abstain, above the maximum the maximum, checked); days to a weeks item (under 7 days 0, "bir
  haftadan az" never 1); a pain verb beside "başka yer yok" is a yes; "ayak bileği" is never a wrist (reply and
  end-check edit); an end-check edit whose one compound reads as two new options is held for a check; "hayır
  kusmadım"/"hayir kanama yok" are confident; a leading yes/no with an agreeing negation, and "çok değil" to a
  "çok …?" question, are checked readings instead of abstentions; "icmiyorum hic" is never smoking; a hedged
  class-only medicine keeps `uncertain`; a single dose said with the "no" to regular medicines is no staff
  conflict.

- **Sim review r21, story reader and normaliser (rules only):** "sol bogrum" (my left flank) is the sided flank
  option of pack revision 17 (`sol_yan`/`sag_yan`), never a chest pain or the chest site, and the normaliser
  shows it "sol böğrüm"; the dialect chest "bagrim" shows "göğsüm" (the unsided "boğrum" keeps its signed chest
  reading). "geceden"/"gecede" keep the stem "gece". New story cues, pending told facts for the end check: a
  head strike ("kafamı vurdum", "başımı çarptım"; "kafasını vurmuş" in a story written for the patient; "kafamı
  çarpmadım" is a told no), waking at night choking (`pnd`, any order within a sentence), weight gain ("kilo
  aldım", "eteklerim dar geliyo"), a reliever that does not help ("ventolin … işe yaramıyo", "2 saatte bir
  sıkıyorum") and, as told red flags (only ever "yes", never from a reply), a cold sweat beside a told chest
  pain and a chest pain told lasting 20 minutes or more with no exertion word. A concern word in the clause of
  a symptom ("kanamam var korktum çok") is its own clause, so the pregnancy-bleeding red flag is told and the
  complaint keeps the bleeding. "ateş yok" without a headache is the general fever item, not the headache
  set's fever. A story written for the mother ("annem için yazıyorum") tells the sex (checked).
- **Sim review r21, flow and reply reader (rules only):** a told blood thinner (Coumadin) puts the medicine
  gate and list in the urgent pool, so the anticoagulant + head-strike RED fires mid-flow, and a pack RED rule
  over the confirmed and told "yes" facts pre-alerts staff in the story turn (triage unchanged, P2); a story
  closed by a told red flag asks it next even where its module is closed; "evet en başta yazdım ya, … beni
  tanımadı" confirms a red flag; "kullanabiliyom ama zor, tutunca acıyo" is a yes to the weight-bearing
  question and an end-check edit saying so applies; "kullanabiliyorum" is never a medicine and a rejected
  told list raises no conflict; "kaç kilo bilmiyom" beside "kilo aldım" is a yes; "bilmiyom, söyleyen
  olmadı" stays unknown; "çok az geliyo, damla damla" under the retention question tells the low urine
  flag (asked next); a fever measured in another reply keeps "En yüksek ateş"; a told sex is not asked in
  the RED core; "kaldıramıyom" names "Bir şey kaldırmak" and one option posted beside "ne alakası var" is
  applied (no 422); the RED trigger carries the other answered items of its modules (``module_items``).
- **Sim review r20, story reader and story close (rules only):** "kanamam var" (my bleeding) is a possessive
  noun, never the negated verb "-mam": a told pregnancy with "bu sabahtan beri kanamam var" (or "pıhtı
  geliyo") tells the pregnancy-bleeding red flag and alerts staff; "kanamam yok", "kanamadı" stay negative
  (C1). The kardiyoloji chest-pain alert cue alone ("merdiven çıkarken nefesim kesiliyo", no chest named)
  no longer closes the story: its told fact is still asked first (C2). Story stems for orthopnoea ("3
  yastıkla yatıyom", "düz yatamıyom", C2), a headache bursting on coughing and starting on waking (C8), the
  urology nausea item (C11), a recent injury ("düştüm"; "düşmüş" in a proxy story) and "bayılmadım" as a
  told "no" for the faint before a fall. A story written for an adult relative ("annem için yazıyorum",
  "babam için yazıyorum") is a proxy story like a child's: the relative's fall, age and measured fever are
  the patient's, staff see a proxy informant (C7). The belly story opens on "göbeğimin etrafı ağrıyor" or
  "sağ alt tarafım ağrıyor" without "karın" (C9). "tansiyon" in the reply to the illness list is a told high
  blood pressure; "prostat" is a long-term illness; "kusmadım" in a belly story is a told "no" vomiting.
  Every told fact stays pending for the patient's check (P2).
- **Sim review r20, reply reader and records (rules only):** a medicine of the signed lexicon named to the
  regular-medicine question ("ventolin. 2 saatte bi. pek ise yaramiyo") is a checked yes; the negated efficacy
  verb is never the answer (C4). A side word drops the mirror option ("sol el bileği" is the left one only), a
  shared site without a side names neither ("iki bileğim" both), "sol bilek" reads the left hand or wrist (C5). A
  word of the question ("artıyor") never names an option alone (C6). "ihtimal ne demek 7 haftalik hamileyim" is
  read past the question as a checked yes (C12). "tansiyonum var baska yok" never adds another chronic illness;
  an end-check edit starting with an explicit "Hayır" / "… değil" applies the "no" with the words as a note
  (never on a red flag, a guard or a time window). "bildiğim kadarıyla" hedges a no; "bi ay buçuk" is 1.5
  months; "şimdi dedim ya" never leaves "şimdi" in a list. The RED core passes "Düzenli ilaç" over once the
  medicine list holds entries (`red_core_started.skip_listed`; older logs replay as they were).
- **Sim review r19, story reader (rules only):** "karnım ağrımaya başladı" is no headache: the head must be
  said as a word ("baş", "başım", "başımda" …), never "başla-"; `ha_valsalva` joins the items told only beside a
  headache (C1). New story stems for a headache worse every week, blurred vision ("gözüm bulanıklaşıyo"),
  swollen feet ("ayakkabıya sığmıyo") and a relative's heart attack, stent or bypass (`early_heart`, or
  `other` when the age said is past the signed bounds) (M3). Told red flags across clauses: a pregnancy told
  anywhere plus spotting is `preg_vaginal_bleeding`, an exertional chest pain plus a later episode at rest is
  `cp_crescendo`, so the staff story alert fires at the story stage; only ever a checked "yes" (M1). The belly
  pain's place and its move to the lower right (`abd_location`, `abd_migration`) and vomiting in a belly story
  (M5); a gestational age is no onset (M8); chills and fever clauses stay in the complaint (m5); the
  read-back starts with the complaint's site and the symptom the story told first, and a sided hip is the
  pack's own hip site (m7); "hamileyim" tells the pregnancy and the sex, checked (m9).

- **Sim review r19, reader and records (rules only):** "kalp var tansiyon var" to the chronic-illness
  question no longer fails the interpret response (the vague-condition reason `vague` joins the entry
  reasons) and a named condition with a "başka … bilmiyorum" tail is a checked yes, never "Bilmiyorum" (M6);
  a no that names the asked item's subject beside another finding ("zikzak yok ama gözüm bulanıklaşıyo",
  "kanama yok. morluk var", and off red flags "yok ama nefesim daralıyo") is a checked no that waits in the
  end check instead of an abstention, its other words kept for staff (M2); "sabahları" / "akşamları" are peak
  cues, so "6 diyim, sabahlari 8 oluyo" and the edit "simdi 6, sabahlari 8" record 6 now and 8 at worst
  (m1, m2); "böğrün" in a pain-site reply or edit is never the chest (M7); facts read from a reply to
  another question cite a `reply_span` (m10).
- **Sim review r18, negation (rules only):** a medicine name is never a negated verb, also as heard
  ("kumadin" for Coumadin read like "-madı" and stored "no regular medicines"); a name with "dedim ya" / "X
  için" is a checked yes plus the entry; staff see a conflict (`said: "story_list"`) when a told medicine list
  stands beside a "no" to regular medicines (C1). "<name> değil (o başka)" denies that entry, and the
  blood-thinner marker only comes from an entry the patient kept (C2). A story red flag said in a negated
  clause ("bayılma falan da olmadı") is no told fact and, answered "no", no "Hikâyede anlattı" conflict; an
  affirmed one still alerts (M2). Azerbaijani "yox/yoxdu/yoxdur/yoxdi", "değilem" and the negative present
  "içmirem" are a checked no; normaliser forms for "değilem, içmirem, isitma, qarın, tərəfdə, edirəm,
  titrəyirəm, dərman" (M5). "bi kaç aydır" to a weeks item is a checked range, never 1 (M10). A prescriber
  beside "içiyorum" keeps the name, and "2 gündür" is never a dose (m2). Restored letters keep the "-abil-"
  suffix's "i" ("yutabiliyorum", m8).

- **Sim review r18 (end check, story cues, records)**: the end check now also holds the medicine list,
  allergy list and regular-medicine answer read from the patient's words and any yes/no or number read
  only with a check (M3); a list confirmed there is confirmed for staff, so the allergy–drug line drops
  "doğrulanmadı" (M7). End-check edits: "bilmiyorum" records not known, another item named in the words
  ("bulantı") becomes a told check, and a site kept as "Diğer" reads back as the patient's note (M9).
  Rules-only story cues for a morning or bending headache and its nausea, asthma night wakings, a stopped
  controller, an emergency visit, cortisone pills, no appetite, childhood eczema and a fever with its
  number (M4); a parent's story ("oğlum için yazıyorum 16 yaşında") gives the age and an informant flag
  (m5). "yeni bişey yok … bazen" is "Hiçbiri" (m1), "bugün sabahtan beri" a fever under a day (m9),
  "ikidir söylüyorum"/"dediler" are said-words and "onu da söyliyim" no complaint (m6, m7); the staff
  story names a condition once and a denied allergy stays in the patient's summary (m11, m12).
- **Sim review r17, reader** (`understand`, `edit_reading`, booth edits and the other-allergies reply). "biraz
  bulanıyo sabahları, kusmadım" to the nausea item is a checked yes, no longer a confident no: another
  symptom's negated verb never answers an item "no", and no "no" is confident beside an affirmed symptom verb
  (C2). End-check edits: "çıkarken" is no removal word, an option said in full is never cut at its own "ya
  da", and an edit that maps to the codes already held is `noted` with the words kept (M1). A multi-choice
  option named by its head word ("merdiven") is read beside one said in full, checked (M2). Clear dialect
  replies read checked instead of abstaining (nocturia, sudden severe pain with an explicit denial, the
  reliever named after "yok", wet work) (M4). "yok başka yok" to "Başka alerjiniz var mı?" is stored as
  "Yok", allergens already listed are not appended again (m1). "kusmuk ne?" alone is `not_understood`, so the
  booth explains and asks again (m9).
- **Sim review r17 (flow): story facts kept, staff level, itch-only questions.** M5: the story cue rules
  (`narrative_fill`) tell getting up at night (`nocturia`), a pressing chest pain (`cp_character`
  "pressure" from "baskı", "taş gibi"; a bare "sıkışıyor" stays asked), the reliever puffs a week
  (`reliever_per_week`; a range on its safe, higher side) and stairs or walking making the pain worse
  (`aggravating_activity`); a start said as a range of months ("1-2 aydır artti") fills `onset` (the amount is
  never collapsed); "ne alakası var tansiyonla" tells no blood pressure. All pending facts for the end check; never a red flag, never from a denied, someone else's or
  reported clause. m5: staff see GREEN marked
  `red_flags_not_applicable` (not YELLOW `red_flags_not_asked`) only for an intake that ran to its end with
  no red-flag item ever open or told; an empty, cut-short or finish-early intake, or an opened red-flag
  module left unasked, still escalates. m6: an itch-only dermatology story covers the generic "a pain now"
  question (`item_covered` rule `code:itch_only`).

- **Sim review r17, records.** "aile hekimi" or "aile doktoru" no longer reads as a relative, so a medicine the family
  doctor gave (e.g. a penicillin) is kept and reaches the Doktor dikkatine line; a nameless pill told beside a
  condition or a named medicine stays as its own entry; the told illness list keeps every condition across turns;
  staff see "Şu an X/10, en kötü Y/10"; a told onset range ("4-5 ay") is read back; small Turkish spelling fixes,
  and the read-back names the told complaint first without stray fragments.
- **The api refused to start after the audit-trail release.** `infra/scripts/gen-env.sh` filled the new blank
  `ONVIZIT_TSA_URL`, `TSA_USERNAME` and `TSA_PASSWORD` keys with random strings, and the settings check rejects a
  timestamp URL that is not http(s). The three keys now stay empty until a timestamp service is subscribed; CI
  checks that the generated `.env` leaves them blank, and `pod-userdata.sh` drops values already written when
  there is no real http(s) timestamp URL.

- **GlitchTip could not reach Valkey.** GlitchTip v5.1 reads `REDIS_URL`, not `VALKEY_URL`; the compose env set only
  the latter, so its cache, Celery worker and event processing pointed at a host `redis` that does not exist.
  `infra/compose/core.yml` now sets `REDIS_URL: redis://valkey:6379/0` (found while verifying the provisioning
  against the v5.1 image).

- **Withdrawal-code hashes are keyed (G6 / A14).** New consent ledger and research record rows store an HMAC of the
  code from the OpenBao transit key `withdrawal-codes` (key version 1; local key in test/dev), domain-separated per
  table, instead of a plain sha256. Codes issued before still work (dual read; the ledger's old rows stay as they
  are, being write-once). Research records are re-hashed with the code at its next use and, until then, re-keyed
  without the code by the daily job (`code_hash_scheme` `sha256` → `hmac_wrapped`), which breaks the brute-force link
  between the ledger and the record.
- **Question order and progress, sim review r16 (M7, m12).** Exertional chest pain relieved by rest (stable angina
  picture): where the pain goes (`cp_radiation`) and how long an episode lasts (`cp_duration`) are asked as soon as
  the slice reaches them (code flow policy `decision_model.CORE_DESCRIPTORS`; the hidden DDx and the early stops
  wait for them), and once the decision table's stable angina / ACS mass reaches its stop confidence the non-cardiac
  chest-pain discriminators (palpation, movement, reflux …) are no longer asked (`settled_capped`; never a red
  flag, rule input or protected item). No signed table or pack changed. The progress fraction and the estimated
  total count only the optional questions the question budget leaves room for (P1: 0.448 for many questions, then
  0.976). A RED core that ran out of questions before its time limit reports `closed_reason: "done"`.
- **Records layer, sim review r16 (M4, M5, M6, M8, M9, m4, m7, m8, m9).** A reply asking why the question is asked
  ("ne alakası var kolesterolle?") fills no other item, and a condition needs "var"/"hasta…" in the same clause
  outside the idiom; a list reply that denies having any ("benim hastalığım yok ki") answers its parent "no" with
  the words as a note and stores no list; a long-term illness or allergy "yes" rejected, edited or answered "no"
  takes its list with it. "hap/ilaç + iç-/al-/kullan-" in any tense opens a medicine clause ("hap içiyorum adını
  bilmiyorum" is a told entry the medicine clarification digs for) and a painkiller taken in the past is the told
  list's occasional note. A medicine list shows each medicine's own words inside its entry ("Ator (akşamları;
  kolesterol için), Beloc (tansiyon hapı; sabah bir tane; …)"). An option named in part ("kırmızı" of "Kırmızı ve
  kabarık") is never coded, from an answer or an edit: its words stay for staff, and an edit naming no option keeps
  the fact with the words as a note (``noted``). A filler piece before the complaint ("o olmasa gelemezdim valla.")
  is left out; "Karın" among the pain sites implies the belly pain and a told "öksürük" the cough; the brief names
  "sağ diz" once and one breathlessness.
- **Rules-only reader safety, sim review r16 (C1, M1, M2, M3, m6).** The booth's last lane (the keyword reader, used
  when the deterministic reader gave nothing and the model lane is cold) never answers a red flag or a yes/no about a
  time window (`keyword_fallback`): "yorgun var ama kafa iyi" was a red "Evet" and "geçen hafta … vardı şimdi yok" a
  fever "Hayır"; the first is now asked again and the second, read as a question about a time window, is a checked
  "Evet" (a property test keeps the fallback from adding a red-flag value).
  A question back about the item's own words ("kafa karisik ne?", "diski ne demek? kan yok") is set aside and the
  rest read, checked; fatigue words are never the drowsiness flag's yes, and a red-flag yes beside "kafa iyi"
  abstains. A duration said against the question's threshold ("10 dk sonra açılıyo" to "yarım saatten uzun …?",
  "15 dakika sürdü" to "20 dakikadan uzun …?") is a checked no (above it a checked yes), kept as a note and in the
  end check. "başka yere geçmedi" denies a spread, "çok değil" leaves a denial of a severe flag standing, and a reply
  that is exactly an option once respelled ("hic kullanmiyom") is confident on a non-red item.

- **Rules-only reader, sim review r15 (C1, C2, M1, M5, M6, m4).** The dialect negative "-mıyı(m)" needs a verb-stem
  ending, so "ev hanımıyım" (a noun with a copula) is never a "no"; a "no" read only from an ambiguous verb ending is
  checked, and a negation that agrees with a negative question ("hiç dışkılayamıyor musunuz?" → "tuvalete
  çıkamıyorum") is never a "no". A reply that denies one of the question's alternatives and names another ("ağrı yok
  aslında, sıkışma gibi") is a checked yes; a "no" to a told "yes" is checked and kept for the end check. Severity
  replies with an episode ("çıkarken olsa 6 7") keep the peak and the patient's words as a note, as do spoken ranges
  ("üç dört ay"). Clause scope: "sadece ellerde, ateşim yok", "göz biraz bulanık", "o da geçti", "bana kimse
  söylemedi. babam şeker hastası" and "tuvalet normal" give checked answers instead of a re-ask. "tırda oturunca",
  "batıyo" and "kızarık" (partial, end check) keep every part; "bilmiyom" followed by a description is never
  "unknown"; "bilmiyorum" in an allergy reply is unknown (checked).
- **Sim review r15: end-check edits, stored lists, the complaint and the read-back (rules only).** (M2) A severity or
  number edit in words ("şu an 3, gece 7-8", "şimdi yok, merdivende olunca 6-7") is read as the number for now with the
  words kept as a note and the peak derived, never a dead end; an edit is "noted" only when words were kept; a yes/no
  edit that denies the label's time frame ("haftalardır değil, 5 gündür var") needs clarification; "Babam şeker
  hastası" on "Ailede hastalık" is diabetes only (a generic "hasta" never names "Başka bir hastalık") with the relative
  kept as a note. (M3) Told and answered medicine, allergy and condition lists show the lexicon entries in the end check
  and the summary ("Beloc (tansiyon hapı), Ator; …"), the rest as the patient's note, filler left out; display only.
  (M4) A piece without a symptom right after a history piece in a later story turn ("…, bırakamadım.") stays out of
  the complaint, and the complaint to check has no ".,". (m5) "göğsüm hırıltı yapıyor" is no chest pain; "şeker yok"
  is a told "no" for the diabetes item; "Uzun süreli hastalıklar" names the known conditions answered "yes". (m6) The
  question total never goes down while questions are left and rises at most two per question; the read-back keeps the
  complaint and the told findings when its list sentences read the summary rows.
- **Sim review r15: question selection and told facts (rules only).** M8: a reply to a question put as the
  told check ("Anlattığınıza göre: …: Evet. Doğru mu?") that reads exactly the told value is the patient's
  explicit confirmation (`interpret` returns `told_confirmed: true`, the candidate `confident`): no second
  "Yani …, doğru mu?" and no red-flag re-ask with its options ("evet dogru, sag el. ama gecti"). Once the
  orthopaedic `pain_location` is answered, a told `pain_sites` naming the same place ("Diz" / "Sağ diz")
  waits for the end check instead of being asked again (a told site elsewhere is still checked at once).
  The decision eval reports the told items put to the patient again per session (`*_reasked_told`). M7: a
  mild pain told after another complaint ("agri var biraz" after the thirst) asks at most two abdominal
  discriminators (`decision_model.minor_capped`); its red flags, rule inputs and protected items stay
  asked. m1: the menopause question for a woman under 40 outside a required department or belly pain no
  longer comes first by default (code-side ordering cost; no table changed). New regression tests pin what
  already worked on main: a story red flag alerts staff in the story turn's own request (m2), and Coraspin
  told in a neuro RED core is a staff bleeding risk (m3).
- **Erişim account list: Keycloak refused the admin client (403).** `onvizit-api-admin` has `fullScopeAllowed: false`, so
  its service-account token carried no `realm-management` roles and `GET /admin/realms/ops/users` answered 403. The ops
  realm now maps `view-users` and `view-events` into the client's scope (`clientScopeMappings`). Realm import does not
  touch an existing realm: on a running pod the same mapping is added once by an admin (see infra/keycloak/README.md).
- **"Dinle" needs the AI / abroad consent (gap G3, owner decision 2026-12-14).** The read-back summary was sent to
  the speech provider abroad whatever the patient chose. The booth now offers "Dinle" only when the session has
  `ai_processing_cross_border`, and asks the api (`POST /api/v1/sessions/{id}/summary/tts`), which builds the text
  itself and refuses without that consent (`403 consent_required`, nothing sent). No new patient-facing text.
- **Chat speech needs the AI / abroad consent too (gap G14, owner decision 2026-12-14).** The chat speaker toggle is
  shown, and bubbles are spoken, only with `ai_processing_cross_border`. The booth's `POST /api/v1/tts` now sends
  only its own fixed texts (intro steps, RED fallback line) straight to inference; any other text goes to the new
  `POST /api/v1/sessions/{id}/tts`, which speaks it with that consent, or without it only when it is a signed static
  text (booth phrases, pack questions and RED scripts), and otherwise refuses with nothing sent. No new
  patient-facing text.
- **On-demand speech clips expire.** Clips rendered by `POST /tts` are marked as session clips, served
  `Cache-Control: private, no-store` and deleted after `ONVIZIT_SESSION_CLIP_RETENTION_DAYS` (default 30; purge at
  start and every `ONVIZIT_CLIP_PURGE_INTERVAL_S`). Pre-rendered static clips are not touched.
- **Consent ledger is tamper-evident.** Every grant and withdrawal is also written to the hash-chained
  `data_access.v1` stream (`consent.granted|withdrawn` with ledger id, scope, terms version, text hash, language,
  time); a changed ledger row no longer matches its audit entry.
- **Research withdrawal at the session route is refused** (`422 research_withdraw_needs_code`): it recorded the
  withdrawal but could not reach the unlinked research record, which then stayed without consent. Withdrawal is by
  the code (`POST /research/withdraw`), which deletes the record.
- **The built-in dev database URL (user and password `onvizit`) is refused in staging and production**; the
  deployment must set `ONVIZIT_DATABASE_URL` (compose and k8s already do).
- **Ops panel health, alerts, error tracking and trend charts.** İzleme merkezi shows a "Sistem durumu"
  card (each component Çalışıyor / Uyarı / Hata / Bilinmiyor with a one-line reason, since when and what to
  do) and "Etkin alarmlar" (firing and pending Prometheus alerts by rule name with Turkish text), both built
  server-side for ops roles only. A new "Hatalar" screen lists recent GlitchTip issues (type-only title,
  count, first/last seen, level, service, release) read server-side with a write-only token from OpenBao
  (`secret/onvizit/glitchtip`), with a link out to GlitchTip. API, metrics, patient-web and ops-web send
  server errors to GlitchTip when a DSN is set; events are scrubbed before sending (no request bodies,
  query strings, user data, messages or local variables). Overview, Kapasite and Hasta yükü get line/area
  charts (API p50/p95 latency, 5xx error rate by service, sessions) with a 1 saat / 24 saat / 7 gün
  selector, crosshair tooltips and honest empty states, fed by fixed allow-listed Prometheus queries
  (`/ops/v1/timeseries?panel=…`); the browser cannot send a query.

### Fixed

- **What the patient volunteers is kept (sim review r14, M9/M11/M8/m1/m4/m5/m7/m8; rules-only path).** A
  painkiller named after a "no" to the regular-medicine question ("yok sadece ağrı kesici içiyom baş için") is
  kept as the told list's note "Ara sıra: ağrı kesici" (the no stands); a volunteered swelling ("akşam şişiyo
  dedim") fills the joint-swelling item and is not asked again; nausea keeps filling the existing nausea items.
  The staff quote of a yes that also denies part of the item starts with the item's cue ("kapkara", "kömür
  gibi"). A hedged medicine name ("belok galiba") is flagged `uncertain` and staff see "(doğrulayınız)". A
  medicine list told in part keeps its told names when the list question is answered with others (end check).
  A multi-choice reply naming one option in full and one in part reads the full one and sends the partial one
  to the end check. Dust and animals in the story fill the chest-diseases exposure options (pisik, toz). A
  unique truncated brand ("largo", "coras") is read as a check; end-check edits and told medicine lists show
  the lexicon names ("majesik" → Majezik, "ator" → Ator). The yes to the surgery question that names the
  surgery fills the told surgery list; "sezaryen dedim ya" is stored as "sezaryen". A replay of persona 6
  asserts the staff "Doktor dikkatine" penicillin/Largopen check for that exact order of replies.
- **Ops panel "Modeller" showed no lines.** The model registry was filled only by a four-eyes model change, so
  nothing configured on the server was ever listed. services/inference now registers its configured lines at
  start-up (and every 10 minutes) through `POST /internal/models/lines`, sending hosts only, never a URL with
  credentials. The panel lists provider, endpoint host, model, timeout, status, and calls / errors / p95 over
  1 h, 24 h and 7 d from Postgres (MEDLOG runs and new TTS usage records), plus the last use; panel overrides
  are marked. Tests: `test_inference_registers_its_configured_lines`,
  `test_model_usage_windows_from_medlog_and_usage_events`, `test_models_and_gpu`,
  "A8 model registry from the server configuration".
- **Reply reader (sim review r14 M1, M2, M7, M8, M10, m3, m9, m13).** On the posture question, "yatınca" /
  "uzanınca" is lying and "ayağa kalkınca" / "dikilince" standing; "sabah kalkınca", "uyanınca" and
  "kalktığımda" are times, never posture ("yatınca daha kötü sanki, sabah kalkınca çok" is no longer the
  standing option); a reply that supports both options abstains (`conflicting_options`). "Haftalardır değil"
  corrects the question's time frame and is never the answer: the rest is read ("bu 5 günde biraz arttı gibi"
  is a checked yes, also sent to the end check). A two-part red flag ("aşırı uyku hâli ya da kafa
  karışıklığı") with one part affirmed and the other denied abstains (`mixed_parts`) in the flow and in the
  end-check edit alike (they gave "Hayır" and then "Evet", and a RED). A hedged yes or no ("öksürünce artıyo
  galiba", "yok galiba") is kept as said, marked `uncertain` on the answer and also checked at the end. "yok
  gözüm iyi", "yok, birden değil, yavaş yavaş", "kusmak yok. bazen mide bulantı biraz" and "evet sıkışma
  oluyo, ağrı değil tam" now read; "başım, başka yer yok" is "Baş". The Karadeniz "kaliyi" reads "kalıyor"
  ("burda kalıyor" to the spread question is "Yayılmıyor"); a clause naming an option beats a leading
  "bilmiyom"; "istemek" is no longer shown as "iştemek".
- **Pain gate, end-check retraction, asthma tightness and NOW numbers (sim review r14 M3, M4, M5, M6, m11, m14).**
  A patient's "ağrı yok / ağrım yok / ağrı değil" to a question that presupposes pain now answers the pain gate
  "no" and closes the pain block; pain facts that were only derived never derive further, and a bare site reply
  fills `pain_sites` only when pain is named. Rejecting a pain gate at the end check, changing it to no, or
  answering it no drops the answers in the blocks it opened with a new `answers_retracted` event (never a red
  flag, never after RED). In an asthma story "göğsüm sıkışıyor" beside nefes/hırıltı/astım no longer fills
  `chest_pain_present`. For NOW items a number with şu an/şimdi wins, geceleri/atakta/en kötü numbers go to the
  peak, and two numbers send the item to the end check. `dka_vomiting` and `abd_vomiting` imply each other. The
  read-back drops duplicate location and pain-score lines and double periods, and the booth header no longer
  shows a question total. Persona 2, 6 and 8 quotes replay as regression tests.

- **Ops panel: Erişim no longer answers 503, and the ops-web scrape alert clears.** The API now calls the
  Keycloak admin API on the internal base `ONVIZIT_KEYCLOAK_ADMIN_URL` (default `http://keycloak:8080`;
  realm still read from the issuer) instead of the public issuer host. Admin-API failures are counted as
  `onvizit_api_keycloak_admin_errors_total{reason}` (alert `KeycloakAdminApiFailing`), not as login
  failures, and the 503 names the source and reason. ops-web serves an unauthenticated, PHI-free
  Prometheus `/metrics` (request counts and latency by fixed route template, BFF upstream status, build
  info), blocked at the public Caddy host like the other services.
- **"Veri alınamadı" boxes say which source failed and why.** Errors from the metrics service carry
  `source` and `reason` (e.g. Prometheus, unreachable; Keycloak yönetim arayüzü, HTTP 404) next to the
  error code, and every ops screen shows them.
- **Owner report 2026-12: wrong topic lead-in, out-of-range numbers, long read-back.** A follow-up's
  lead-in ("… hakkında birkaç şey daha soracağım") names a told fact only when the question really
  follows it up (same module, the fact's trigger opened it, a told chief complaint before its onset or
  severity, or a told pain before a pain question); told diabetes no longer leads into the dermatology
  atopy question. A number outside the item's signed min/max ("yaş 567") is refused on every path: the
  answer and correction endpoints return 422 `value_out_of_range` with the bounds and the booth asks again
  with its signed "between {min} and {max}" message (the RED core's age too); the keyword reader and the
  model lane never offer it. The patient's read-back is a brief history of today's visit (`brief_text`:
  today's complaint first by its signed label, when it started once, the other told findings, regular
  medicines, allergies; at most five
  sentences from the signed templates), never the raw story or a name in it; every answer stays a summary
  row to check and edit, and staff keep the full story brief.
- **Full medicine and condition lists with codes (revision 14, "full lists + codes").** The public TİTCK
  licensed medicines list (published 2026-12-11) is generated into `content/lexicon/medicines_titck_tr.yaml` by
  `scripts/gen_titck_medicines.py` (5,535 brands: 1,745 extend 212 hand ingredients, 3,790 name 1,540 TİTCK
  ingredients classed by ATC); every hand medicine has its WHO ATC code and every condition its WHO ICD-10
  categories (nine new chronic conditions). TİTCK names are matched strictly (indexed by sound key; "eczane",
  "diğerinin", "benzeri" are never medicines; a near TİTCK name is always asked). "kalp ilacı", "şeker ilacı",
  "tiroit ilacı", "kan sulandırıcı", "mide ilacı" and "romatizma ilacı" offer brands of the classes of that use,
  ranked by the TİTCK list; "kalp", "tiroit", "böbrek", "karaciğer", "romatizma" and "akciğer" ask "Hangisi?
  Bilmiyorsanız da olur." with the signed condition names and "Bilmiyorum". Staff see ATC and ICD-10 codes beside
  each list entry; the patient never does. Parsing is about six times faster (cached sound keys). Signed by role
  only (pharmacist and clinician), `content/packs/SIGNOFF.md` revision 14.
- **Headache details told in the story (sim round 13 smoke).** "Sabahları daha kötü", "giderek artıyor",
  "kusuyorum" and "gözüm kararıyor" now fill `ha_morning_worse`, `ha_progressive`, `ha_vomiting` and
  `ha_visual` from the story (confirmed by a yes/no told-check) instead of being asked again; "kusura
  bakmayın" and a bare "artıyor" tell nothing; "kusma yok" is a told no.
- **Reply reader (sim review r13 M1, M2, M3, m5, m6).** On a worsening question ("giderek", "eskisinden",
  "daha sık"), "5 gündür var, her gün aynı gibi", "hep aynı" and "değişmedi" are a checked no (no longer
  a confident yes); a bare "var" gives no reading; "aynı değil, arttı" is never a no; a yes on an item that
  guards a red flag needs an explicit yes word to be confident. "yok öyle değil, sıkışma gibi" to the
  tearing-pain flag and "kusmadım ama midem bulanıyor" to a vomiting question are a checked no (the nausea
  still reaches the reply facts). A fully named option beside a partial one is kept ("Kuru ya da
  çatlak"). "kaburganın altı yanıyor, ateş gibi" is a simile, never a fever, and the story tells the
  headache set's fever (`ha_fever`) only beside a told headache. "bilmiyorum" to a multi-choice question
  is "Bilmiyorum" where the item allows unknown (the API now stores a multi-choice `unknown`), and "hep
  var", "geçmiyor" read as "Sürekli".
- **Medicines and allergies (sim round 13 C1, M5, m7).** A "yes" to the regular-medicine question that names
  lexicon medicines ("ventalin … largopen verdi onu içiyorum hala") now fills the told medicine list with the
  patient's own clauses, as the allergy question already did, so the names and the penicillin/amoxicillin
  "Doktor dikkatine" staff line are never lost. Fuzzy names: "majesik" reads as Majezik (s/z, like the
  existing c/k "belok" → Beloc); "eelix" stays ambiguous. A one-off use ("bi de majesik içtim bi kere") is
  kept in the list, "doktor verdi, içiyorum hala" is ongoing use, "kolesterol ilacı ator" no longer fills
  the disease list with the sentence, and "hah"/"galiba" are dropped from stored list text. A medicine list
  answered with an unconfirmed close match goes to the end check with the lexicon's name; the story's
  "covered" list no longer shows "Kullanılan ilaçlar" when no name was told. The reaction said after an
  allergen ("kurdeşen döktürmüştü") stays in the told allergy list.
- **Booth flow and record (sim review r13 M4, M6, M7, M8, m2, m4, m11).** The interpret result carries a
  `readback` of every option read; a multi-choice reply not read exactly, or a red-flag "no" the words gave
  only with a check, is checked again at the end. "Göbek" reads as the navel area, not the groin or flank;
  "gitmiyor, sadece orada" / "vurmuyor" read as the none option of a spread question; the loose reader no
  longer matches "bilmiyorum" or "sadece" to an option by consonants alone. A told red flag that ended the
  story and is answered "no" lets the patient go on with the story; breathlessness said only of the night
  no longer ends it. "Kalkınca başım dönüyor" is a told `abd_faint` (asked directly) and the staff
  haemodynamic prompt quotes it. A told right knee fills `pain_sites` and a pain severity fills
  `pain_score` (told). "Kuru öksürük" is a told "no sputum". An answer on the RED core screen
  after the time cap ends the core as `time_limit`. The read-back says the onset once and drops the "no
  regular medicines" line once a medicine list is told.

### Changed

- Admin Ayarlar: "Sunucu ve ekip arkadaşı" is under Kiosk, not Sistem (owner decision 197).
- **Pack revision 15 (owner-approved, 2026-12-14).** The 35 items of the consolidated sign-off list, signed by
  roles only (the clinician, the pharmacist and Vivax Teknoloji) on the clinical owner's instruction
  (docs/review/clinical-signoff-r15-2026-12-14.md, content/packs/SIGNOFF.md). An allergy-group clash between a
  medicine and an allergy asks the current-reaction red flags (hives, face/lip/tongue swelling, breathlessness
  at rest; RED) and is YELLOW at least. A T1 question that would complete a half-armed RED rule is asked
  first; exertional chest pain protects radiation and duration. The bleeding question needs an injury,
  bleeding or blood-thinner context; the cardiometabolic screen comes last under 40 outside cardiology,
  endocrinology and nephrology; the menopause question from 45 or with a gynaecological complaint. New
  questions: headache nausea, asthma control, nocturia, dry mouth, polyphagia, wheeze, worst severity,
  "Başka alerjiniz var mı?" (adds to the allergy list), long-standing cough, what makes joint pain worse.
  Plain-language and recent-onset wordings, clarify templates, `why_tr` lines, the "Kırmızı"/"Kabarık" split,
  quality aliases, "kireç" as osteoarthritis, the signed allergen lexicon v1.1.0, occasional medicine use read
  as a checked yes with the "Ara sıra" note and the "Kullandığınızı söylediğiniz ilaçlar" read-back (reverses
  R7-m5), the gastro RED-core orthostatic question, the fingerstick glucose staff note, the onset context on
  the RED handoff, the premise note on by default, "Yaklaşık {n} soru kaldı.", and the signed body-site and
  research consent wording (research stays off until the ethics approval reference is set). English, Arabic
  and Russian translations signed by Vivax Teknoloji on the owner's instruction. The bleeding question's why
  line has owner-approved wording (2026-12-14): "Anlattıklarınız kanama riskini artırabileceği için soruyoruz,
  acil bir durumu kaçırmamak için."
- **Pack revision 13 (owner-approved, 2026-12-13).** Headache: new T2 questions `ha_morning_worse`,
  `ha_vomiting` and `ha_visual`, asked after the progressive/changed-headache questions and protected with
  the other raised-pressure questions once either is yes; `ha_progressive` is T1 in noroloji and
  beyin_cerrahisi; new YELLOW `y_ha_new_pattern_raised_pressure` (a changed headache with any raised-pressure
  answer yes or unknown); DDx weights v0.1.1. Dermatology decision table v0.1.2 has likelihoods for the seven
  skin items, and `skin_wet_work` is required for a hand rash (`p_skin_wet_work_hand`). Every RED script opens
  with "Görevliye haber verildi." (en/ar/ru too). Medicine lexicon v1.0.2: "glukofen"/"glikofen" read as
  Glucophage (new `brand_aliases`, pharmacist line). Body-site lexicon v0.4.0 (draft): "iki elde de",
  "parmak arası". ortopedi: new T2 `joint_swelling` with decision-table likelihoods (v0.1.3). Staff pre-alert:
  an unconfirmed RED-rule red flag told in the story is listed in the staff safety view
  (`story_red_flags_today`, event `story_red_flag_alerted`, API-only) as "Doğrulanmamış kırmızı bayrak
  (hikâyeden): <label>"; the patient sees nothing new and triage waits for the confirmation (P2). Department
  lengths: dermatoloji booth 17 → 20, noroloji complaint static 25 → 26, ortopedi static 19 → 20 and booth
  16 → 17 (`evals/results/2026-12-13-revision-13.json`).
- **Pack revision 12.** `periods_stopped` is optional (T2) unless relevant: required from age 40, in
  kadin_dogum, gastroenteroloji, dahiliye and hematoloji, and with a confirmed abdominal pain. Dermatology's
  new red flag comes before the bleeding screen too (`severe_bleeding` stays T0 in every department, P6). A
  told check (the story's fact asked as "Anlattığınıza göre …") is no longer a new question against the
  question budget. Department lengths (evals `department_lengths`): only dermatoloji changed, plain static
  17 → 20 and booth 13 → 17 questions (`evals/results/2026-12-13-revision-12.json`).

### Fixed
- **Told facts asked again, side information dropped (simulation round 12, rules only).** M1: a story
  amount fills the onset bucket's number item too ("2 aydır" → `onset_months_count` 2, "3 hafta" →
  `onset_weeks_count`, "5 gündür" → `onset_days_count`; a year counts as 12 months), so "Yaklaşık kaç ay
  önce başladı?" is not asked again. New story and reply cues: a new contact before a rash (`skin_new_contact`:
  deterjan, yumuşatıcı, krem, parfüm, küpe, nikel, eldiven …, every option said), thirst or a dry mouth
  (`polydipsia`: "susuyorum", "ağzım kuru", water drunk a lot: "su çok içmek"; "şu an" is never water), and
  high cholesterol said in any reply (`high_cholesterol`: "tansiyon. bi de kolestrol yüksek" to the
  heart-history question). The patient's own plain denial of a cue item that is no red flag ("ateş de yok",
  "başım ağrımıyor", "kilo vermedim") is a told "no", checked at the end like a told "yes"; never a red flag,
  never with a hedge, "şu an", a degree or a question ("ateş ölçtürmedim" is not a no), never over a told
  "yes"; "ates yok dedim" to the combined fever-and-stiff-neck question is a told "no" for `ha_fever` (the
  red flag itself is still asked). M4: a medicine named in a reply to any other question, read with the
  signed lexicon (exact, or `ok` beside a medicine word; never a `check` guess), joins the medicine list as a
  pending told fact: a new event flag `Fact.appends` adds it over an answered free-text list (confirmed, the
  longer list replaces the answer and keeps its evidence; rejected, the answer stands). The replies the reader
  could not read (`earlier_text`) are now read for told facts and their unused words go to the staff residue,
  so "ha aklıma geldi, tansiyon hapının adı belok" is no longer lost on an abstain. Minor: a list's read-back
  and a choice's note have no said-words ("Yani: glifo, coraspin", "boğaz"); the residue of a yes to a
  list-opening question keeps every clause ("şeker var, tansiyon var"). Needs decision-table revision (not
  changed here): `catl` in the beyin_cerrahisi `pain_score` cover cues, `pain_sites` ∋ {sag_diz, sol_diz} →
  `pain_location` = diz, and a cover of `pain_present` by `chest_pain_present` / `headache_present`.
- **Answer reader (simulation round 12, rules-only path).** C1: "kafa tamam", "kafam yerinde" said to the
  drowsy/confused red flag were a yes and a false RED: "tamam" right after an item word now says the item is
  fine (a checked no), and on any red flag a reply with a negation and none of the flag's cues is never a
  yes. C3/M3: "bilmiyorum" with a negated notice or test verb ("dikkat etmedim", "fark etmedim",
  "baktırmadım", "doktora gitmedim hiç") is "unknown", never a no; the never-tested reading covers
  `chronic_illness` and `high_cholesterol`; a hedged no is never kept on a red flag or on an item that guards
  one (`item_vocab.RED_FLAG_GUARDS`: the headache raised-pressure questions and their gates, the periods).
  "evet böyle olmazdı", "hiç böyle değildi", "olmuyordu" answer a "farklı mı" question yes. M2: "yok öyle bir
  şey yok, sıkışıyı sadece" (tearing flag) and "yok, biraz ağrı …" (sudden severe abdomen) are checked noes;
  the Karadeniz "-mayı" negative of "yayıl-" and "vur-" is read as "-mıyor" and "yok, bi yere vurmayı" is
  "Yayılmıyor"; "şimdi yok" plus talk of something else is a checked no to a now item; "boğazım biraz ağrıyo
  hala" is a yes to the now-pain question. M6: "ateş gibi yanıyor" fills no fever item (reader and story
  cues). M7: one attribute of a two-attribute option ("kırmızı" for "Kırmızı ve kabarık") is never taken: the
  reader abstains with the new `partial_option` (API, web and evals enums) and the patient chooses;
  "kurudu, çatladı" names "Kuru ya da çatlak". M12 (reverses r11b m2): "şimdi yok … merdivende altı yedi" to
  the "şu anda" severity offers 0 first, and the said peak is kept with a confirmed 0 (`severity_peak`). The
  normaliser keeps drug-name words ("kardiyo", "forte", "plus") and no longer turns "bastiri"/"suramda" into
  other words.
- **RED path and staff view (simulation round 12).** C2 (verified, already working): a medicine list asked
  as a question and answered in free text ("ventalini kullanıyorum dedim ya, bi de … largopen …") with a
  penicillin allergy already gives the staff-only "Doktor dikkatine: penisilin grubu …" line, before and
  after the end check (the server keeps its own unconfirmed reading of the words); regression tests added.
  M5: an ambiguous fuzzy medicine name ("glukofen") is shown to staff as "Glucobay / Glucophage?
  (doğrulayınız)", never the first suggestion alone. M8: the RED core asks age and sex first; a "yes" to a
  list-opening core question that names lexicon entries ("penisilin var kızım", "aspirin kardiyo, glukofen")
  keeps them as a pending told list (staff see "Hasta anlattı (doğrulanmadı)") and the list question is not
  asked (`red_core_started.skip_told`; older logs replay unchanged, P15); "dedim ya", "kızım", "evladım",
  "saydım ya" never stay in a stored list or make a list entry of their own. M11: the staff RED text names
  every story red flag (weakness and slurred speech) with the patient's own clause and episode ("bu sabah ·
  15 dakika sürdü · geçti"), and with a neurological episode told the onset note reads "… — Hasta: <episode>
  (teyit edin)" instead of "hastaya sorun" (staff only, triage unchanged). C1 (read-back part): the booth's
  yes/no read-back names the item's signed label ("Yani aşırı uyku hâli ya da kafa karışıklığı — Hayır,
  doğru mu?") in all four languages, with the existing template.
- **OpenBao service tokens expired after 72 h (staging, 2026-12-13).** The periodic tokens `openbao-init`
  issues were never renewed: transit failed with 403, every new booth session returned 500, inference
  started without its provider keys, and `/readyz` still said ok. The api now renews its token
  (renew-self at start and every ~12 h, jittered, retried every ~5 min after a failure) and re-reads the
  token file on a 403, so a re-issued token is used without a restart; `exec_with_secrets.py` renews at
  every start; the prod `openbao-unsealer` renews both tokens hourly and re-issues one OpenBao no longer
  accepts. `/readyz` gains an `openbao` check (lookup-self, cached 60 s). New metrics
  `onvizit_api_openbao_token_renewals_total{outcome}` and `onvizit_api_openbao_token_ttl_seconds`, alerts
  `ApiOpenBaoTokenRenewFailing` and `ApiOpenBaoTokenTtlLow`; `check_openbao_policy.py` also checks the
  token self-service paths. Runbook: infra/aws/README.md, "OpenBao service tokens". Logs carry status
  codes only, never a token.
- **Brief and told facts (simulation round 11b).** M3: the complaint taken from the story leaves out openers
  ("nerden başlasam", "ne diyeyim") and someone else's clauses ("onunki", "komşum", "… dedi"), and keeps the
  run of clauses that names a symptom or a body site. M1: new story cues, each pending until checked (P2):
  short breath on exertion ("nefesim daralıyor" with walking/stairs) → `exertional_dyspnea`/`cp_breathless`,
  "gece 3 4 defa kalkıyorum" with urine → `polyuria`, "düşmedim çarpmadım" with a headache → `ha_head_injury`
  no, nausea → `digestive_symptoms`/`cp_nausea`, "zonk" → throbbing; "hiç geçmiyor" is no longer a denial. A
  `pain_sites` site the body-site table fills (head, abdomen, chest) implies the complaint item, and a
  `chronic_illness_list` naming cholesterol implies `high_cholesterol`, as pending implied facts. M4: reply
  words the answer did not use reach the staff brief verbatim under the signed "Hastanın sözleri" label
  (`answer_recorded.residue`); a partial yes to a compound yes/no stays visible to staff. M7: a told medicine
  the reader cannot settle is asked during the questions with the medicine clarification. m1: with
  `ONVIZIT_SITE_ASK=on` a site reply that only maps to "Diğer" shows the site ("Diğer: Sağ diz", draft).
- **Booth fail-safe (simulation round 11).** Every story turn of round 11 raised (a missing body-site file,
  fixed separately) and showed what a failing turn costs. C2: the patient's turn is stored and the
  deterministic red-flag check reads it before any enrichment; each enrichment step (model extraction, site
  localisation, complaint/onset/cue/medicine/age fills, planner) is optional, rolled back to a savepoint on
  failure and logged as `optional_step_failed` by step name and exception type only (no patient words), with
  `onvizit_api_optional_step_failed_total{step}`. A TIA story typed in a failing turn still ends the story on
  its red flag, the red flag is asked first and staff see the possible stroke at once. C1: the question pick
  (hidden differential, decision model, site question, ranker, rank plan, dedupe, late read) is optional too
  and falls back to the static order, so "done" always reaches the first question (also with the AI
  unavailable, with or without AI consent). C3: `GET /summary` answers from the end check on only (`409
  invalid_screen` before), and the staff summary never shows GREEN for a session whose department red flags
  none was asked (YELLOW with `red_flags_not_asked`). M1: an unhandled 500 is `retryable: false`; the booth's
  error toast then offers the existing staff call instead of "Tekrar deneyin". The RED handoff, the
  collected panel and the site question no longer take the state down when they fail.

- **Answer reader: sim round 11b misreads (rules-only path).** A number now belongs to the unit word said with it: "bi iki aydır dedim ya, 6 7 hafta" to the cough-weeks item was 2 weeks and dropped the signed `y_long_cough` (≥ 3); the item's own unit wins, another unit is converted (2 ay → 8 hafta, 36 saat → 1.5 gün) or dropped, and the keyword reader no longer takes a number bound to another unit. A spoken range ("6 7", "8-9 arası", "4 5 ay") offers its upper end first, the value a signed `gte` rule reads, both ends still checked. A reply that starts with an explicit yes ("evet böyle hiç olmamıştı") is never a "no" in either reader (at most it abstains), and a "farklı mı / yeni mi / ilk kez mi" question (read from its wording) takes "hiç olmamıştı", "ilk defa", "daha önce hiç" as yes and "hep böyle" as no. A leading explicit no followed only by other content ("yok, aynı gibi", "bayılmak yok. sadece yorgun", "kusmak yok. biraz mide bulantı bazen", "yok yok, yavaş yavaş", "şimdi sordun, kusmadım dedim", "yok şu an oturunca iyiyim, gece oluyo") is a checked no instead of an episodic abstention; the abstention stays when the item is affirmed for another time ("şimdi yok, merdivende oluyi dedim" to a "now" item), when a relief is denied, or for "yok pek". "kolestrol" and its variants read as "kolesterol" in every tokeniser and in `normalise_tr`, and a reply that says a two-word item label ("kolestrol yüksek") is a checked yes. An inferred severity 0 ("şimdi bir şey yok") now comes after a number the patient said ("merdivende 6 7 olur"). "yok bilmeyrum, öyle bi ağrı değil" is a checked no; "bilmiyorum. yok galiba" stays a checked no and its candidate now carries `hedged=True`; "sezaryen oldum bi kere" is a checked yes to `previous_surgery`. Three tests that encoded the lower-end-first range order or the 0-before-a-said-number order were updated, with eval labels `an-18` and `s9-17` (see `evals/datasets/CHANGES.md`).
- **Story turns no longer crash outside `/app`, and the DDx weights ship in the image.** The body-site table (localisation) was found through a relative `content/lexicon`, so any process not started in `/app` (the simulation server) failed every story turn with a 500; `default_lexicon_dir()` now follows `ONVIZIT_LEXICON_DIR`, then `content/lexicon` beside `ONVIZIT_PACKS_DIR`, then the checkout, never the working directory. `content/ddx` was never copied into the API image, so the revision-11 hidden differential stayed off in production behind `ddx_weights_unavailable`; the Dockerfile now copies it and `test_image_content.py` requires `lexicon` and `ddx`. Found by sim round 11 (all 8 sessions stuck at turn 0).
- **CI reported Python test failures as passes.** `scripts/ci/coverage_gates.sh` calls `run_one "$k" || …`,
  and bash turns errexit off inside a function called that way, so a failing pytest run (and the triage
  coverage report) never failed the job: each step now returns its own failure. The `python` job also
  gets a Postgres 16 service and `ONVIZIT_TEST_PG`, so the api suite runs in CI (before, 424 of its
  tests errored at setup and the job still passed). Found while merging sim r10 fixes: the one hidden
  failures on main: `test_every_choice_item_reads_back_each_option` assumed the read-back repeats each
  option's text; the signed story brief words some answers in a sentence of its own, so the test now
  checks that every option gives a read-back of its own, never the one of the item left out; and
  `test_m2_the_denied_premise_is_kept_with_the_re_ask` looked for any "belirtti", which the story brief's
  own sentences now say, so it checks for the premise note itself.

### Added

- **Ops panel: GPU schedule, ElevenLabs usage, API keys and persistent stats with reset.**
  - **GPU schedule.** A weekly keep-warm schedule (Europe/Istanbul), an idle-shutdown setting and a daily cost
    cap that forces shutdown. These are four-eyes actions (`gpu.policy`) and audited, and the estimated cost
    is shown before approval, using the observed hourly price. The existing GPU controller enforces the
    schedule by polling `GET /internal/gpu/policy`. The default stays on demand with no schedule.
  - **"Şimdi başlat" / "Şimdi kapat".** One ops admin may do these alone (owner decision 2026-12-14), through
    `POST /internal/ops/gpu/{start,stop}`. Each is audited with who, when and the estimated cost (hourly price,
    today's spend, cap). A start is refused with `daily_cost_cap_reached` once today's spend reaches the cap,
    and the controller checks the cap again before launching. Tests:
    `test_gpu_start_stop_single_admin_audited_and_capped`, `test_gpu_start_stop_by_one_admin_audited_in_the_api`,
    `test_gpu_start_refused_at_the_daily_cost_cap`,
    `test_single_admin_start_is_refused_once_the_cost_cap_is_reached`, vitest "A8 GPU start by one admin".
  - **GPU ledger.** GPU hours and cost are recorded in Postgres (`gpu_usage`, idempotent by report id from a
    controller outbox).
  - **"Ses (ElevenLabs)" card.** Shows character usage against the limit, the reset date and the tier, read
    server-side from the read-only subscription endpoint. Also shows our own characters and clips per day.
  - **"API ayarları" screen.** Sets or rotates the ElevenLabs, LLM, Lambda and GlitchTip keys. Write-only,
    four-eyes, audited with a fingerprint only, and stored only in OpenBao. inference re-reads keys with a
    60 s cache, so no redeploy is needed.
  - **Stats reset.** "İstatistikleri sıfırla" per group (models, GPU, voice, funnel) records an append-only
    baseline (time and who) and never deletes raw events or the audit log. Each card shows "Son sıfırlama".
  - **Migration.** `0006` adds `model_line`, `usage_event`, `gpu_usage`, `gpu_policy`, `gpu_command` and
    `stats_reset`.
  - **Tests.** `tests/test_ops_control.py` (api), `tests/test_ops_sync.py` and the new GPU controller tests
    (inference), the metrics tests for the new endpoints, and the ops-web vitest blocks "A8 GPU schedule",
    "A7 Ses (ElevenLabs)", "A10 API ayarları" and "GPU keep-warm plan".

- Revision 12 clips: 38 Turkish clips rendered (Derya, eleven_v4, seed 20260101) for the new dermatology items, the sided pain-site options and the new clarify template; `content/clips/manifest.json` covers every revision-12 text (P11).

- **Pack revision 12 (owner decisions 2026-12-13 on sim review r11b C3, M6, m1, m3, m4; signed by the
  clinician and Vivax Teknoloji, roles only, see `content/packs/SIGNOFF.md`).** New pack DSL field
  `protected` (`{id, items, when}`, any pack): while `when` holds on confirmed answers its items are required
  and never cut by the question budget, the time cap, fatigue or an adaptive stop (P2, P8). Headache: the
  raised-pressure questions (`ha_wakes_from_sleep`, `ha_positional`, `ha_valsalva`) are protected once a
  progressive or changed headache is confirmed and are T1 in noroloji and beyin_cerrahisi; the DDx headache set
  is also written for beyin_cerrahisi (weights unchanged). Dermatology: red flag `rash_fever_widespread`
  (RED, unknown answer YELLOW) and optional skin items `skin_sites`, `skin_appearance`, `skin_spreading`,
  `skin_itch`, `skin_new_contact`, `skin_wet_work`, `atopy_history` (site, appearance and contact protected from
  the adaptive stop); a told itch fills `skin_itch` and a told rash site fills `skin_sites`. `pain_sites` has
  shoulder, hand or wrist, hip and knee by side, and the body-site lexicon fills them with the side (no longer
  "Diğer"). English, Arabic and Russian translations signed. 38 new Turkish clip texts (1,097 characters)
  await the clip build.

- Revision 11 clips: 128 Turkish clips rendered (Derya, eleven_v4, seed 20260101), including the three correction phrases; `content/clips/manifest.json` now covers every revision-11 text (P11).
- **Pack revision 11: deeper, complaint-led questions with a hidden differential (owner decision
  2026-12-12).** The ddx-depth proposal is signed (clinician, pharmacist and Vivax Teknoloji, roles only,
  on the clinical owner's explicit instruction) and live: new complaint packs `ddx_chest_pain`,
  `ddx_headache`, `ddx_abdominal_pain` and `ddx_obgyn` with their red flags, RED/YELLOW rules and scripts;
  the examination-page core items in `common`; decision-table rows; and the DDx weights in
  `content/ddx/weights.yaml`. The DDx scorer (`ONVIZIT_DDX_SCORER`, default on) keeps a hidden
  differential from the confirmed answers and, after red flags, picks the next targeted question from the
  signed question bank across tiers. It never proposes a differential: nothing of it is shown to the
  patient or staff, returned by the API, logged or measured; `question_presented` records only
  `chosen_by: "ddx"` with the model and the weights' sha256. The complaint sets follow the told complaint
  into every adult department ("başım çatlıyor" in beyin cerrahisi opens the headache questions); the
  bladder/bowel red flag in beyin cerrahisi and ortopedi is asked only with back or leg pain. The core is
  shorter (pain frequency/qualities and other generic items optional); translations en/ar/ru signed by
  Vivax Teknoloji. New patient texts need voice clips (see SIGNOFF.md revision 11).

- **Pack revision 11, "shorten the core" (owner decision 2026-12-12).** Every department is at or
  below its revision 10 length with an empty story (kadin_dogum only by its 4 new pregnancy red flags) and
  every complaint case is at most 25 questions. A signed question budget per department pack
  (`budget.max_questions_plain` 20, `budget.max_questions_complaint` 25) covers every chooser (static order,
  planner, ranker, decision model, DDx); red flags, RED-rule inputs, T0/T1 and the told-fact check are
  exempt. Examination-page items are never asked and are listed for staff as "Doktor tamamlar" (new DSL
  field `doctor_completes`, staff handoff `doctor_completes`): fall risk, height, weight, blood groups,
  family history, smoking outside kardiyoloji, gogus_hastaliklari and kalp_damar_cerrahisi, and obstetric
  details (a value the patient volunteers is still kept and confirmed at the end check). The complaint
  discriminators are optional (T2). The DDx scorer stops the optional questions
  once its differential is separated (`stop_margin`, `stop_min_answers` in `content/ddx/weights.yaml`;
  `finish_early_requested` reason `ddx`), asks a follow-up an answer opened before its discriminators, and,
  with `ONVIZIT_DDX_TOLD_CHECKS=on` (default off, so lean confirm's inline checks stay red-flag only), may
  check a told fact it needs at once (`told_check_requested`; counted only once confirmed, P2).
- **The differential is never stored (owner rule).** `question_presented.decision_trace` keeps only
  `{model, table}` (no hypotheses, posteriors or gains); the ranker plan keeps `{source, plan_seq}`; the
  live ranker's reasoning is no longer stored. `test_ddx_hidden.py` covers the decision-model and plan path.

- **Brand and product names in the allergen lexicon (v1.1.0, draft).** `content/lexicon/allergens_tr.yaml`
  reads the names patients say instead of the category: softeners (Yumoş, Vernel, Softlan), laundry
  detergents (Omo, Ariel, Persil, Alo, Bingo, ABC, Tursil), bleach (Ace, Domestos), dish detergents (Fairy,
  Pril), dishwasher products (Finish, new entry), soaps, shampoos, deodorants and colognes, Nivea, hair dyes
  (Koleston, Palette, Igora, Majirel → Saç boyası (PPD)), Nutella (new entry, fındık and süt), milk products
  and fish names. Display stays the category with the patient's word ("Yumuşatıcı (yumos)"); brand names are
  aliases for matching only, never advice. The owner's request is recorded in `content/packs/SIGNOFF.md`; the
  pharmacist's sign-off of 1.1.0 is not recorded yet (status `draft`, which reads the same). The lexicon
  version in answer events now ends in `+allergens_tr@1.1.0`. Eval cases `s10a-01`–`s10a-20` with a new
  `as_told` field (the parts kept as typed, `as_told_accuracy`).
- **Body-site localisation (live bug: "ağrım var", "kızarıklık var", "şişlik var", "uyuşma var" were never
  localised, or a site was assumed).** New draft body-site table `content/lexicon/body_sites_tr.yaml`
  (colloquial, regional and vulgar forms; the vulgar ones are code-only and never shown), read by
  `onvizit_protocols.body_sites`. A generic symptom word never fills a site item or a site told fact; a
  site named in the same sentence, a later turn or the free remainder of any reply attaches to the pending
  symptom as a pending told fact (P2); pain carries across clauses and turns to the next site word; the side
  is kept; a told site with no pack option is filled as "Diğer" with a neutral label ("Makat bölgesi"),
  and staff see a quote of the patient's site words (or the label, never a vulgar word). "ağrım var" is a
  told pain; `pain_sites` and `pain_location` are one concept (one answered covers the other,
  `item_covered` rule `code:site_concept`). When pain is told and no site is known, the ranker asks the
  pain site first after any red flag (`chosen_by: site_pending`). "belim değil karnım dedim" moves the
  told site (`premise_denied`, `Fact.replaces`). "dedim ya gotum agriyo diye basta" to another question
  is a restatement: never an answer, never "Sizi tam anlayamadım", the same question again. The
  inference guard drops LLM site facts the patient's words do not name (`site_not_named`).
- **Gated "Nerede?" question (`ONVIZIT_SITE_ASK`, default off; draft text, not signed).** A body-map
  question and drill-downs for a told symptom with no site (`POST /sessions/{id}/site`, `site_ask` in the
  state), the neutral label next to a pending site, and the restatement acknowledgement "Evet, {said}
  olduğunu not almıştım." New `siteAsk` strings in tr/en/ar/ru (draft). Pack changes the panel proposed
  are written up in `docs/proposals/localisation-pack-changes.md` for after pack revision 11.
- Eval set `localise_tr.yaml` (`loc-01`–`loc-16`).
- **Research: "read this short passage aloud" (owner decision "Yes, add it").** On the research screen a second,
  unticked line (only with the research consent; its own text hash, ledger scope `research_passage`, migration
  0005) adds an optional step before the withdrawal code: a fixed, original, everyday passage of about 30 s
  (one per language, id `everyday-1`, version `1-draft`) in large type, highlighted line by line as a pace
  guide (the existing `ReadAlongText`, now in `src/components`), with Start, Stop, Re-record, Send and Skip
  (always allowed; changes nothing in care). `POST /sessions/{id}/research/passage` (multipart, the withdrawal
  code just shown finds the record; refused while research is unavailable, without both consents, or twice)
  voice-converts the take in the background like the intake audio and stores
  `research/{research_id}/passage/audio.mp3` with `passage.json` (`kind: "passage"`, passage id and version,
  language, date only); raw audio is never stored, the session is never linked, and the withdrawal code
  deletes it. The research row is now written with the answer and filled by the job (a failed build removes
  it). Metric `onvizit_api_research_passages_total`. DRAFT, not signed: the passage texts and the new consent
  line in tr/en/ar/ru await the owner's sign-off with the research consent wording. Research stays off
  (compose, k8s and Unleash unchanged).
- **Read-along on the readback's "Dinle" (live request).** While the booth reads the brief aloud, the sentence
  being read is highlighted (`aria-current="true"`, `.pw-readalong--current`, Mark/MarkText under forced
  colours) and kept in view (`scrollIntoView` `block: nearest`; a jump instead of a glide under reduced
  motion). `POST /tts` returns no timings, so each sentence gets a share of the clip's duration by its spoken
  length (digits count extra, a pause per full stop), followed on `timeupdate`. The highlight ends on
  "Durdur", at the end of the clip and when recording starts. The text itself is unchanged.
- **RED handoff detail and staff priority (sim review r10 M4, m9, M3).** Each story red-flag row of the
  staff handoff (`red.staff_handoff`, `GET /staff-summary`) now carries the patient's own clause behind it
  (`quote_tr`, "Hastanın kendi sözleri"), the episode's time, duration and course from that sentence and the
  time-only sentences after it (`episode_tr`, "bu sabah · 15 dakika sürdü · geçti") and the side with its
  body part (`side_tr`, "sağ elim"), read deterministically from the span the story reader recorded
  (`onvizit_protocols.red_detail`); staff only, never in the patient's views, never triage. `red.staff_text_tr`
  is now built from the fired rule's items, that clause and the rule's staff note instead of copying the
  patient's script. A possible stroke told or alerted in the story (one-sided weakness, speech, vision loss)
  is a `priority: "high"` staff row at once, before the patient confirms it; the patient's triage still
  follows the answer (P2).
- **Premise note for a re-asked red flag, draft for sign-off (sim review r10 M2,
  `ONVIZIT_PREMISE_NOTE`, off).** A red flag asked again after the patient denied its premise keeps the
  denied premise in its `answer_recorded` event (`premise_denied`, P15). With the flag on, its answer reads
  "Hayır (hasta bel ağrısı olmadığını belirtti)" on the Turkish summary and the staff summary.
- **Fewer approval taps (owner: "too many steps and clicking for approving").** Typical sessions, approval
  taps (inline told checks, list confirm chips, end check, summary, read-back "Evet, doğru", attestation
  checkboxes, sign button): kardiyoloji 8 → 4, ortopedi 7 → 3, dermatoloji 8 → 3 (all taps 44 → 40,
  42 → 38, 25 → 20). Told facts were already checked once, together, at the end, except where they feed a red
  flag (inline, kept); a new real-engine test holds that. Every build: only the latest answer shows "Düzelt"
  at rest, older ones on hover or keyboard focus, and a tap on any answer reopens it; end-check rows are
  shown pre-ticked. Behind `ONVIZIT_LEAN_CONFIRM` (patient-web, default off): exact, sure lexicon hits of a
  medicine or an allergy are shown already accepted in the list step (still with "Düzelt", kept with the one
  "Tamam, devam"; never conditions, dialect words or uncertain matches); an exact medicine goes straight to
  "Ne için kullanıyorsunuz?" without an "Evet" first; the read-back drops the separate "Evet, doğru" and the
  three checkboxes for one "Onaylıyorum ve imzalıyorum" under the full text and the three statements it makes
  (all three attestations sent, as before; "Düzeltmek istiyorum" kept). New draft strings, not signed:
  `readback.leanAttestIntro`, `readback.leanSign`, `readback.leanBody` in tr/en/ar/ru.
- **Story brief: the read-back reads like a doctor's history note (owner request, 2026-12-12).** The brief
  the patient reads, hears through "Dinle" and signs is now an anamnez in the second person ("3 gün önce
  başladı. Şikâyetinizin şiddetini 10 üzerinden 6 olarak verdiniz. … Durmayan kanama ve kendine zarar
  verme düşüncesi olmadığını belirttiniz. Düzenli olarak şu ilaçları kullanıyorsunuz: …") instead of
  "<label>: <value>." lines. Fixed sentence templates (`onvizit_protocols.story`) filled only with confirmed
  answers, signed pack text and the patient's own words; no model writes it, and the same answers give the
  same text and document hash. Order: complaint (onset, severity, site, character), accompanying symptoms,
  pertinent negatives grouped in one sentence (only questions asked and answered "Hayır", P9), "bilmiyorum"
  answers, past history, medicines, allergies, family, social, other; every answered item appears
  (a test walks every item of every pack in all four languages). Child packs say "çocuğunuz". The staff
  summary gets the same story in the third person (`story_text_tr`, "Hasta … tarif ediyor"), with told facts
  last, marked "doğrulanmadı"; the patient's brief never carries one. Templates in tr/en/ar/ru signed
  (clinician; recorded by Vivax Teknoloji on the clinical owner's instruction, `content/phrases/SIGNOFF.md`).
  The spoken form still spells every number (P12). Eval set `story_brief.yaml` (noroloji, kardiyoloji,
  dahiliye; before/after). Medicines read from the structured list entries, never the display text:
  the name the patient confirmed, corrected, typed or picked (otherwise their own words), then in brackets
  what the medicine clarification recorded and the patient's own words ("Metpamid (mide için)", "Beloc
  (sabah bir tane)", "Glifor (şeker için; günde 2; endokrinoloji yazdı)"). Sex, smoking (with years and
  cigarettes a day), chest-pain trigger and character, highest fever and its duration, painkiller days and
  the obstetric numbers read as story sentences instead of "<label>: <value>.".
- **Medicine clarification (`ONVIZIT_MED_CLARIFY`).** A medicine the lexicon does not hit exactly and
  unambiguously (misspelt, partial, a class word, a described pill) is offered as up to 4 lexicon names
  to tap ("Bunu mu kastettiniz?", "Hiçbiri", "Bilmiyorum"), then checked and narrowed with short
  tappable questions (what it is for, who prescribed it, times a day, time and food, dose, look,
  how long), at most 5 taps, skipping what the patient already said. A pick is stored as the lexicon
  name with the patient's word ("Glifor (glif)"); a pick that does not fit the answers (use,
  department, times, form; `content/lexicon/medicine_checks_tr.yaml`) is never confirmed and reaches
  staff as unconfirmed with a "doğrulayınız" note; an unidentified medicine keeps every detail for staff
  ("Tanımlanamayan ilaç: “beyaz küçük hap” — tansiyon için, ..."). Unconfirmed entries never reach
  triage (P2); the server recomputes every step from the taps (P15). Staff-only "Doktor dikkatine"
  lines flag a medicine against a told drug-allergy group or chronic condition. New `medClarify` UI
  strings in tr/en/ar/ru; eval set `medicine_clarify_tr.yaml` (`mc-01`–`mc-15`).
- **Allergen lexicon (live bug: "pamador" to "Neye alerjiniz var?" was stored as typed).** New signed
  `content/lexicon/allergens_tr.yaml` (87 allergens: foods, environment, contact and household products, drug
  classes, other; regional and colloquial aliases such as "pamador"/"pomidor"/"frenk" → Domates), signed by the
  pharmacist as the other lexicons ("Sign as before", `content/packs/SIGNOFF.md`). The allergy list reads it
  with the medicine lexicon: "pamador" is Domates and staff, the panel and the chip show "Domates (pamador)";
  the staff view gives each allergy its category ("besin", "çevresel", "temas / ev ürünü", "ilaç"); drug
  allergies keep the medicine path; an unknown word stays as typed. The lexicon version in answer events now
  ends in `+allergens_tr@1.0.0`.
- **Allergy recall chips.** In dermatology, chest diseases and ENT the allergy list question offers
  tap-to-add chips of exposures people often forget (detergent, softener, perfume, cosmetics, hair dye,
  nickel, latex, plaster, house dust, pollen, peanuts, penicillin, painkillers); a tap only adds the words to
  the patient's answer. Signed text in tr/en/ar/ru.
- **Told allergies.** An exposure linked to a reaction in the story or any reply ("yeni deterjan kullanınca
  kaşınıyorum", "nikel küpe takınca kızarıyor") is a told allergy (pending, checked by the patient; P2), and
  such a clause is no longer read as a medicine taken.
- **RED core questions while staff come (owner instruction, 2026-12-12).** When triage turns RED, staff
  are alerted at once, exactly as before (same request, before anything else). The patient then answers a
  short core set (allergies and list, regular medicines and list, chronic conditions and list, age, sex,
  pregnancy where applicable; at most 6 answers, already answered items skipped, told facts confirmed
  quickly) under a calm banner "Görevli geliyor, bu arada birkaç kısa soru" with a stop button. The booth
  goes to the RED screen when the core is done, the patient stops, staff take over, or 2 minutes pass.
  Triage stays RED. New screen `red_core`, engine events `red_core_started`/`red_core_ended`,
  `POST /sessions/{id}/red/core/stop`, `ONVIZIT_RED_CORE_TIME_CAP_S`, staff handoff `core`/`core_status`,
  metric `onvizit_api_red_core_total`. No pack or decision table changed. New UI strings in tr/en/ar/ru and
  Turkish staff labels need review.
- **"Dinle" on the signing screen.** The booth reads the summary aloud to every patient before signing,
  typed sessions included (TTS in the session language). Nothing is recorded, so no extra consent is
  needed; it stops on "Durdur", when the patient starts their own recorded read-back, or on leaving. If
  the audio cannot play, a quiet line says the text can be read instead. New UI strings in tr/en/ar/ru
  (wording needs the usual review).

### Fixed
- **Sim review round 10: answer reading and story facts.**
  - C1: "pamador"/"pamidor" was read as a negated verb, so the allergy answer became "no". The negated-verb
    reader now needs real verb endings, and exact allergen and medicine names are exempt. The same bug
    made "kırmızı kan" a denial of blood and "tamamdır" a no. An allergy reply that links an exact allergen
    to a reaction is a checked yes. A yes to the allergy question tells `allergy_list` (pending, P2).
  - M6: "yok şimdi yok, merdivende oluyor sadece" to `cp_rest_20min` is a checked no. So is "yok, sadece X"
    (another symptom) to a non-red-flag item. A "now" denial of a red flag still abstains.
  - M7: Karadeniz "-yirum"/"-iyi" ("terleyirum", "terleyi") are normalised, and `cp_cold_sweat` knows
    "terl-". Interpret reads a "dedim ya …" abstention against the story and earlier replies. When a word
    names only this item there, it returns the signed told-check text (`told_check`, "Anlattığınıza göre:
    …: Evet. Doğru mu?") and one candidate. The booth shows the told-check instead of the same question,
    and the answer is taken only on "Evet, doğru".
  - M8: the story reader picks up a known illness ("astımım var": chronic illness yes plus its list),
    thirst ("çok su içmek") and the kilos lost.
  - M9: fillers (yani, işte, şey, falan, hani) never match an option. The 4-letter prefix match needs a
    word of 5 letters or more.
  - M10: a vocative (kızım, yavrum, oğlum, evladım, canım, hocam) at the edges of a story turn is never the
    complaint outside pediatrics.
  - M11: a number before a counting word ("5 gündür", "3 kere") is never a pain or severity score, in the
    reader or as model-lane support.
  - m3: implied facts show the evidence kind `implied`.
  - m4: "said before" and frustration phrases ("az önce söyledim ya", "kaç kere diyeceğim") are dropped
    from free-text values.
  - m5: "bi aydır … 2 gündür" is two starts: the first is taken, checked, and the two are never summed to
    32 days.
  - m7: months to a weeks item are 4 weeks each ("bi ay oldu galiba" is 4, checked).
  - Eval cases: `r10-21`–`r10-38` (answers), r10-m01–m03 (allergy list), r10-n01–n02 (normalise).
- **Nothing the patient says is dropped (live bug: "yumos" to "Neye alerjiniz var?").** The summary and
  read-back kept "Alerjiler: yumos", but the staff handoff did not: its `lists` came only from lexicon
  entries, the allergen lexicon read none, and the handoff has no other allergy row. Now every answered list
  or free-text item (allergies, medicines, chronic conditions, surgeries) has its handoff row: the lexicon's
  name where it matched, and every part no entry names in the patient's words as typed (decision `as_told`,
  "hastanın sözleri (sözlükte yok)"; `medicines.unmatched_parts`; denied, someone else's, "bilmiyorum" and
  filler parts left out). The words of an "other" choice ("Diğer", "Başka bir hastalık") go with the answer as
  a note and read in the summary, the read-back and the staff view ("Diğer (karıncalanır gibi)"). A story
  read-back that leaves out any of these words (a list or free-text answer the lexicon does not know, the
  words of an "other" choice) is replaced by the row read-back, which carries every word
  (metric `onvizit_api_readback_dropped_words`). One allergen named by two of its words keeps both ("Çamaşır
  deterjanı (omo, ariel)").
- **Allergen names with a comma.** "Kozmetik (krem, makyaj)" and "Katkı maddesi (koruyucu, renklendirici)"
  were cut at the comma by the YAML flow mapping; quoted now, and the loader refuses a stray key.
- **The research question never appeared after signing (live bug).** The real engine routes to
  `screen = research` only for a consent that carries the research wish, but the booth dropped the consent
  screen's research tick and the api accepted no such field, so every session went from the signature
  straight to done (the engine test double always showed research, hiding it). `POST /consent` now takes
  `research_interest` (optional, default false): a wish, not a consent, so nothing enters the ledger; while
  research is available it makes the research screen follow the signature, where the research consent is
  asked with its own text and withdrawal code as before. Research stays off unless a deployment sets
  `ONVIZIT_RESEARCH_ENABLED=true` and `ONVIZIT_ETHICS_APPROVAL_REF` (unchanged: off until ethics approval).
- **Penicillin allergy plus Largopen gave no staff flag (sim review r10 C3).** A told medicine, allergy or
  condition list confirmed or edited at the end check, a summary edit and a correction are now read with the
  same lexicon as an answer (`entries_ref` on `fact_decided` and `summary_edited`; an edit may carry
  `entries` as on `POST /answers`), so staff get the structured list and the "Doktor dikkatine: penisilin
  grubu …" line, marked "(doğrulanmadı)" when only the server's reading backs it. Before, a confirmed told list
  dropped out of the checks entirely. Staff only, never the patient's views. The allergen code `amoxicillin`
  already resolves to "amoksisilin" through the allergen lexicon; no lexicon change.
- **The booth takes a correction instead of insisting (live booth).** "Bel ağrınızla birlikte idrarınızı ya
  da dışkınızı tutmakta yeni bir sorun başladı mı?" answered "basim agriyo dedim belim degil" no longer gets
  "Sizi tam anlayamadım" and the same question. The rules read a denial of what the question presupposes
  (the body part in "<part> ağrınızla birlikte …", or pain itself in "Ağrıyan yer …") or a restated
  complaint as the new intent `premise_denied`. The booth apologises ("Haklısınız, kusura bakmayın.") and
  says what it noted. The denied symptom and the restated complaint become told facts checked at the end
  (P2). The question is passed over as not applicable (`answer_recorded.not_applicable`), never as a "no"
  (P9). A red flag is passed over only when the denied symptom is what opens it (P6); otherwise it is
  asked again with "Yine de güvenliğiniz için bu soruyu yanıtlamanızı rica ediyorum." A real answer
  ("evet belim ağrıyor ve idrarımı tutamıyorum", "yok dedim ya") is read as before. There are four new
  booth phrases (`correction_*`) in tr/en/ar/ru: signed off on 2026-12-12 by Vivax Teknoloji on the clinical owner's instruction (`content/phrases/SIGNOFF.md`); the three spoken as clips keep the Turkish clip marker until the next render batch.
  `POST /answers` takes `premise: true`, and interpret returns `premise`.
- **No more minutes on the story screen while the AI warms (sim review round 9: C4).** A GPU whose ready
  estimate is beyond `ONVIZIT_AI_MAX_WAIT_S` never starts a wait (`ai_wait_ended` reason `eta_over_max`,
  metric outcome `eta_over_max`); the rules read the story at once and the model reads it once the GPU is
  ready. Every state poll checks the maximum, and turns told after the wait with the GPU still warming
  are read by the rules without a lane call.
- **Story and reply facts read more carefully (sim review round 9: M5, M7, M9, M10, m1, m5, m6).** A
  reply's own number ("6 kilo" for the weight lost) is never the body weight, and an adult weight under
  25 kg is never taken as told. As-needed and one-off medicines are told apart from regular use; an
  occasional one is kept for staff ("Ara sıra: ağrı kesici"), "ateş düşürücü verdim" is an antipyretic
  given, and an antidiabetic or insulin implies diabetes (pending). New story cues: ear pulling, cough,
  "N yıldır sigara", chest-pain minutes, "şekerim var". Told facts may plan composite modules (planning
  only, P2). A told vomiting of the last days is "Kusma" among the digestive complaints. The progress
  counter no longer jumps backwards; the complaint is shown in standard written form; the onset keeps its
  amount ("3 hafta"); "neredeyse her gün" is about 25 days; "bu tümör mü" is kept as a concern; a red-flag
  alert told in the story shows as told, not "Sorulmadı".
- **Reply reader safety (sim review round 9: C1, C2, C3, M2, M3, M4, M6, M8).** A symptom-negative verb
  with a typo ("tuttamadı", "tuamadı") is the symptom, never a "no" on one-sided weakness; a red flag the
  story already told "yes" is read "no" only from an explicit no word ("yok", "hayır", "olmadı"), else the
  reader abstains and the clarify text is shown. A no followed by reassurance ("yok ama uyanıyor", "yok
  sadece normal görüyorum") is a checked no, never a yes (the false RED of round 9), and a red-flag reply
  that starts with a no is never a yes from the item named after "ama/sadece" without one of the flag's
  cues. A no followed by "ama" about plainly another complaint ("hayır. ama ağız çok kurumak") is a checked
  no; "olmayi/olmayu/olmuyi" are negations; relief with rest ("durunca geçiyor", "bir iki dakkada geciyi")
  is a no to `cp_breathless_rest` and `cp_rest_20min`. A dialect reply that gives nothing as typed is read
  again in standard spelling ("daralayi"), and a hedge on a guessed cause ("sigaradandır herhalde") no
  longer turns the symptom into "Bilmiyorum". The severity said for now comes first: "bir şey" is not 1,
  "şimdi … yok" is 0, "tuttuğu zaman" is a peak and "now" stops at "ama". An exact option blocks a fuzzy
  one ("otururken" is never also "yürürken"), "olmuyor" negates an option, an option the patient says was
  asked ("kusma sordun ya") is no answer, and "Hiçbiri" with another option is never offered and is
  invalid in the engine. "adını bilmiyorum" beside a medicine is a yes, not "Bilmiyorum"; "içiyordum
  eskiden ama bıraktım" is no current medicine (round-8 open bug). An end-check edit never adds an option
  from a kin word ("annemde migren var" is no early heart disease; it needs clarification), and a
  relative's illness no option names is "Başka bir hastalık".
- **The voice no longer reads out "Not aldım: …" receipts.** After a story turn ("Not aldım: Ana
  şikâyet.") or a reply that also answered other items ("Cevabınızdan not aldım: …"), the receipt is still
  shown in the chat but is not spoken, live or on replay; the voice goes straight to the next question.
- **"Ana şikâyet hakkında birkaç şey daha soracağım." is said once per session.** The topic lead-in came
  back every time a topic's follow-ups resumed after other questions; now each topic gets it the first
  time only.
- **0–10 scale end words fit the card.** "Hiç yok" wrapped under the 0 key and "Dayanılmaz" ran past the
  card's edge; the end words now stay on one line and lean inward from their keys (RTL too).
- **Rules-only story path misses (sim review round 8: F1 code part, F7 code part, F8, F9, F10, F13 code
  part, F14).** The GPU warmed all round, so stories were read by the rules alone. `narrative_fill` now
  tells exertional chest pain eased by rest (`cp_trigger` exertion, `cp_relief_rest` yes; "durunca
  geciyi"), the headache details (`aura_present` and `aura_minutes`, `headache_features` nausea/light/
  throbbing, `headache_frequency`, `headache_side`, `analgesic_days_month` 30 for "her gün ağrı kesici"), a
  parent's or sibling's illness (`family_history` diabetes/other) and a child's highest fever, only with
  the packs' own option codes. The onset is the complaint clause's ("3 gündür ateşi var … kulağını
  çekiştiriyor dün akşamdan beri" → 3 days); a history clause ("40 yıldır sigara") or a sub-event ("bu
  sabah kolum uyuştu") says no start, and a later turn that disagrees keeps the first amount in the told
  display (never recorded, A4a). A question-phase reply is read by the same rules and the medicine reader
  whether or not the model read it ("ama baba şeker hasta" → family history, "kilo gitmek" → weight loss),
  and "şu an 3 ama ağrı tutunca 8 9" records the worst severity 9 with the severity answer (the signed
  derived-items path). New code-side derivations (`told_derivations`, written by the API as pending
  implied facts): a headache implies pain now, "Bel" (neck, a foot) in the pain sites the pain location
  (implied, not waived, so the back-pain module still opens), a measured fever of 38 °C or more a child's
  fever, "no long-term illness" no diabetes and no high blood pressure (never beside a told "yes"), a told
  high blood pressure a long-term illness and its signed label in the illness list. The complaint keeps
  only the first complaint clause(s): history, smoking, medicines, a relative's illness and fears are left
  out; a later turn of history alone adds nothing; fears go to the staff concerns line. Every fill is a
  pending told fact (needs_check) checked at the end (P2), in the log (P15); free text is vaulted.
- **Simulation round 8: summary and staff handoff** (sim review r8). F2: a fact the patient told but never
  confirmed is no longer "Sorulmadı" on the patient summary; it is `told_unconfirmed` with "Anlattınız, kontrol
  edilmedi: <value>" (never in the read-back, no evidence, not an answer). On a RED (no end check) the second red
  flag and the told history now show. The staff handoff adds `story_red_flags`, every story red-flag "yes" as its
  own row (the RED screen lists them under "Hikâyede söylenen acil belirti"). F3: on a RED the bleeding-risk
  staff line also reads the told medicine text (aspirin, anticoagulants, NSAIDs, the class word "ağrı kesici"),
  still marked "doğrulanmadı". F11: a free-text medicine list is interpreted as one joined value plus its
  entries, never as alternatives. F15: the read-back no longer repeats the onset unit/amount next to "3 gün
  önce" and folds `pain_location` into the `pain_sites` line (display only; red-flag lines untouched). F16: an
  end-check edit result reads as the summary does ("3 gün önce", `applied`). F17: a number said as a bound
  ("20 günden fazla") is `needs_check` and its words are kept with the answer as a note (`answer_recorded.note`).
  F19 (code part): neurological red-flag handoff rows carry the patient's sentences with their time words
  (`said_tr`). Sessions without told facts keep their summary and document hash.
- **Sim review round 8: clear answers the reader rejected (F4), an invented last dose (F5), a false red flag
  (F6).** The reply reader shortens stretched letters ("evettt", "yokkk"; also `normalise_tr`), reads the item
  said to be fine ("hayır. kafa iyi", "nefes normal", "kafa karışık yok. sadece yorgun") as a checked no and an
  explicit "hayır" beside "iyi/iyiyim" as a past-event denial ("hayır, şimdi yok" still abstains, R2-M6),
  reads a bare no to a "… var mı?" multi-choice with a "Hiçbiri" option as that option (checked), keeps an
  answer said with "ne alakası var" on single- and multi-choice items, reads a bare medicine or class phrase
  ("tansiyon hapi", up to four words, no negation) to the regular-use question as a checked yes with the class
  entry offered for confirmation (P2), and "bilmiyorum. hiç ölçmek yok" as a checked unknown. As-needed use
  ("ateş çıkınca", "gerektikçe", "ağrıyınca … içiyorum") is never regular use, in the reader and in the
  extraction guards (`as_needed_not_regular`). A `*_ago` number needs "önce/oldu/verdim/içtim" near it and
  is dropped beside "sonra" or "saatte bir" (`ago_unanchored`: "4-5 saat sonra yine çıkıyo" is no last
  dose). A `drowsy_confused` "yes" needs a real cue ("uykulu", "uyukluyor", "uyandıramıyoruz", "kafam
  karışık", "şaşkın", "ne yaptığını bilmiyor"; `item_vocab.YES_CUES`, a code guard, no decision-table edit):
  the extraction guard drops it (`cue_missing`) and the booth drops such a fact before the turn's
  `facts_extracted` (P15), so the story closes on a red flag only from facts that survived (P6 kept).

### Changed
- **No model-written text in the signed brief (owner rule: the LLM never writes patient-facing text).** The
  API no longer asks the inference service for a summary (`/internal/summarise`, `booth_service._readback_text`
  and `InferenceClient.summarise` removed): the read-back is always the deterministic story brief, or, from an
  engine without one, the deterministic read-back of the answered rows. A test holds that no model text can
  reach the read-back.
- **Pack revision 10: round-8 review items F1, F7, F10, F12, F18, F19** (content/packs/SIGNOFF.md; signed by
  `Vivax Teknoloji` on 2026-12-12 on the clinical owner's instruction). F1: `r_cp_breathless` is RED only with
  rest pain over 20 minutes, pain now or a crescendo pattern; new T0 red flag `cp_breathless_rest` ("Bu nefes
  darlığı, durup dinlendiğiniz halde devam etti mi?"); exertional breathlessness that clears with rest is the
  new YELLOW `y_cp_exertional_breathless` with an urgent-cardiology staff note; clarify texts for
  `cp_breathless` and `cp_cold_sweat`; `cp_crescendo` asked before `cp_breathless`; `cp_breathless` keeps the
  careful red-flag reading of answers. F7: a told item is asked as "Anlattığınıza göre: {label}: {value}.
  Doğru mu?" (UI phrase `told_confirm`, en/ar/ru), `question.confirm_tr`, `told.value`, `told.fact_id`;
  patient-web asks it with yes/no cells ("Evet" answers with the told value, "Hayır" asks the question).
  F10: ortopedi `back_pain_aggravating`, dahiliye `weight_loss_kg`. F12: `why_tr` for `previous_surgery`,
  `family_history`, `fall_risk`, `blood_group`. F18: `severe_bleeding` after the department's own red flags
  unless the story told bleeding (precedence `unless_told`; a bleeding alert in the story is a told fact);
  still always asked. F19: staff prompt `red_note` "Belirtilerin başlama saati / son normal görülme: hastaya
  sorun" on the sudden-neuro REDs. Translations of the 21 changed packs signed. Nine new Turkish clip texts
  (347 characters) await rendering: `verify_manifest.py` reports "no clip for" exactly those until then;
  template phrases are never pre-rendered.

### Changed
- Pack translations, revision 9: the 27 English, Arabic and Russian files of the nine packs revision 9 changed are signed off by Vivax Teknoloji (2026-12-12, on the clinical owner's instruction), so staging can offer en/ar/ru again. SIGNOFF.md also records the 64 Turkish clips as rendered.

### Removed
- **Repository hygiene (dead code, no behaviour change).** Python: `Prometheus.scalar` (metrics),
  `consent.has_scope`, `ids.new_id` and `config.INTERNAL_ROLES` (api), none called anywhere. patient-web:
  `isRedFlag` (unused since the one-check-at-the-end chat, #38), i18n keys `common.callStaffCalled` and
  `chat.confirmChoice` in tr/en/ar/ru (never rendered), and CSS rules for markup that no longer exists
  (`pw-sections`, `pw-section__head`, `pw-summary-item*`, `pw-chips*`, `pw-staffcall--called`,
  `pw-factcard__label`, `pw-composer__status`, `pw-live__w.is-last`, `chatx-part`). ops-web: `forecastPoints`,
  `ops-grid--wide-side`; unused dependencies `zod` and `@testing-library/user-event`. `@onvizit/ui`: unused
  dependencies `@visx/group` and `@testing-library/user-event`; selectors for the retired orb parts
  (`ov-orb__core/halo/ring/sheen`), `ov-tray` and `ov-chart__line--dash`.

### Chore
- patient-web e2e `designShot` copies review screenshots only when `I18N_DESIGN_DIR` is set; the hard-coded
  default (a leftover per-session scratch path) is gone.

### Changed
- **Pack revision 9: owner-approved round-4 defaults** (content/packs/SIGNOFF.md; recorded by `Vivax Teknoloji`
  on 2026-12-12 on the clinical owner's instruction, "Approve all" of
  `docs/review/clinical-signoff-r4-defaults-2026-12-12.md` plus the researched values of A1, B3, B5, B9, B18).
  New red flags (RED, each in an unknown-answer YELLOW, P6): `cp_cold_sweat`, `cp_breathless` (replace the
  combined item), `cp_crescendo`, `saddle_anaesthesia`, `weakness_progressive`, `rapid_breathing`,
  `drowsy_confused` (dahiliye and endokrinoloji), `child_stiff_neck`, `child_non_fading_rash`. New YELLOW rules:
  `y_dka_vomiting`, `y_hyperglycaemia_pattern` (with a staff note), ortopedi back-pain fever/weight loss/cancer
  history, `y_aura_sensory_speech`, `y_infant_fever_39`, `y_child_red_flag_unknown`; `y_leg_weakness` also on
  `leg_numbness`. New record-only items (B1, B4, B5/B10/B11, B6–B9, B12–B19, B20, B22, C1, P2–P4), R7-3 order,
  R7-4 severity wording, C3 option `aliases_tr`, C6 `why_tr`. Decision tables kardiyoloji, noroloji, ortopedi
  0.1.2 (A1, B3 rows with sources; A2/R7-1 `deny_cues`; D1 cover; R7-2 `nonempty` implication). Lexicon 1.0.1
  ("ateş düşürücü"). Staff handoff prompts `yellow_note`, `glucose`, `pack_years`, `bleeding_risk`, and the
  not-asked age/sex line (S3); review code `red_flag_story_conflict` (E1). Every pack hash re-signed;
  `unsigned_values()` empty. The en/ar/ru translations of the nine changed packs are AI drafts (`draft: true`)
  awaiting native review, so those languages report `reviewed: false`. 64 new Turkish texts need clips
  (listed in SIGNOFF.md). Not built: S1, S2, S5, U1–U3 and the B9 HI/LO answers and read-back.
- **Pack revision 8: round-4 clinical sign-off** (content/packs/SIGNOFF.md; recorded by `Vivax Teknoloji` on
  2026-12-11 on the clinical owner's instruction; the pharmacist, the clinician and Vivax Teknoloji signed every
  row of `docs/review/clinical-signoff-r4-2026-12-11.md` as its "Evidence favours" option). Built are the rows
  whose favoured option, with the row's text, fully determines what to build; 25 pack hashes re-signed
  (`pediatri` unchanged), `PackRegistry.unsigned_values()` empty; no triage rule, red flag, threshold, decision
  table or lexicon changed (P6 unchanged).
  - Built: **B2** kardiyoloji `cp_duration` "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?" (minutes,
    0 to 1440, T1, module `chest_pain`, no rule); the reader converts a duration said in hours ("yarım saat"
    is 30 minutes, checked) and never reads days as minutes. **C4** `pain_sites` options "Sağ ayak" and "Sol
    ayak"; the story cue fill maps a foot said with its side to them (a foot with no side stays unmatched,
    never the leg) and the model lane's quote check accepts "ayağım" (k→ğ). **A14 (a)** the staff-only
    handoff prompt "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun" on a RED from dahiliye or
    gastroenteroloji (`StaffHandoff.prompts`, shown in the RED screen's Turkish staff block). en/ar/ru texts
    as given in the proposal.
  - Decided keep as today: A15 (the bleeding screen stays unconditional), C2 (E3 stays the only `pain_score`
    cover). D2 not adopted (unsafe: a covered ortopedi `pain_location` would never open the cauda equina
    screen).
  - Left open (each Decision line of the proposal names the missing choice): A1 (the clinician's likelihood
    numbers for the two split items), A2–A13, A16, B1, B3–B22 (B20: the favoured `headache_side` item has
    no label in any language), C1, C3, C3a–C3c, C5, C6, D1, E1, E2, P1–P5, S1–S6, U1–U3.
  - TTS clips for the four new Turkish texts rendered (77 characters, owner-approved spend:
    "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?" 55, "dakika" 6, "Sağ ayak" 8, "Sol ayak" 8)
    and recorded in `content/clips/manifest.json`; no prune. A14's prompt shows on any RED in a dahiliye or
    gastroenteroloji session, as the clinical owner confirmed on 2026-12-12.
- **Pack revision 7: round-3 clinical sign-off** (content/packs/SIGNOFF.md; signed by `Vivax Teknoloji` on
  2026-12-11 on the clinical owner's instruction, with clinician review). The rows of
  `docs/review/clinical-signoff-r3-2026-12-11.md` that make a single proposal are built as proposed, with
  the proposal's en/ar/ru texts; all 26 pack hashes re-signed, `PackRegistry.unsigned_values()` empty.
  - Wording: `severity` names its subject ("Şikâyetiniz şu anda ne kadar şiddetli? …", A1b);
    `chest_pain_present` reads "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile."
    (A5a: pain that comes and goes now answers "yes" and opens the chest-pain red flags); the
    `pain_present` label is "Şu anda ağrı" (A7); `child_seizure` asks "Bu hastalık sırasında …" (A8: a
    seizure earlier in the same illness now fires RED); the child's `onset` asks "Çocuğunuzun bu şikâyeti ne
    zamandır var?" with the adult help text and derives `onset_unit`/`onset_amount` (A4b); ortopedi
    `daily_limits` gains "Oturmak ya da araç kullanmak" and "Diğer" (A6e, A6f).
  - `why_tr` (new optional pack item field, `why` in the translations, its own clip): the universal
    bleeding red flag and the four child red flags say why they are asked when the patient asks "neden
    soruyorsunuz?" (C1a–C1f). `Question.why_tr` in the API; patient-web already read it.
  - Onset precision from the story (A4a, the amended "Derived items" rule of content/packs/README.md): the
    pending onset fact filled from "2 aydır" carries `related` (unit and amount), the end check shows
    "Birkaç ay önce ya da daha da önce (2 ay önce)", and the unit and amount are recorded with the onset's
    evidence only when the patient confirms it (never on reject, edit or a different start in another
    turn). `facts[].related` in the API. Old logs replay unchanged (P15).
  - Recorded with the revision: the staff labels D1–D14 as they stand and the decision tables' `dedupe`
    rules E1–E7 (the whole tables are signed too: see *Signed* below). E8 was not adopted: the clinical
    owner decided to keep #58, so the general long-term illness question is always asked.
  - Left open (each needs an owner choice the proposal does not make, or a value it does not give): A1a,
    A2, A3 (so P6 is unchanged), A5b, A5c, A6a–A6d, B1a–B7, C1g, C2–C5, F1, F2. TTS clips for the five
    changed Turkish question and option texts rendered (310 characters, owner-approved spend) and recorded
    in `content/clips/manifest.json`; the old clips stay in the store (no prune) for the deployed release.
### Signed: lexicons, decision tables and UI phrases (revision 7)
- Recorded by `Vivax Teknoloji` on 2026-12-11 on the clinical owner's instruction, in a separate section at
  the end of `content/packs/SIGNOFF.md` ("Lexicons, decision tables and UI phrases — revision 7"). No pack, rule,
  number, match or question order changed.
- Lexicons (pharmacist): `content/lexicon/medicines_tr.yaml` and `conditions_tr.yaml` are `status: signed`,
  version `1.0.0` (was `0.1.0-draft`), with a `signoff: {role: "pharmacist", recorded_by, on_instruction_of,
  at, revision}` record. `lexicon_version` now reads `medicines_tr@1.0.0+conditions_tr@1.0.0`. The loader
  accepts `draft` or `signed` (no longer `reviewed`) and requires a `signoff` record exactly when signed.
  Matching is unchanged (test: a draft and a signed copy read the same entries).
- Decision tables (clinician): all 26 `content/decision/*.yaml` are `status: signed` (was `"draft — pending
  clinical review"`), with a `signoff` record, `dedupe` rules included; versions unchanged. `parse_table`
  requires `status: signed` and a `signoff` with `role`, `recorded_by` and `at`. `ONVIZIT_DECISION_MODEL` and
  every other behaviour are unchanged; table refs (`<dept>@<version>:<sha12>`) get a new hash because the
  status is part of the hashed table.
- Patient-web catalogue strings (with their en/ar/ru translations): the `collected` group (#59), the `meds`
  group (#61) and the staff label `staff.handoffLists`, listed key by key in the SIGNOFF.md section and checked
  by `apps/patient-web/tests/unit/signoff.test.ts`.
- Docs and comments that called the lexicons or tables drafts now say signed (`content/lexicon/README.md`,
  `content/decision/README.md`, `docs/contracts/api.md`, `docs/contracts/safety-properties.md`).

- Also signed in revision 7 on the clinical owner's confirmation: the en/ar/ru patient-web catalogues (headers no
  longer say "AI draft translation") and the Turkish staff RED handoff strings (no longer "pending clinical review").

### Added
- **A medicine, allergy or condition named as the yes/no answer** (owner report from the live booth: "metoklioprit"
  to "Her gün ya da düzenli kullandığınız bir ilaç var mı?" got "Sizi tam anlayamadım"). A bare or near-bare
  name (optionally with a dose, a frequency, a use verb or fillers such as "şey", "hani") given to a
  list-opening yes/no item (`current_medicines` → `medicine_list`, `allergies` → `allergy_list`,
  `chronic_illness` → `chronic_illness_list`) or to a single-diagnosis item (`diabetes`, `hypertension`) is
  read as **yes plus those entries**: `POST /interpret` returns `list_reply` (entries, list item, lexicon
  version, `source` rules | llm) and records nothing. The booth shows "Metoklopramid mi?" over the same entry
  chips with "Evet, bu" / "Hayır, düzelteyim"; only "Evet, bu" posts the yes (as a tapped "Evet", with the
  patient's words), and the list step then shows the confirmed entry instead of asking again ("Tamam, devam"
  posts it as `confirmed`, exactly like a typed list answer). P2: nothing counts until the patient taps.
  - Deterministic first (`onvizit_protocols.medicines.list_reply`): a reply with a negation, a stopped
    medicine, occasional use (R7-m5: "ara sıra ağrı kesici" stays a checked no), not knowing, a hedge, a
    relative, reported speech or a question never takes this path; every word must belong to an entry or be a
    filler. Property tests check that no denial is ever turned into yes (medicines and conditions).
  - Fuzzy matching: a second, suggestion-only lane for long misspellings past the edit limit (both 8+
    letters, the same first 5 sounds, at most 40% different; score 0.75, always `check`), which reads
    "metoklioprit" as metoklopramid; Turkish final devoicing in the phonetic key ("metoklopramit",
    "glukofaj"); a long one-word class name heard differently ("ensülin"); an everyday-word stop list
    ("demirci", "kayseri", "fıstık", "merhem", "bahçede", …) tested against a synthetic list of everyday words.
    A name never matches a negated verb ("kumadin" no longer reads as "-madı").
  - ICD-10 codes, typed or said ("E11", "e11.9", "e on bir", "ı on", "je kırk beş"), in condition lists:
    a fixed category table (`onvizit_protocols.icd10`, categories checked against ICD-10-CM FY2027) maps
    them to lexicon conditions (`check`, reason `icd`); a typed code the table does not map is kept as the
    patient's words with the code (`icd_unmapped`), never guessed into a condition; a spoken unmapped code
    is not read. The code rides with the confirmed entry (`icd`) and staff see "… (ICD-10 K58)".
  - Model lane when warm: a new inference lane `POST /internal/list-name` (prompt `list_name.v1`, MEDLOG lane
    extraction) may pick one of the lexicon's 20 nearest names for unmatched words (JSON-schema enum); the
    api accepts it only when it is a lexicon name close to the words (`medicines.model_entry`), else the
    patient's own words are shown, unverified ("Yazdığınız gibi"). Asked only when the rules read nothing,
    the GPU is ready and the patient consented; cold, everything is rules-only. The model writes no text.
  - New UI strings (group `listReply`, tr/en/ar/ru: "{ad} mi/mı/mu/mü?", "Bunları mı demek istediniz?",
    "Evet, bu", "Evet, bunlar", "Hayır, düzelteyim", "Yazdığınız gibi", "Bunu not aldım. Başka eklemek
    istediğiniz varsa yazabilirsiniz; yoksa “Tamam, devam” deyin."). **Not signed: they need native-speaker
    review** (Turkish wording and the en/ar/ru translations) before a sign-off revision lists them.
  - Metric `onvizit_api_list_replies_total{kind,source}`. Eval cases `lr-01` … `lr-24` in
    `evals/datasets/medicines_tr.yaml` (new optional field `reply_to`).
  - No signed pack, decision table or lexicon entry changed.

- Medicine and condition capture. Draft lexicons `content/lexicon/medicines_tr.yaml` (220 ingredients, ~227
  brands, class words) and `conditions_tr.yaml` (50 chronic conditions), `status: draft`, awaiting pharmacist
  review. `onvizit_protocols.medicines` reads a list answer deterministically (no model): names exact or
  misheard (Turkish folding, a phonetic key and edit distance by name length), "tansiyon hapı" with no
  name, "adını bilmiyorum", doses and units, and frequencies ("günde 2", "sabah akşam", "aç karnına",
  "gerektiğinde"). `POST …/interpret` returns `entries` (`ok|check|unknown`) and `lexicon_version`; the booth
  shows them as glass chips: "Bunu doğru mu duydum?" (Evet / Düzelt, with the lexicon's spellings), "Adını
  yazabilir misiniz? Kutunun üstünde yazar." with "Bilmiyorum"; in voice mode the first unsure name opens for
  typing with a fixed spoken prompt. `POST /answers` takes the patient's `entries` (names in the vault, match
  results and the lexicon version in `answer_recorded`, P15); the staff summary and the RED handoff show the
  list with "hasta onayladı / düzeltti / yazdı / adını bilmiyor / doğrulanmadı" (`handoff.lists`). Same flow
  for `allergy_list` and `chronic_illness_list` (conditions in Turkish sessions). Never a dose judged or
  suggested; entries never reach triage (P2).
- Speech confidence: the STT relay passes each word's probability (`p`, from the ElevenLabs `logprob`); the
  booth sends the dictated words as `stt_words`. An exact medicine name heard below 0.6 becomes a check, and a
  number, scale or duration heard below 0.6 is read back ("Bunu doğru mu duydum: 47?") or typed
  (`stt_unsure`).
- Metrics `onvizit_api_list_entries_total{kind,status,reason}`,
  `onvizit_api_list_entry_decisions_total{kind,outcome}`, `onvizit_api_stt_unsure_total{kind}` (counts only).
- Eval set `evals/datasets/medicines_tr.yaml` (52 cases, the live quote included), scored by
  `score_medicines` (entry, name, dose, frequency accuracy; wrong names marked `ok`).
- The "Topladığımız bilgiler" panel shows a list answer's confirmed, corrected or typed medicines (allergies,
  conditions) as chips: `Collected` items gain `entries` (`name`, `dose`, `unit`, structured `frequency`,
  `status`), from the vault; the booth words them in the session language. Skipped and unconfirmed entries are
  not shown. `/summary` and its `document_hash` are unchanged.
- "Topladığımız bilgiler": a live panel of what the booth has written down, so the patient sees medicines,
  allergies and the rest being marked complete. API: `SessionState.collected` (pydantic, zod, api.md),
  computed every turn by the new engine facade `SessionEngine.collected` (`summary.build_collected`) with the
  patient summary's own sections, titles, signed labels and value rendering in the session language. Item
  statuses `done` (answered or confirmed), `to_check` (a told fact waiting for the patient's check, shown as
  the end check shows it), `asking`, `upcoming` and `skipped`; items the engine will not ask are left out;
  progress per section and overall (done / done + to_check + asking + upcoming). `null` on RED and before a
  department. Display only: never read by triage (P2, new property invariant), a pure function of the log
  (P15, new invariant); the engine state gains `askable` (the frontier's askable set). The patient
  `/summary` and its `document_hash` are byte-identical to before (golden test against origin/main).
- patient-web: a persistent glass side panel beside the chat on wide kiosk screens, a summary pill
  ("5/12 tamamlandı") with a bottom sheet on narrow ones. Collapsible sections; rows with a filled check,
  hollow ring (kontrol edilecek), pulsing dot (şimdi soruluyor) or faint dot (sırada); values clamp to two
  lines and open in full on tap; multi-choice values and structured medicine `entries` (when the api sends
  them) as chips. "Düzelt" reuses the conversation's fixes (a receipt's question, or the end-check edit);
  otherwise the value is read-only. A calm check draw-in when an item completes (none under reduced motion);
  new completions announced through a debounced polite live region, held while the booth speaks; the panel
  never takes focus. RTL for Arabic; catalogue strings in tr/en/ar/ru. e2e fixture `collected` scenario and
  screenshots `chat-collected.png`, `chat-collected-narrow.png`.

### Docs
- Conversational question bank (proposal only, nothing signed; no content, code or tests changed): `docs/review/conversational-bank-proposal-2026-12-12.md`. Warm Turkish variants for all 142 pack items (138 asked, 45 red flags): V1 "first ask" (67 changed, 71 kept as today), V2 "already mentioned" told checks (58 items), V3 short follow-ups (28 items, never on a red flag), 13 transition lines replacing "X hakkında birkaç şey daha soracağım.", a deterministic replay-stable selection rule, en/ar/ru V1 drafts (`draft: true`) and the clip estimate (158 new Turkish texts, about 10,000 characters).
- Proposed defaults for the 59 open round-4 sign-off rows plus 4 round-7 items (proposal only, nothing signed; no content, code or tests changed): `docs/review/clinical-signoff-r4-defaults-2026-12-12.md`, one concrete choice per row (7 RED, 6 YELLOW, 47 no rule, 3 keep as today; A1, B3, B5, B9, B18 need the clinician's numbers).
- Simulation review round 7 (deployed 6a19a3a: #70, #71, #72; doc only, no code or content changed):
  `docs/review/sim-review-r7-2026-12-12.md`. No red flag missed; melena and the TIA went RED on the first
  question. New critical: a frightened question with a red-flag cue ("hayır yok. bu felç mi yoksa??") read
  as affirming the flag, a false RED (C1). The GPU never became ready in seven sessions, so every story ran
  rules-only and #71's late read was not exercised live (C2). Majors: "bilmemek" read as a confident no
  (M1), story medicines and history never filled in rules mode (M2), Karadeniz normaliser gaps (M3),
  "şimdi söyledim" read as a time cue (M4), "applied" edit status for an unchanged value (M6).
- Clinical sign-off proposal round 4 (proposal only, nothing signed; no content, code or tests changed): `docs/review/clinical-signoff-r4-2026-12-11.md`, 65 rows (clinician 51, pharmacist 5, Vivax Teknoloji 9) re-proposing the 46 r3 rows left open by revision 7 and adding the round-5 and round-6 items (sweat/breath split, red-flag `deny_cues`, child neck stiffness and non-blanching rash, DKA screen, `cp_relief_rest`, `cp_radiation` laterality, vaccines, dedupe covers, staff texts).
- Simulation review round 6 (deployed f1f3b5f: #64, #66, #67, #68; doc only, no code or content changed):
  `docs/review/sim-review-r6-2026-12-11.md`. Seven synthetic personas and a review panel. No critical
  finding: both hidden emergencies (melena on aspirin and a painkiller; a TIA told as an aside) went RED on
  the first question. R5-C1, R5-C2, R5-M2, R5-M3, R5-M4 and R5-m12 fixed. New majors: the AI cold start
  blocking the story about 15 minutes and story turns 2-3 never extracted (R6-M1); the no-cue red-flag
  abstention firing on episodic denials (R6-M2); a medicine said with "dedim ya" abstaining (R6-M3); a
  neighbour's hearsay kept as a medicine and an occasional painkiller lost (R6-M4); negatives implied from a
  "none" said with not-knowing (R6-M5). Items that need owner sign-off are listed separately.
- Simulation review round 5 (deployed f562672: #58, #59, #61, #62, #63; doc only, no code or content
  changed): `docs/review/sim-review-r5-2026-12-11.md`. Seven synthetic personas and a review panel. Both
  hidden emergencies went RED on the first question, and the #63 relative/negated-history reader held live.
  Round-4 status: R4-m1 fixed; R4-C1, R4-M1, R4-M2, R4-H1 and R4-m13 improved; the rest still present.
  The open round-3 items are listed. Two new critical probe findings: the melena red flag read as "no"
  when the patient also denies red blood, and the illness-list parser taking a relative's illness named
  after the word (confirmed unseen by patient-web). Every claim was checked at f562672 with file:line, and
  harness artefacts were downgraded. Each finding names the signed r3 item that addresses it. Ends with a
  prioritised fix list (R5-C1 to R5-m13), with files and whether each needs new clinical sign-off, and
  flags that signed E8 conflicts with #58.
- Simulation review round 4 (deployed 927ea88: #54, #55, #56; doc only, no code or content changed):
  `docs/review/sim-review-r4-2026-12-11.md`. Seven synthetic personas and a review panel. Both hidden
  emergencies went RED after one question. Round-3 status: C1, C3, C4, M1, M2, m3 fixed; C2, M3, M4, M7, M8
  improved; M5 and M9 still present; M6 not verifiable (harness). One new critical finding (a relative's
  diagnosis recorded as the patient's own, and the end-check rejection does not clear the source answer).
  Each claim was checked at origin/main dfddb0e with file:line. The review notes what #58, PR #59 and the
  in-progress medicine/condition lexicon change. Ends with a numbered fix list (R4-C1 to R4-m13), with
  files and whether each needs clinical sign-off.
- Clinical sign-off proposal after simulation round 3 (proposal only; no pack, decision table, phrase or
  code changed): `docs/review/clinical-signoff-r3-2026-12-11.md`, in the layout of the wording proposal
  (#40). 82 items, each with the pack file and item id, the current pack text (or "new item"), the
  proposed Turkish text with en/ar/ru drafts, the simulation finding and quoted synthetic patient reply, the
  safety impact, the code that is ready or waiting, and an empty Approve / Edit / Reject line: A. question
  changes in packs under sign-off (peak severity, `pain_score`, conditional `severe_bleeding` with a P6
  amendment, onset precision with an amended README rule, episodic chest pain, option synonyms, the
  `pain_present` label, `child_seizure`); B. department gaps (ortopedi, pediatri, nöroloji, kardiyoloji,
  dahiliye, GI after RED, family history); C. `why_tr`, the told-red-flag lead-in, the read-back lead-in,
  a fear acknowledgement and a check after a general "no"; D. the staff-only labels of #49 and #56; E. the
  draft `dedupe` rules of #55 with their clinical assumptions; F. `red_flag_story_conflict` and the
  correction intent. Ends with "How to sign" per `content/packs/SIGNOFF.md`. Every decision is left to the
  clinical owner.

### Fixed
- **The patient panel follows the interview live** (booth report on 5da31ce: after a headache story the side
  list still showed the department's generic plan and "başım çatlıyor, başım catliy"). Display only: triage
  (P2), the question order, the summary and the staff view are unchanged, proven field for field by a new
  P2 property invariant and unit tests; the panel stays a function of the log (P15).
  - While the opening story is open, the panel's "still to ask" list comes from a preview plan the pending
    story facts make (`related`, `urgent`, `provisional`, as if the story were closed): a fever told in the
    story brings "En yüksek ateş" and "Ateşin süresi" in at once. New engine state field `panel_upcoming`
    (nothing is asked from it). Once the story closes the behaviour is unchanged.
  - What the patient's latest turn changed is marked for one state (new engine state field `panel_before`,
    the panel just before the latest patient input event): a row another answer covers or that left the
    plan's scope is `not_needed` (`reason` `covered_by` with the covering item's signed `by_label`, or
    `out_of_scope`; never a red flag, never the question budget, outside the progress count); a row the
    patient's answer or story fact opened is `added` with `added_by_label`; a corrected answer carries
    `previous_value_tr`. Upcoming rows carry `rank` (asking order). api schema and `docs/contracts/api.md`.
  - patient-web: struck rows (strike, hold ~2 s, collapse), added rows (tint, slide-in, "Söyledikleriniz
    nedeniyle eklendi"), the old value struck beside a correction, other new rows fade in and rows the plan
    drops fade out; each open section shows the next 3 upcoming rows in the asking order plus "+N daha".
    Static under reduced motion, never moves focus, announced in the existing polite live region. The new
    strings (`collectedLive`, tr/en/ar/ru) are drafts and need native review and a sign-off before the pilot.
  - Story fragments of one item that repeat each other (case, Turkish letters, spoken forms) are shown once in
    the joined value (`normalise_tr.dedupe_fragments`, applied where the api resolves joined vault
    references); every fragment stays verbatim in the vault and the event log. The normaliser maps the
    clipped progressive "-iy" on a known verb root ("catliy" → "çatlıyor").
- **Live booth feedback (owner, 2026-12-12): a calmer, less repetitive conversation.**
  - The lead-in "<konu> hakkında birkaç şey daha soracağım." is said once per topic, not before every
    follow-up about the same item (`chat/model.ts` `leadIns`).
  - "Not aldım" no longer repeats on every turn: the receipt under the patient's reply is a check mark
    (the words stay for screen readers) and shows only the value when the booth read the reply as
    something else; "Not aldım." left the rotating acknowledgements (all four languages).
  - The "Hazır" voice orb is gone: the voice state shows as a small pill only while the booth speaks or
    listens (thinking is the typing bubble), so at most one living orb is on screen.
  - A new Önvizit mark (a squircle with a speech bubble and check) replaces the sphere in the header
    and beside each booth message; the header wordmark is unboxed.
  - Objections and refusals ("başım ağrıyor diyorum, karın ağrımı soruyorsun", "kadına yaşı
    sorulmaz", "söylemem", "sizi ilgilendirmez") read as `why_asked` (the booth says why it asks and
    asks again), not "Sizi tam anlayamadım" (`understand._INTENT_PHRASES`).
  - Each question now carries its signed label (`question.label_tr`), so "not understood" names what
    is being asked instead of the bare "Sizi tam anlayamadım …".
- **Critical, safety (sim review r7, R7-C1):** a frightened question that named a red flag's disease was
  read as the flag affirmed. "hayir yok. bu felc mi yoksa?? korkutmayin beni" to the sudden one-sided
  weakness question gave a checked yes and a false RED. In the reply reader (`understand._cue_reading`) a
  cue the patient asks about or fears is no affirmation: a question particle up to two words after it
  ("felç mi", "felç olur muyum"), the last cue of a clause ending in "?", or "diye kork-/endişe-". Beside a
  denial the reply is a checked no; alone it is the new abstention `question` (asked again), never a yes. An
  affirmed symptom cue beside the fear stays a checked yes ("sağ elim tutmadı, felç mi bu?"), and every
  R5-C1 melena case is unchanged. P6 now also covers every red flag whose cue is a disease name (felç,
  inme, havale, nöbet) with a denial plus "X mi?". `abstain: "question"` is in the API and patient-web
  schemas.
- **Major (sim review r7, R7-M1):** limited-Turkish not knowing ("bilmemek", "ben bilmemek", "bilmiyor",
  "bilmez") read as a confident no, and so did "hiç test olmamak". Both are now a checked unknown; for the
  diagnosis items (diabetes, hypertension, chronic_*) "hiç test/tahlil/doktor … olmamak/gitmemek/olmadı" is
  an unknown too, also in an end-check edit (P7's "bilmemek, hiç test olmamak. babam şeker hastası" no
  longer confirms "Diyabet: Hayır"). A "Hiçbiri" after an earlier unread reply to the same question that
  said not knowing ("ben bilmemek") implies no negatives: patient-web sends those words once as the new
  optional `earlier_text` of `POST /answers`, read only for not knowing and recorded as
  `answer_recorded.unsure` (never stored). Old logs replay unchanged (P15).
- **Major (sim review r7, R7-M3):** the normaliser reads the Karadeniz "-ayi/-eyi" ("daralayi" →
  "daralıyor"), the negative "-mayi/-meyi" at a clause end ("olmayi" → "olmuyor", was "olmayı") and
  "-erum/-arum" ("icerum" → "içiyorum"), each on a known verb root; "aydir", "tırda", "yokuşta", "artık".
  Display only: P1's two abstentions stay (open pending r4 A1/A2), they did not come from the dialect.
- **Major (sim review r7, R7-M4):** "yok, şimdi söyledim. aynı soru" abstained (`episodic`): a now word
  right before a said-word ("şimdi söyledim") is no time cue, and "aynı soru" is glue. Now a checked no.
- **Major (sim review r7, R7-M6):** an end-check edit whose words read as the value the fact already held
  returned `applied`. It now returns `noted` (value unchanged, words kept); patient-web reads it back with
  the existing "Şöyle anladım" text.
- **Minor (sim review r7, R7-m5):** to the regular-use medicine question "ara sıra" read yes and "arada"
  no. One occasional-use list ("ara sıra", "arada", "bazen", "lazım olunca", "nadiren"; not "bu arada")
  is now a checked no with or without a "yok"; regular use said beside it still wins. Gold change
  `answers_tr.yaml` `sim-14`.
- **Minor (sim review r7, R7-m6):** a list item's free text kept the said-words ("ağrı kesici dedim. adını
  bilmem"). The stored value, the end-check edit and the interpret `display` of a list item drop "dedim",
  "söyledim", "dedim ya" (`understand.strip_said_words`); the verbatim quote is unchanged.
- **Live simulation round 7 (R7-M2, C2 code part): the rules story fill keeps medicines, history and
  age; a warming GPU after the wait is no longer masked** (`docs/review/sim-review-r7-2026-12-12.md`).
  - R7-M2: the GPU never became ready, so every story ran rules-only and lost what the patient said. The
    rules fill now tells, as pending facts checked at the end (P2), in the turn's own `facts_extracted`
    (`filled_by: "narrative_text"`, no new event field, P15): the patient's own medicines
    (`narrative_fill.medicine_facts_from_narrative`: told `current_medicines` "yes" and the medicine list,
    joined by the model lane's merge from every own medicine clause that names a drug of the signed
    lexicon or says "kullan…"; never a relative's, reported, denied, stopped, an allergy, or a child's in
    an adult department; the list vaulted like the complaint); fatigue, weight loss and hypertension
    (`item_vocab.CUE_STEMS`: "yorgun"/"halsiz", "kilo … ver…", "tansiyon … var"/"tansiyon hap…"; the
    items of `dahiliye`, `gogus_hastaliklari` and `common`); and the age ("4 yaşında", "kırk beş
    yaşındayım"; `narrative_fill.age_from_narrative`, within `age_years`' own bounds, one age only).
    Rules facts never replace a model fact (this turn's or an earlier one's), an answer or a skip. The
    staff handoff shows the told medicines as "Hasta anlattı (doğrulanmadı)" (P4's aspirin, painkiller and
    metformin on the GI-bleed RED). The model lane's medicine merge reads the same clauses (with the
    lexicon, "her gün aspirin içiyom" is a medicine clause too) and now leaves out allergy clauses and
    medicines given up.
  - C2 (code part): once a session's AI wait ended with the GPU still warming, `ai` reads
    `{"state": "warming", "eta_s", "late_read": "pending"}` while a rules-only story turn can still be
    read by the model (it read `unavailable` before); `unavailable` when no late read can come.
    patient-web treats `late_read` like `unavailable` (no second hold; no new strings). The GPU cold
    start itself is infrastructure and stays open.
- **Major (sim review r6, R6-M1):** a GPU cold start left the patient at a stalled story for 15 minutes
  (`ai: warming`, then `unavailable`), and the story turns told meanwhile were never read by the model, so
  the booth asked again everything the patient had already told. Now:
  - `ONVIZIT_AI_MAX_WAIT_S` defaults to 90 (was 900), in `config.py` and `infra/compose/apps.yml` (no k8s
    override exists).
  - The deterministic fills (complaint, onset, cues, child's sex) read a story turn told during the wait at
    once: its `facts_extracted` is logged right away with `skipped: "ai_warming"` and no model run, so the
    rules-level facts never wait for the GPU. The wait still holds the narrative open; `narrative.queued`
    counts the turns the model has not read yet.
  - Once the GPU is ready (at the end of the wait, or later on any request while the session is still in
    the story or the questions, before the end check), each story turn only the rules read (`ai_warming` or
    `lane_unavailable`) is read by the model once: a new `facts_extracted` with `origin: "late"` (the turn's
    `text_ref`, the lane's `run_id`, MEDLOG as any extraction), so replay never calls a model (P15). Its
    facts are story facts, told and unconfirmed (P2); the API leaves out and the engine refuses
    (`item_covered`, `item_presented`, `item_told`) any item already answered, skipped, asked or told,
    pending, confirmed, edited or rejected, so nothing the patient said or decided is overwritten. A red
    flag read late stays urgent (P6/P9). No end check after the end check: refused once `final_check`
    (`final_check_started`). Old logs replay unchanged; a turn queued by an older build is still read when
    the wait ends. Metric `onvizit_api_ai_late_reads_total{outcome}`.
  - Checked and not a bug: the review's claim that a session reads `unavailable` after the wait even when
    the GPU is ready. `ai` is `unavailable` only while the GPU still warms (or without AI consent); a ready
    GPU reads `ready` (test added). The session-start warm-up already existed (`BoothService.warm_ai`).
- **Sim review r6, R6-M3:** "dedim ya tansiyon hapı içiyorum" to "Her gün ya da düzenli kullandığınız bir ilaç
  var mı?" was an abstention (`said_before`) and cost a turn. For the regular-use item, a clause of the
  patient's own (no relative, neighbour or reported speech), with no negation and no "ara sıra/bazen", that
  names a medicine (`narrative_fill._MEDICINE_CUE` or a `parse_medicines` entry) with a use verb is now
  ('yes', needs_check) (`understand._medicine_use`). Occasional use stays a checked no (R4-M1).
- **Sim review r6, R6-M4:** a neighbour's hearsay was kept as the patient's medicine (P4: "komşu … o da demir
  hapı mı içiyon dedi, içmiyorum ki" gave a `demir` entry with status `ok`, a competing explanation for black
  stool). `understand.KIN` now has `komsu\w*` ("komşu", "komşuya", "komşum hanım"), shared by the reply
  reader, the story cue fill and the list reader. Reported speech (`understand.reported_speech`: "dedi/
  diyor/demiş/sordu" with a second-person present verb or a "mı" question) is someone else's words: set
  aside by the reply reader like a relative's clause, never filled by the story cue fill, and its list
  entries dropped. A list entry whose very next clause denies using it ("…, içmiyorum ki"; not "başka bir
  şey içmiyorum") is dropped (`medicines.denies_use`), in `parse_medicines` and in the story's
  `medicine_clauses`. No new entry reason, so no API schema change. The reply reader no longer reads
  "içmiyorum" or "gelmiyorum" as a typo of "bilmiyorum" ("ilaç içmiyorum" was a checked `unknown`): a typo
  of an "I don't know" word must keep its first letter. The list reader reads "agrikesici" (a class phrase
  typed as one word) and "arada/arasıra/bazen/nadiren" as as-needed (not "bu arada"), so P3's "yok.
  agrikesici iciyom arada" gives the analgesic class with `as_needed` when the list is asked. Kept as a
  told `medicine_list` entry after `current_medicines` = no it is not: see the gap below.
- **Sim review r6, R6-M5:** a "Hiçbiri" said with not knowing ("babam seker var. ben bilmiyorum, hic doktor
  yok. hicbiri yani") implied "Diyabet: Hayır" and "Yüksek tansiyon: Hayır". The API now records such an
  answer with `answer_recorded.unsure: true` (`understand.says_not_known`: an "I don't know" phrase, or
  "doktor/hekim/hastane" followed by "gitmedim/yok/görmedim …"), and the engine implies no "no" from it, so
  those items are asked (P2: only confirmed facts reach triage). Old logs replay unchanged (P15). A reply's
  "no" from a denial that names a body site the item does not ("karın ağrı yok" for "Şu anda ağrı") is no
  longer a reply fact (`item_mentions.reply_fact_drop` reason `site_denial`, counted in
  `onvizit_api_reply_facts_dropped_total`).
- **Sim review r6, R6-M6:** "yok bilmeyrum öyle bişey" (allergy) was `unknown`: "öyle" is a yes word, so the
  rest after "bilmiyorum" read as yes and no. "öyle bir şey" / "öyle bişey" is now glue: a checked no; "öyle
  bir şey yok" a no ("pek sayılmaz öyle bir şey" is now read like "pek sayılmaz", a checked no, instead of
  going to the model lane). Normaliser: "hergun" → "her gün", "aydur" → "aydır" ("oyle bisey" and "iniyo" were
  already normalised). The list reader reads "hergun" as every day ("parol neredeyse hergun").
- **Sim review r6, R6-M7:** "2 aydir. sag bacaga iniyo ayaga kadar" after "belim ağrıyor" gave pain_sites Bel
  only. The story cue fill reads a radiation verb ("iniyor", "vuruyor", "yayılıyor"; never "inme") as a pain
  word once an earlier clause of the story, in the same turn or an earlier one, named pain, and `pain_sites`
  gathers the sites of every clause of a turn (before: the first clause's only). The foot stays unmatched:
  its option is a pending sign-off row.
- **Gap, not fixed (R6-M4, P3):** after `current_medicines` = no, an occasional medicine said in the same
  reply still has no home: `medicine_list` is opened only by `current_medicines` = yes (`common.yaml`
  trigger `t_medicine_detail`), reply facts are offered only for active items, and list entries ride only on
  a `medicine_list` answer. Keeping it needs a pack trigger change or a new end-check line, so it waits for
  sign-off.
- **Critical (sim review r5, R5-C2):** the medicine, allergy and condition list reader looked for a relative
  only before the name, so "şeker babam var" was the patient's Diyabet with status `ok`, and patient-web
  confirmed every `ok` entry without showing it, so staff would have read "hasta onayladı". Now
  `onvizit_protocols.medicines` drops an entry whose clause names a relative anywhere, before or after the
  name ("şeker babam var", "tansiyon annemde var", "annem coraspin kullanıyor"), unless the clause also
  says "bende", "benim", "ben de" ("babam gibi bende de şeker var", which was lost before): then the entry
  is kept as `check` with the new reason `relative`. One relative-word list: `medicines` now uses
  `understand.KIN`, as `narrative_fill` does (its own `_KIN` is gone). patient-web never confirms a list
  entry unseen: every entry is shown as a chip, a matched one with "Evet" pre-selected and "Düzelt", and is
  posted as `confirmed` only after the patient's tap (existing `meds.*` copy only; with every name matched
  the spoken prompt is the plain "Şunları not aldım" instead of "Bazı isimleri tam duyamadım"). So the
  `/answers` decision `confirmed` and the staff "hasta onayladı" mean the patient tapped Evet. Entries
  still never reach triage (P2); the event records the match and decision as before (P15).
- **Major (sim review r5, R5-M4):** a weight lost was offered as the body weight ("evet dedim ya! altı kilo
  vermek, iki ayda" gave "Kilo (beyan): 6 kilogram"). The model lane drops a `kg` number whose clause is
  a weight change ("vermek/verdim", "zayıfladım", "kaybettim", "N kilo gitti/düştü/aldım"); drop reason
  `weight_change_not_weight`. An item whose label is itself a change ("Kaybedilen kilo") keeps it.
- **Minor (sim review r5, R5-m12):** "başım dönüyo" (dizziness) gave `pain_sites` "Baş" through the model
  lane. A head said only as dizziness is never a head pain site (`narrative_fill.dizziness_not_head_pain`,
  shared by the lane guard and the story cue fill, which read "başım dönüyo karnım ağrıyo" as head and
  belly); "başım dönüyor ve ağrıyor" keeps the head. Drop reason `dizziness_not_head_pain`; when other
  sites remain only the head is removed.
- **Critical (sim review r5, R5-C1):** an affirmed red flag could be read as "no". On `blood_vomit_stool`,
  "kan görmedim, dışkım kömür gibiydi" and "kusmadım, kan görmedim. dışkım siyahtı" gave a checked "no":
  the clause that named the item ("kan") decided and the melena clause counted as other content. A rules
  reading is final, so the model lane never saw it. Now, on a red-flag item, a clause that says one of the
  flag's own cues with no negation after it is a checked yes, whatever another clause denies. The cues are
  the department decision table's signed `alerts` (new `decision_model.alert_cues`, passed by the booth
  in the new `ItemTerms.cues`), plus the reader's own melena stems (`item_vocab.RED_FLAG_CUES`: "siyah",
  "kapkara", "katran", "kömür", "kara dışkı"). A cue denied after it ("siyah dışkı yok", "kapkara
  değildi") or by its own suffix ("kendimden geçmedim") stays a denial. A red flag with no cue never
  takes a "no" from a denial beside other content ("ateşim yok, ama boynum kaskatı"): the reader
  abstains (`episodic`) and the question is asked again. New P6 property
  (`test_p06_red_flag_reply_reading.py`) and a parametrised test over every red-flag item with cues.
  No patient-facing text and no signed content changed.
- **Major (sim review r5, R5-M2):** the correction detector read P5's lethargy reply "yok ateşi düşünce
  oynuyo dedim ya, …" as correcting `child_fever` to no, and dropped the reading of the current item.
  A correction now needs a clause that restates the earlier item: its own term, a polarity word, then
  "dedim" ("ateş yok dedim"); the polarity is read from that clause only.
- **Major (sim review r5, R5-M3):** "babam gibi bende de şeker var" and "annem gibi benim de tansiyonum
  var" abstained (`other_person`). In a clause that names a relative, the patient's own words, from a self
  marker ("bende", "benim", "ben de") to the next relative word, are now read, always `needs_check`.
  "benim babamda şeker var" still abstains.
- **Critical (sim review r4, R4-C1):** another person's history or a negated history was recorded as the
  patient's own. On `chronic_conditions`, "bana söylenmedi. babam şeker var, ben bilmiyorum" gave
  diabetes, and "annemde tansiyon var" gave hypertension (on the yes/no item too). "şeker hastalığı yok"
  was even a *confident* diabetes. The deterministic reader now sets aside every clause about a
  relative (`understand.KIN`, shared with the story cue fill, which now also knows "anne/baba",
  "babası", "ailemde"), every clause that says it was never told ("söylenmedi", "denmedi", "tanı
  konmadı"), and every option followed in its clause by "yok/değil/olmadı/geçirmedim". The patient's own
  clause still counts, and is always checked. With nothing left, the reader abstains (`other_person`,
  `negated_option`), so neither the model lane nor the keyword reader can read the reply instead. On a
  yes/no item, a relative's clause is set aside and the rest is checked; "söylenmedi" is never a
  confident no. Rejecting an implied fact at the end check now also corrects the history answer that
  implied it. A rejected "yes" takes its condition out of that answer, with the rejection kept as
  evidence. A rejected "no" takes "Hiçbiri" out. An answer left empty is asked again. Before, the summary
  said "Diyabet: Hayır" beside "Önceki sağlık durumları: Şeker hastalığı". All of this is decided from the
  log only (P15), and only confirmed values reach triage (P2). The API and patient-web accept the two new
  abstention codes.
- "yok … bilmiyorum" is no longer a confident "unknown" (sim review r4, R4-m1). "alerji yok bilmiyorum,
  hiç olmadı" and "yok bilmeyrum alerji" are a checked no.

- The same question is no longer asked again word for word after the reader abstains (sim review r4,
  R4-M1). patient-web now posts `not_understood` when the server's reader gives no reading for a yes/no
  question (never the patient's words, a fresh `client_ts` so the real answer is never taken for a retry).
  The item stays presented (`Loaded.outstanding_question`; in the engine a `not_understood` no longer
  closes the presentation or counts for fatigue), so the next state asks it with its signed clarify text
  (`clarify_templates`; today `current_medicines`, `allergies`, `severe_bleeding`). When the next wording
  would be the same as the question on screen (no clarify text, or a second abstention), the booth says
  only its fixed "Sizi tam anlayamadım … aşağıdan seçebilir ya da kendi sözlerinizle yazabilirsiniz" and
  keeps the choices; the "tekrar" guide still repeats on request. Offline, the local guide reply is kept
  and nothing is sent. `not_understood` is never an answer: triage, answers and the ranker's "answered"
  list are unchanged (P2), and replay is unchanged for the same log (P15).
- A regular-use reading for `current_medicines` ("Her gün ya da düzenli kullandığınız bir ilaç var mı?"):
  a regular-use word ("her gün", "hergün", "sürekli", "düzenli", "her sabah") in a clause with no negation
  is a checked yes, also after "dedim ya" and beside a "başka yok"; a denied one ("düzenli yok, sadece …")
  or a no with "ara sıra/bazen" is a checked no. These replies abstained before (R4-M1: P2, P3, P5).
- Normaliser (sim review r4, R4-m13): "senedur" → "senedir", "geldum" → "geldim", "gosterem" →
  "gösterem" (letters only). "çıkıyo" and "yemiyo" were already written out; rows added. Infinitive
  speech ("olmak", "içmek") is never rewritten. Gold change `nt-80` in `evals/datasets/CHANGES.md`.
- Illness history lost to a draft de-duplication rule (E8). The dahiliye table's m2 cover (`chronic_illness`
  by `chronic_conditions`) meant any answer to the four-option list, "Hiçbiri" included, waived the general
  long-term-illness question, so its open follow-up `chronic_illness_list` was never asked and an illness
  outside the list ("guatr") was never recorded. The cover is removed; only the ordering stays (the list
  first). Dahiliye table 0.1.2, still a draft that **awaits clinical review**. No other table covers a
  history item (medicines, allergies, surgeries, illness lists); a test now checks every table for this.
- A foot named in the story is no longer recorded as a leg. The story fill mapped "sağ ayak"/"sol ayak" to the
  `pain_sites` options "Sağ bacak"/"Sol bacak", a code-side guess with no clinical review; the signed options
  have no foot. The foot is now left unmatched and stays in the patient's own complaint words (as an end-check
  edit keeps "sağ ayak" in `unmatched`), so no false site is recorded (P2).
- `docs/contracts/api.md` said a story onset also fills `onset_unit`/`onset_amount`; the API fills the `onset`
  bucket only and never the derived items (as `content/packs/README.md` requires). The doc now says so.
- Answer-turn integrity (live simulation round 3, 2026-12-11, M1). A fact taken from the reply to one
  question now fills only an item related to the one asked (the same pack module) or one the reply names by
  its own terms (`item_vocab`); an "unknown" (or a "Bilmiyorum" option) needs the item named, and a number the
  asked number item reads is never a second unit-bearing item (`item_mentions.reply_fact_drop`, metric
  `onvizit_api_reply_facts_dropped_total{reason}`). The medicines answer "tansiyon hapi. adini bilmeyrum
  dedim …" and the allergy answer "alerji yok bilmemek" no longer create "Kan grubu: Bilmiyorum", and the
  height answer "bir yetmiş beş" no longer creates "Kilo (beyan): 75 kilogram". The extraction guards also
  treat a "Bilmiyorum" option as an "unknown" and drop a height's centimetres offered for another number.
- The medicine list keeps the drugs of every clause (m3): "her gün aspirin bi de ağrı kesici içiyorum, şeker
  hastasıyım metformin kullanıyom" no longer stores "aspirin, ağrı kesici" without metformin
  (`narrative_fill.merge_medicine_text`, in the extraction lane and again in the API).
- End-check edits keep detail their code cannot hold (M3): "evet kirk senedur iciyrum" (smoking `current`),
  "haftada 3" (`weekly`) and "evet zikzak ışıklar" (yes) are applied with `noted: true` and the patient's
  words as the vaulted note (`fact_decided.note`, evidence kind `note`), shown to staff in the staff summary
  (`note_tr`, "Hastanın sözleri: …"). Words with no yes/no reading and no item term ("zikzak ışıklar"
  alone) still need clarification, as unrelated words never confirm a fact. The onset row of the summary reads "2 ay
  önce" when the same answer recorded its amount and unit (display only; nothing new is filled).
- The complaint text (m4): greetings with a particle ("merhaba ya …"), the closings "şükran"/"şukran",
  "teşekkürler", "sağ olun", and a stated fear at either end of a turn ("bu tümör mü?", "ben korkmak yani")
  are left out; a later turn whose words only name items the same turn filled ("tansiyonum var") is not
  appended. A stated fear goes to a staff-only handoff line, `handoff.concerns` ("Hastanın endişesi"), shown
  on the RED staff block and in `GET /staff-summary`; never patient-facing.
- Dialect multiple choice (M5): "bogrum ile sol kol" gives Göğüs and Sol kol (was a confident `[sol_kol]`),
  "sikisiyi dedim" gives Sıkıştırıcı. The option reader matches a dropped-vowel stem ("göğsüm") and a verb
  stem of a derived option ("sıkış-" → "Sıkıştırıcı"), also after the dialect normaliser; a multi-choice
  reading is `confident` only when every option was said in full and no other content word is left over.
- Normaliser (m5): "bogrum"/"bogrumda" → "göğsüm"/"göğsümde", "dakka(da)" → "dakika(da)", "iciyrum" →
  "içiyorum", "diyecum" → "diyeceğim", the Karadeniz "-iyi" → "-iyor" on verb roots ("oluyi", "gidiyi",
  "ağırlaşıyı"), and a word typed with only some Turkish letters ("agrı" → "ağrı"). Eval rows `nt-75` …
  `nt-83`, `nk-25`, `nk-26`; gold `nt-70` changed (`evals/datasets/CHANGES.md`).
- Repeated questions (live simulation round 3, 2026-12-11: M4/R2-M3, M5, M6/R2-M4, m1, m2). The decision
  tables gain a `dedupe` section (drafts, **await clinical review**, every table now 0.1.1); the API writes
  its outcome into the log after every step, whatever `ONVIZIT_DECISION_MODEL` says, so replay never reads a
  table (P15). New engine event `item_covered { item_id, by, rule }` waives an item another answer covers
  (never a red flag, a derived item or a RED/YELLOW input; `by` must be answered or told with a definite
  value); `facts_extracted` takes `origin: "implied"` for pending facts a table implication states (P2).
  - M4: `pain_score` is not asked once `severity` is known and the complaint is pain (a pain word in the
    story, or the department's pain item "yes"): one severity in the record, no contradicting 0 and 6.
  - M5: kardiyoloji `pain_qualities` ↔ `cp_character` (the same question) cover each other;
    `chest_pain_present = yes` implies a pending `pain_sites` "Göğüs" (joined with sites the story named),
    `cp_trigger = exertion` a pending `pain_frequency` "Gelip gidiyor"; nöroloji `headache_present = yes`
    implies `pain_sites` "Baş".
  - M6: the story cue fill also names `headache_present`, `fever_present`, `child_fever` (third person
    only in pediatri), `cp_radiation` (arm/jaw) and the red flag `sudden_one_side_weakness` ("elim
    tutmadı", "bardağı tutamadı"), which stays urgent and asked directly (P6/P9). An item asked directly
    although told now carries `question.told` (signed label and value); the booth says "Anlattıklarınızdan
    not aldım: … Önemli olduğu için bir kez daha soruyorum." before the signed question. "mafi" denies a
    clause and "yokuşta" no longer does.
  - m1: `order_last: [severe_bleeding]` in every table: the universal bleeding screen after the
    department's red flags (still always asked, P6).
  - m2: dahiliye `chronic_illness` is ordered after `chronic_conditions`; a general "no" first still leads
    to the explicit list. (Its cover was removed again in 0.1.2, see E8 above.)
  - Proposals that need a signed pack change (not made): a signed "en kötü olduğunda" peak-pain item, or
    dropping `pain_score` from `common.yaml` in favour of `severity` for pain complaints; making
    `severe_bleeding` conditional (not asked when `blood_vomit_stool = no` and the complaint is not trauma)
    needs a P6 amendment and pack sign-off; a signed "Söylediğiniz: … doğru mu?" confirmation template for
    told red flags in place of the booth catalogue lead-in.
- Reply polarity safety (live simulation round 3, 2026-12-11; deterministic, no model, P2):
  - C1: "ateş mafi" was offered as "Evet". "mafi", "mafiş", "ma fi", "yoktur" (and "mevcut değil") are a no in
    both readers; the keyword fallback (`interpret_answer`) no longer offers "yes" for the item's own word beside
    words it cannot read: a yes needs a yes word or the item named with an affirmative verb.
  - C3 (regression that delayed a TIA RED by a turn): an explicit yes with "geçti/bu sabah/dün/düzeldi" to a
    past-event or red-flag question ("evet dedim ya, sağ elim bu sabah. ama geçti") is a checked yes.
    "hayır, şimdi yok" still abstains (`past_event`) and "hayır hiç olmadı" stays a no.
  - C4: a no followed by "sadece/ama/ancak/yalnız" never gives a confident no: with the item affirmed ("yok,
    sadece merdivende sıkışıyor") it is a checked yes, with only an affirmative verb ("yok ama yokuşta
    ağırlaşıyor") an `episodic` abstention; the keyword fallback offers nothing for it.
  - M7: replies are split into clauses (". , ? ama ancak"); when the whole reply gives no reading, the clause
    that names the item (else the first) decides, checked, if the others agree or are about something else
    ("yok yok, kan mafi. ama gözüm biraz bulanık olmak bazen" → no). "bazen" about the item still abstains, and
    a clause that affirms something never yields to a no.
  - M8: hedges ("herhalde", "galiba", "belki", "sanırım") lower a stated yes/no to `needs_check` instead of
    turning it into a confident "unknown"; "sanmıyorum", "sanmam", "zannetmem" are a checked no.
  - Correction intent: `POST …/interpret` returns an optional `correction: {item_id, value}` when the reply
    restates the answer to a yes/no item answered earlier ("ne ateşi? ateş yok dedim" at a later question;
    `understand(..., answered=...)` → `corrects_item`). It is surfaced only, never applied to the record, and
    the reply is then no answer to the current question. patient-web parses and ignores it for now
    (follow-up: offer the end-check edit for that item).
- End-check edits never make the record worse (live simulation round 2, 2026-12-11, R2-M1). A multi-choice
  edit adds to the fact's previous options unless a removal word is said ("değil", "yok", "çıkar", "hariç"):
  "bel, sag bacak, sag ayak" keeps the earlier sites, and a migraine's `[throbbing, nausea]` no longer loses
  throbbing. Words no option explains are returned (`edit_results[].unmatched`) and kept with the answer as a
  vaulted note (`fact_decided.note`, summary evidence kind `note`), never silently dropped. A yes/no edit is
  read by `understand` only ("su an yok, merdiven cikinca oluyi" is no longer "no"); when it abstains, the
  item's own term gives "yes" with a note, else only that fact needs clarification. The all-or-nothing
  `422 edit_not_understood` for unreadable words is replaced by per-fact `edit_results` (`applied` /
  `needs_clarification`): readable decisions are recorded, an unclear fact stays pending. A typed value that
  does not fit still fails the call with `422`. The patient booth reads the results back ("Şöyle anladım: …")
  and reopens the check for an unclear fact. Deterministic reader: `onvizit_protocols.edit_reading`.
- "Bilmiyorum" no longer fills unrelated items (R2-M2): the extraction guards treat "unknown" like "no" (the
  item's term in the uncertain clause, one span backs at most one "unknown", never on a red flag;
  "bilmiyorum alerji. yok galiba" filled six items). A reply never fills "no"/"unknown"/"none" for an item the
  narrative told positively ("tuvalet çok gitmek"), read with `onvizit_protocols.item_mentions` (clause
  helpers over the one item-term table, `item_vocab`).
- What an answer already says is not asked again (R2-M7, deterministic, engine): a confirmed
  `heart_history`/`chronic_conditions` answer naming hypertension or diabetes gives pending "yes" facts for the
  single items, "Hiçbiri" pending "no" facts (`origin: "implied"`, checked at the end, never direct answers,
  P2); a contradicted pending fact (diabetes "Bilmiyorum" against "Hiçbiri") is superseded and a contradicted
  "yes" flagged `conflict`. In pediatri a story with "oğlum"/"kızım" fills a pending child-sex fact.
- Reply reading (sim review r2, R2-C1): a deliberate "no answer" from the deterministic reader is now typed
  and final. `POST …/interpret` returns `abstain` (`symptom_negation | episodic | said_before | past_event`)
  with no candidates and asks neither the model lane nor the keyword reader, which read the bare "yok" in
  "dedim ya merdiven çıkınca sıkışıyı. şu an yok" as "no chest pain". Better still, an item term in an
  affirmative verb form whose only negation is "şimdi/şu an … yok" is a checked yes. The item-term table
  moved from the inference guards to `onvizit_protocols.item_vocab` so both use one source (leg weakness and
  tingling terms added); the interpret lane drops a "no" whose negated clause names no item term.
- Why-asked with an answer (R2-C3): "yok. ne alakası var" and the other quoted replies keep their checked
  answer next to `intent: why_asked`; the booth gives the reason and offers "Yani hayır, doğru mu?" (taken on
  an explicit "Evet, doğru"; "Hayır" asks again) instead of repeating the question.
- Past-event questions (R2-M6): "hayır, şimdi yok" to "… oldu mu?" (and red flags not asked about "şu an")
  is an abstention, never "no"; "hayır hiç olmadı" stays a no.
- Dialect yes (m1, m2): a leading "he/hee/hı" with more words and no negation ("he biraz nefesum da
  daraliyi"), and an item-term stem in a non-negated verb form ("sag ayak uyusuyo dedim ya"), are a checked
  yes. Eval gold: `sim-01`, `sim-02` move to the rules layer; new cases `r2-01` … `r2-11`
  (`evals/datasets/CHANGES.md`).
- Staff handoff (sim review r2 2026-12-11, R2-C2/C3): staff now see what the patient told in the story instead
  of "Sorulmadı". New engine `staff_summary(state)` (the patient summary with
  `told=told_from_pending(pending_confirmations)`, Turkish) and `red_trigger(state)`. New staff endpoint
  `GET /sessions/{id}/staff-summary` (staff JWT, audited `session.staff_summary_viewed`), and on RED
  `SessionState.red.staff_handoff`: the RED rule and its items, the complaint, medicines, age/sex, every told
  fact marked "Hasta anlattı (doğrulanmadı)", the red-flag mention that closed the story, and conflicts (a
  red flag told in the story, then answered "Hayır"; triage unchanged, P2). The booth's RED takeover shows the
  handoff in its Turkish staff block. The patient's `/summary` and its `document_hash` are unchanged. New
  static staff labels (Turkish, not patient-facing) are pending clinical review.
- Severity about now (sim review round 2, R2-M3): for a scale whose signed question asks about the present
  (`severity`, "Şu anda ne kadar şiddetli?", or any question saying "şu an(da)"/"şimdi"), the deterministic
  reader binds each number to its clause and offers the now value first, the peak after it ("simdi yok ki.
  0. merdivende olunca 5 6 olur" → 0, 6, 5; "su an hafif 2 falan ama agri tutunca 8 9 oluyo" → 2, 9, 8; all
  checked). Other scales (`pain_score`) keep the highest first. Eval gold `sim-10`, `sim-11` updated; new
  `r2-sev01` … `r2-sev03`.
- Story cue fill (R2-M4): items that gate a module or a rule are filled from the story's own words when the
  model found nothing for them — `chest_pain_present` ("bogrum sikisiyi"), `smoking` ("40 yildur sigara
  icerum" → current), `leg_weakness`/`numbness_tingling` ("sag ayak uyusuyo"), `urination_change` ("cok
  tuvalete gitmek, gece kalkmak") and `pain_sites` body words with a pain word — as pending `needs_check`
  facts (`filled_by: "narrative_text"`) in the turn's `facts_extracted` event (P2, P15). Never with a
  negation in the clause, never for someone else, never a red flag, only the department's pack items. The
  item stems now live in `onvizit_protocols.item_vocab` (`ITEM_SYNONYMS`, with the stricter `CUE_STEMS` subset).
- Complaint (m4): greetings, thanks and identity notes ("merhaba", "ben Suriye", "Türkçe az biliyor",
  "torunum getirdi", "sağolsun") are left out of the filled complaint; every story turn the model kept no
  complaint for is joined into it, in standard written form; a pending fact's `value` never shows a `txt_`
  vault reference (joined fragments are resolved like `value_tr`).
- Post-confirm questions (m8): a pending story fact (e.g. `pain_present: "yes"`) switches on the module its
  trigger opens for planning only, so the pain questions come before the end check, not after it. It never
  covers an item or reaches triage (P2); urgent items and conflicting facts are excluded.
- Display normaliser (m3): no vowel-harmony rewrite when the typed rounding disagrees with the stem
  ("nefesum", "dedum", "bayilmadum" stay as typed instead of "nefesüm"); Karadeniz forms mapped ("dedum" →
  "dedim", "sikisiyi" → "sıkışıyor", "geciyi" → "geçiyor", "iceyrum" → "içiyorum", "bilmeyrum" →
  "bilmiyorum", "olmadum" → "olmadım"); "tip" stays "tip" unless "fakültesi", "merkezi", … follows.
- End check (sim review 2026-12-11, C1): confirming the end check no longer fails with `409
  invalid_transition` when the story told an item more than once (three complaint fragments, "ağrı var" twice).
  The engine folds later story facts for an item into the first pending one, so the patient checks one fact per
  item: complaint fragments are joined in order, and a decision on a fact already settled earlier in the same
  batch is a recorded no-op instead of a rejection that rolled back the whole batch. Replay stays deterministic
  (P15) and only confirmed facts reach triage (P2).
- Conflicting story facts (M1): a later "şimdi ağrı yok" never overrides an earlier "ağrı var". Rule
  (deterministic, documented in `docs/contracts/api.md`): yes/no keeps a "yes" told in any turn, a multi choice
  is the union, a single choice or number keeps the first value, a definite value replaces "unknown".
  `pending_confirmations[].conflict` marks a fact whose turns disagreed.
- Confirmation edits (C2) in the patient's own words ("2 ay önce", "gogus ve sol kol", "Hayır, düzenli ilaç
  yok") are read like answers by the deterministic reader (`understand`, then the keyword reading); an onset
  edit fills its derived unit and amount by the answer rule (`fact_decided.related`). Every edit is read before
  anything is written; an edit that still cannot be mapped is `422 edit_not_understood` naming `fact_id` and
  `item_id` (tr/en/ar/ru message), and the batch can be sent again.
- Red flags in the story (C5): the decision-table alert match now runs on every narrative turn, not only
  during the AI wait, and an extracted "yes" on a red-flag item counts too; either ends the narrative
  (`closed_reason: "red_flag"`) so the red-flag questions come next. Draft alert cues added (still `status:
  draft`, pending clinical review): melena "kapkara", "kömür gibi", "kara dışkı", "simsiyah", "siyah kaka"
  (gastroenteroloji, dahiliye); one-sided weakness "elim tutmadı", "tutamadı", "bardağı düşürdüm"; speech
  "peltek", "dilim ağırlaştı", "konuşmam bozuldu" (noroloji).
- The narrative block shows the signed limits (`max_turns`, `time_left_s`) before the first turn (m3), and a
  red flag told in the story is `covered` with status `will_ask` (it is still asked directly) instead of
  `pending` (m4).
- Extraction no longer invents facts (live simulation 2026-12-11, review C7, C8, C9, M6). New deterministic
  guards in `services/inference/.../lanes/guards.py` run after the answer-support and polarity checks, for
  narrative and reply facts alike: a "no" (or multiple-choice "Hiçbiri") needs one of the item's own terms
  (label words in every language, or a listed synonym) in the negated clause, and one quote span backs at
  most one "no" ("Çok değil ama" gave eight, "yok, mafi kan" six); a "yes" needs an item term in its quote
  (palpitations from "merdivende sikisiyi"); a red-flag item is never answered "no" from text; a fact whose
  clause has a kinship subject is dropped ("babam şeker hastası, insülin yapmak"; pediatri keeps "oğlum",
  "kızım"); a Turkish free-text value is `normalise_tr` of the patient's quote unless the model's value is
  the patient's own words with the same polarity ("burnu akiyo" is no longer stored as "burnu akmıyor").
  Drops are counted per guard in `onvizit_inference_extraction_dropped_total{reason}` (`red_flag_no`,
  `no_without_item_term`, `yes_without_item_term`, `no_span_shared`, `other_person`,
  `free_text_negation_flip`); replaced free text in the new
  `onvizit_inference_extraction_replaced_total{reason="free_text_rewrite"}`. No text is logged. Eval gold:
  15 red-flag "no" facts moved to traps, seven `sim-` negative cases added (evals/datasets/CHANGES.md).
- Deterministic reply reader (`onvizit_protocols.understand`), from the 2026-12-11 live simulation:
  - A negated verb that is the symptom is never read as "no" ("sabah sağ elim tutmadı", "nefes alamadım",
    "konuşamadım", "geçmiyor"): it is a checked yes with an explicit yes, otherwise no reading (the model
    lane or a clarify takes over). A described event with "şimdi/şu an/artık … yok" or "geçti" is no
    answer either; a bare "şimdi yok" is a checked no. "dedim ya / söyledim / yazmıştım" with more
    content is checked, never confident.
  - One-word intent phrases match only the exact word (+ suffix): "kusmadım" was read as the repeat
    phrase "duymadım". A clear yes/no said with "why are you asking?" ("yok. ne alakası var") now
    returns the answer (checked) and the intent together.
  - "bazen", "arada (bir)", "ara sıra", "ihtiyaç olunca" and hearsay ("diyorlar", "diyolar",
    "söylediler") are a checked yes. A multi-choice option is found by a word only it has
    ("tansiyon dedim ya. başka yok" → Yüksek tansiyon, "yük kaldırmak" → Bir şey kaldırmak), checked.
  - Several numbers on a scale ("şimdi sıfır, merdivende beş altı", "şu an 3 ama atak olunca 8-9")
    offer the highest first, checked; a number with a hedge or a "yok" is checked. Explicit ranges are
    unchanged.
  - Golden cases for every quoted reply in protocols tests and `evals/datasets/answers_tr.yaml`
    (`sim-01` … `sim-19`; the answer set now takes `department` and values together with an intent).
- The API image now carries `content/interview/` (the signed narrative limits, 4 turns / 180 s). Without it the API fell back to a single-turn story, so the booth moved to questions after the patient's first sentence. A test checks that the image copies every content folder the API reads, and a missing policy now logs `narrative_policy_missing`.

### Added
- Staff/clinician summary status `told_unconfirmed` (`onvizit_schemas.ItemStatus`): with
  `build_patient_summary(..., told=told_from_pending(state.pending_confirmations))` a fact the patient
  told but has not confirmed shows "Hasta anlattı (doğrulanmadı): <değer>" instead of "Sorulmadı", and
  never enters the read-back. The patient's own summary is unchanged (no `told` argument).
- Booth voice is interruptible (owner: "the voice should be disruptable and have an orb"). Barge-in:
  the booth's speech stops at once when the patient taps anywhere in the conversation or on an option,
  starts typing, presses the mic, or starts speaking (first recognised words from the STT socket, or the
  mic level above `VOICE_LEVEL` for ~180 ms). Latest-wins is unchanged.
- Voice orb redesign (`VoiceOrb`, packages/ui): a calm living glass sphere with clear states (idle
  breathes; listening swells with the mic level; thinking turns faster; speaking swells with the
  playback level read by an `AnalyserNode` on the audio element's captured stream, so playback itself is
  untouched). In the chat it sits above the composer (`OrbDock`); while it speaks it is a button
  ("Konuşmayı durdur") and a tap stops the voice. Its state is announced politely in tr/en/ar/ru. Under
  reduced motion nothing moves: only the state colour and a state icon. Booth messages carry a small orb
  + name row (idle avatars never animate).
- Warming hold (GPU): `SessionState.ai = {state: "ready"|"warming"|"unavailable", eta_s}` is read when the
  api sends it (optional; an older api or an unreadable value is ignored). While `warming` on the opening
  story the booth shows a calm hold ("Sizin için hazırlanıyoruz…", "Yaklaşık 5 dakika"; tr/en/ar/ru),
  polls the state every 3 s and goes on by itself when `ready` (or `unavailable`). The patient can
  already speak or type: it is posted as narrative (the server queues it) and acknowledged without
  echoing the words. Nothing is spoken during the hold. The e2e fixture api mocks it (`ai`, queued
  narrative).
- packages/ui tokens: conversation canvas stops (`--c-chat-sky/-mist/-dawn`), chat glass
  (`--c-glass-chat`, `--c-glass-tint`), squircle radii and shape (`--r-squircle-sm/md/lg`,
  `--squircle-shape`, `.squircle*` utilities), layered elevation (`--elev-1…3`) and the glass highlight;
  mirrored in `tokens.ts` (`squircle`, `glass`) with AA pairings for every text over every gradient stop.
### Booth voice: Derya on eleven_v4, natural pace; rank planner on
- TTS voice is now Derya (native Turkish, NNn9dv8zq2kUo7d3JSGG, owner's pick) on `eleven_v4`, with `language_code`
  per request. Only stability (0.5) and similarity (0.75) are sent and fingerprinted: v4 has no style, speed or
  speaker boost. All booth clips are re-rendered with the new voice.
- Clips play at their natural speed (was 1.15x): Derya already speaks at that pace, and time-stretching sounded
  mechanical.
- The background rank planner is on by default (`ONVIZIT_RANK_PLANNER=on`): live eval 0.83 accuracy vs 0.69 for
  ranker.v1, informative 0.94, no timeouts.
- Onset pack revision 6 (from #35): one onset question, unit and amount derived from the answer.

### Fixed
- The booth no longer asks "Sizi bugün buraya ne getirdi?" right after the patient told their story
  (staging: "basim catliyo" was noted, then the complaint question came first). When extraction gives no
  `chief_complaint` fact (no facts, inference down/cold, no AI consent, ASCII Turkish), the API fills it from
  the patient's own words of the first narrative turn with text (`onvizit_protocols.narrative_fill`): a
  pending `needs_check` fact in the same `facts_extracted` event (`run_id: null`), checked in the single
  batched check (P2) and replayed the same (P15); rejected, the item is asked as usual. Same item id in
  `common.yaml` and `common_cocuk.yaml`. Pending facts in `SessionState` now carry `confidence` (as the
  contract already said) and show vaulted free text as the patient's words.

### Changed
- Booth chat restyled in liquid glass (owner: "more Apple Health-like, liquid glass and squircle"): a
  calm gradient canvas; booth messages as plain text (no card) with the question as the one large bold
  sentence; the patient's words in tinted glass; options as glass squircles in a frosted tray; the
  composer as a floating glass capsule with "+", mic and send; a glass "newest message" button when the
  patient scrolls back; the header progress (Anlatım / Sorular / Özet) as a glass segmented control.
  Squircles use `corner-shape: superellipse()` where supported (no mask: shadows and blur stay intact)
  and the large radius elsewhere. Solid fallbacks for reduced transparency, more contrast, forced colours
  and no backdrop-filter; logical properties throughout (Arabic mirrors). AA and axe clean.
- End-of-interview check reads everyday yes/no locally (`slangYesNo`, `lib/voiceMatch`): "he", "hee",
  "hıhı", "aynen", "tabi", "olur" → yes; "yok", "yoo", "hayır", "değil", "yok yok" → no; only for a whole
  reply of at most three words with no "ama"/"ancak" (a reply with a "but" never confirms the check).
  `/interpret` (409 outside the question screen) is no longer needed for it.
- Booth voice: every ElevenLabs request (pre-rendered clips and on-demand `/tts`) now pins the same
  calm `voice_settings` — stability 0.75, similarity 0.8, style 0, speaker boost on, speed 1.0 —
  with the fixed seed, so the tone no longer varies from line to line. Configurable with
  `ONVIZIT_TTS_STABILITY`, `ONVIZIT_TTS_SIMILARITY_BOOST`, `ONVIZIT_TTS_STYLE`,
  `ONVIZIT_TTS_SPEAKER_BOOST`, `ONVIZIT_TTS_SPEED` (validated ranges). The settings are part of
  a clip's identity (`settings_sha` in the manifest, a fingerprint in the clip store): a clip rendered
  with other settings is re-rendered, never reused, and `/tts` clip URLs carry `?v=<fingerprint>`.
  **The 283 committed Turkish clips are stale until re-rendered** (`clipbuild --dry-run`: 11,714
  characters; owner approves the spend, then `clipbuild --yes`). Until then `verify_manifest.py`
  warns; `--strict-settings` fails.
- Booth department picker (owner: "this branch selector is not nice"): one calm, searchable list
  (`DepartmentPicker`, apps/patient-web) replaces the row of department chips. Alphabetised in the
  session language's collation (Ç after C, Ö after O), a labelled search that folds diacritics
  ("cocuk" finds "Çocuk Sağlığı", "ic" finds "İç") and matches every word, large options (72 px) with a
  check and `aria-selected`, the booked department tagged "Randevunuz". One tab stop; arrows (left/right
  flip right-to-left, up/down move a row), Home/End, Enter/Space; ↓ from the search enters the list and
  Enter there picks the first match. Tokens and motion v2 from packages/ui, nothing moves under reduced
  motion. Strings in tr/en/ar/ru.
- Staff P2 (Hasta bilgileri): optional "Randevu bölümü" with the same picker; sent as
  `booked_department` (null when left empty, so the patient chooses). Shown only when the booth has a
  department list.
- Booth chat: the unused per-answer check card (`ConfirmCard`, ask/event `confirm`, `.pw-confirm`
  styles, `chat.confirmYes`, `booth2.checkTitle`) is removed; the one facts card at the end stays.
- e2e fixture api: `/interpret` answers `display` (recorded spellings, e.g. "basim catliyo" →
  "başım çatlıyor") and `yes_no` (whole-reply yes/no words only); new e2e tests for both, and for the
  picker (staff, patient, Arabic RTL, reduced motion; axe clean).
- Booth chat: no per-answer "Yani …, doğru mu?" loop. Typed or spoken answers (also needs_check ones)
  are taken at once with the small receipt ("Not aldım" or the normalised value, never the raw
  words) and checked once on the final summary; a red-flag item read from loose words is asked again
  with its options. Regression tests for the staging bugs (one bubble per turn, latest-wins voice).
- Booth chat: free text goes through `/interpret` too; the corrected text (candidate label, else
  `display`) is shown in the receipt and posted as `value`, the raw words only as `text`. A reply while
  a check is pending uses the api's `yes_no` ("he", "aynen", "yoo") and never answers the current question.
- Booth chat: the one end check (confirm after the questions, before the summary) lists narrative and
  reply facts (`origin: "reply"`) in the single batched card; nothing assumes a confirm right after the narrative.
- Booth motion v2 (motion2, designer P8/P10): new tokens `--ease-emph`, `--ease-exit`, `--blur-in`,
  `--rise`, `--stagger`, `--seq-gap`, `--dur-fade` and keyframes `ov-enter`/`ov-swap-in`/`ov-swap-out`/
  `ov-fade-in` in packages/ui (MOTION.md "Entrance, sequence and swap"); `--ease-spring` retired in the
  booth only; cards lead and their content follows, chips 40 ms apart (max 6); a tapped chip morphs into
  the patient's bubble (View Transitions, feature detected); readback rows tick as they are read (never
  gates signing); "İmzala" → "İmzalanıyor…" → "✓ İmzalandı" in place, then the signed view; the staff
  sheet enters and exits with `@starting-style` (keyframe fallback); intro steps crossfade; the done
  screen arrives one thing at a time and its countdown starts after it. Reduced motion: only ≤ 120 ms
  fades. No dashed borders, no confetti.
- Narrative-first (#32): the narrative composer stays open while `narrative.open`; covered items show as
  "✓" chips with "Bu kadar, başka yok" (`done: true`) and the remaining turns; answers carry the
  patient's own words (`text`); facts a reply filled show as "Cevabınızdan not aldım: …" and are checked
  in the batched card; `context.about_label` gets "{label} hakkında birkaç şey daha soracağım."
- Booth composer (designer P7): [+] [quiet field pill] [mic]. The "+" ("Diğer seçenekler") holds
  "A− | A+", "Sesli okuma" and "Bu soruyu geçeyim"; the chat header keeps only "Görevli çağır",
  "Yoruldum" and "Sustur" while speaking. The mic stays visible at rest (ink fill); the
  placeholder is text-2 (never text-3).
- One "doğru mu?" check, at the end. After the narrative the booth goes straight to the questions
  (`screen = question`); narrative facts wait in `pending_confirmations` with the reply facts (`deferred`,
  not asked) and are checked once, when the questions are done, before the summary. Once that check has
  begun it is finished first and no new reply facts are taken, so a rejected fact is asked once more and
  the flow ends (at most one extra pass; engine `final_check`, reply facts after it are rejected as
  `final_check_started`). Never deferred, asked directly and first instead: red flags, items a RED rule
  reads (pediatri's fever and age under 3 months) and items whose trigger opens red-flag questions
  (`SessionEngine.urgent_items`); a positive red flag is still RED on that answer (P10). YELLOW-only items
  wait for the end check (documented in `docs/contracts/safety-properties.md`). P2 unchanged; old logs
  with a check right after the narrative still replay. The property machine checks the new invariants.
- One onset question (SIGNOFF.md revision 6, signed off by `Vivax Teknoloji` on the clinical owner's
  instruction): `onset` asks "Şikâyetiniz ne zamandır var?" (help "Örneğin: dünden beri, 3 gündür, 2
  haftadır."), keeps its four chips and reads free answers ("6 gündür", "2 haftadır") with
  `onvizit_protocols.understand`. `onset_unit` and `onset_amount` are no longer asked: new DSL field
  `derived_from` (never active, eligible or planned; narrative and reply facts never fill it; compiler
  rejects modules, groups, red flags, triggers and precedence on it). `POST /answers` with the patient's
  `text` records the amount and unit those words state as `answer_recorded.related`, only when the
  deterministic reader's single reading equals the confirmed value; the summary still reads "6 gün önce".
  A new onset answer clears them. Old logs replay unchanged (asked unit/amount answers are still recorded).
  The booth sends `text` with an answer whose interpret candidate carried `related` values. `onset_detail`
  module, `t_onset_detail` and their precedence rows removed; en/ar/ru translations updated. 25 pack hashes
  change (`pediatri` unchanged; its child core never had the two questions). One Turkish clip to render
  ("Şikâyetiniz ne zamandır var?"); P11 stays red until it is.
- Narrative limits signed (`content/interview/SIGNOFF.md` revision 1, `Vivax Teknoloji` on the clinical
  owner's instruction): 4 turns / 180 s; production now runs the multi-turn narrative instead of a single
  turn.
- The booth pins `ranker.v1` (`ONVIZIT_PROMPT_RANKER=1` in `infra/compose/apps.yml`). In the live eval on
  2026-12-10, `ranker.v2` missed the 800 ms deadline on every case (p50 4.3 s, even with a 5 s
  deadline it timed out 83 % of the time), so every question fell back to static order. `ranker.v1` on
  the new 35-case set: top-1 0.80, informative 0.91, p95 446 ms.
- Clinical sign-off (SIGNOFF.md revision 5): `Vivax Teknoloji` signed off, on the clinical owner's
  instruction, the warm Turkish wording, the 26-department packs with their numbers, and the English,
  Arabic and Russian translations of the packs and UI phrases. Production can now start with all
  four languages without `ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS`.
- Booth voice plays 15 % faster (pitch kept): the default ElevenLabs pace felt slow. Playback-only, so
  no clip is re-rendered; one constant (`SPEECH_RATE` in `apps/patient-web/src/lib/speechRate.ts`).

### Added
- GPU readiness gate (API, inference). The on-demand GPU (cold start ≈ 8.5 min) is warmed early: in the
  background when staff create or resume a booth session, and by the new staff `POST /api/v1/booth/warm`
  (idempotent, throttled by `ONVIZIT_AI_WARM_INTERVAL_S`, no patient data). `SessionState.ai` =
  `{ "state": "ready|warming|unavailable", "eta_s": int|null }` from inference's GPU status (now with
  `eta_s` and `cap_reached`; `ONVIZIT_GPU_COLD_START_TYPICAL_S`, default 510), cached
  `ONVIZIT_AI_STATUS_CACHE_S` seconds. While warming, a session with AI consent waits at the opening
  narrative (engine events `ai_wait_started`/`ai_wait_ended`): turns are kept and extracted, in order, once
  the AI is ready (`narrative.queued`); after `ONVIZIT_AI_MAX_WAIT_S` (default 900) or when unavailable the
  deterministic fallback runs. Staff override `POST /api/v1/sessions/{id}/ai-wait/skip` (audited
  `session.ai_wait_skipped`). A red-flag mention during the wait ends it and the narrative at once
  (`closed_reason: "red_flag"`). Wait time never counts against the narrative or session time budgets.
  Metrics `onvizit_api_ai_wait_total{outcome}` and `onvizit_api_ai_wait_seconds`.
- Decision model (`onvizit_protocols.decision_model`, `ONVIZIT_DECISION_MODEL=on|off`, default off; on in
  compose and tests; `ONVIZIT_DECISION_DIR`): a deterministic Bayesian expected-information-gain question
  selector over per-department tables in `content/decision/<dept>.yaml` (26 departments; **draft — pending
  clinical review**, sources listed per table). Precedence: red flags/urgent mentions, then the decision
  model (rank-planner hypotheses boost matching priors), then the rank planner/ranker, then static order.
  `question_presented` carries `chosen_by: "decision_model"` and `decision_trace`; settled optional T2
  questions end with `finish_early_requested { reason: "decision_model" }` (not counted as patient
  fatigue). Metric `onvizit_api_decision_model_total{outcome}`. The onset said in the story ("iki gündür",
  "dün akşam") is filled as a pending fact (`onset`, and `onset_unit`/`onset_amount` for a whole-number
  duration) and not asked again.
- Decision eval (`evals/decision`, `evals/tests/test_decision.py`): 16 next-question cases (top-3 accuracy
  0.875) and 12 scripted patients through the real engine, mean questions to the stop 22.25 → 20.25 with
  the same triage; results in `evals/results/2026-12-11-decision.json`.
- Wording proposal for speech (proposal only, not signed; no pack or phrase changed):
  `docs/review/wording-proposal-2026-12.md` and its machine-readable `.yaml` rewrite the Turkish pack texts
  and booth phrases for natural spoken Turkish (TTS prosody, numbers as words, no noun chains), with a
  meaning-change risk per row and the red flags that must stay explicit yes/no.
  `scripts/apply_wording_proposal.py` applies the YAML after clinical approval (dry run by default; `--apply`
  bumps the changed packs' version and lists the new hashes as pending re-signoff in SIGNOFF.md, never signs).
- Booth chat (owner feedback): one card per assistant turn with one "Tekrar dinle" (splits only over
  320 characters); direct answers (exact option, yes/no word, number, or interpret `confident`) taken
  at once with a "✓ Not aldım" receipt and a quiet "Düzelt"; needs_check answers in one "Doğru anladım
  mı?" card; narrative facts in one batched check card ("Evet, hepsi doğru", per-row "Düzelt" /
  "Bunu söylemedim") sent as one confirmations call.
- Booth guide replies from app i18n only: "ne demek", "neden soruyorsunuz", "tekrar", "görevli
  çağırın", "yoruldum" and the interpret `intent` (incl. `off_topic`) never count as answers; rotated
  brief acks; onset context after a multi-select; `context.about_label` lead-ins; a roomy narrative
  composer and "Başka eklemek istediğiniz bir şey var mı?" after each narrative turn.
- Speech "latest wins": a new turn or any answer stops playback, empties the queues and aborts
  in-flight TTS; the patient's raw words are never sent to TTS.
- "Önvizit yazıyor" is a 40 px AI orb (`VoiceOrb variant="mini"`, static under reduced motion, an
  outlined circle in forced colours) with a visually hidden status label.
- "A− | A+" text-size pair in the header; each end is aria-disabled.
- Background rank planner (`ONVIZIT_RANK_PLANNER=on|off`, default **off**; production turns it on after
  the live eval): the ranker.v2 hidden differential moves off the 800 ms question path. New inference
  endpoint `POST /internal/rank/plan` (prompt `rank_plan.v1`, deadline `ONVIZIT_RANK_PLAN_DEADLINE_MS`,
  default 15 s) returns up to five short hypothesis labels and a score `{item_id, value 0..1,
  discriminates}` for every eligible item; the model writes a compact index form (one-digit values, no
  prose, `max_tokens` 100 + 24 per item, measured against the longest valid output with the fake model)
  after a fixed prompt prefix for vLLM prefix caching. services/api fires it without waiting after each
  answer, reply facts, the end of the narrative and confirmations, caches it in memory per session event
  version, and at question time picks the highest-scored item of the frontier slice deterministically
  (`onvizit_protocols.rank_plan.plan_pick`) when the plan is for the current version or the previous
  step with all its items still eligible; otherwise ranker v1 as before, then static order. The pick is
  recorded as `chosen_by: "ranker_plan"` with the plan in `ranker_reasoning` (replay never recomputes
  it, P15); hypotheses never reach logs, metrics, the summary or the UI (P1). New counter
  `onvizit_api_rank_plan_total{outcome}`. Evals: planner mode (`run_ranker_plan`; `python -m
  onvizit_evals.evaluate --ranker-only` reports v1 and `ranker_plan` accuracy, informative rate, plan
  latency p50/p95 and completion tokens side by side).
- Deterministic Turkish normalisation of patient free text (`onvizit_protocols.normalise_tr`, no model, no
  GPU, no new dependency): letters restored and clear spoken forms written out ("basim catliyo" → "başım
  çatlıyor", "nefes alamiyom" → "nefes alamıyorum", "gelcem" → "geleceğim", "bi" → "bir", "yokmu" → "yok
  mu"). Our own lexicon approach: the words of the signed Turkish content (`normalise_tr_lexicon.txt`, built
  by `build_lexicon`) plus curated medical/everyday words and verb roots, stem + suffix chain with vowel
  harmony and consonant softening; a folded form with two readings ("su"/"şu", "kasim") and anything it is
  not sure of stays as typed; digits, negations and English sentences never change. A `free_text` answer
  (`POST /answers`, and its correction) is stored in this form for the summary, read-back and TTS, with the
  verbatim words vaulted as the answer's quote (`answer_recorded.quote`, what extraction reads). Interpret
  returns `display` (the reply normalised) and, for `free_text` items, normalised candidate values (a model
  value in proper spelling is kept; `quote` stays verbatim). Eval set `evals/datasets/normalise_tr.yaml`
  (90 rows, 22 must-stay-unchanged) with `score_normalise`: word accuracy 1.0 on the set; 0.956 on a
  30-phrase held-out check, where every miss was a word left as typed.
- Slang/colloquial yes-no in the deterministic reader: "he", "hee", "hı", "hıhı", "aynen", "tamam", "evt",
  "eveet", "doğru", "öyle" (and ASCII forms) are yes; "yok", "yoo", "yo", "hayır", "değil" are no. "he" is a
  yes only at the start of a short reply, never inside a sentence; ASCII "hi" stays a greeting.
  `understand.yes_no_reply(text)` reads a whole reply that is only yes/no/unknown, and interpret returns it
  as `yes_no` so a "he" to "Yani …, doğru mu?" is a confirmation, not a free-text answer (regression).
- Deterministic answer reader before the model (`onvizit_protocols.understand`), so short typed or
  spoken answers work with the GPU cold and without Turkish letters or with small typos ("6 gunderu
  var" → "Birkaç gün önce"). Turkish İ/ı and diacritic folding on input and option texts; typos at edit
  distance ≤1 (≥4 letters) / ≤2 (≥8 letters); durations in tr/en/ar/ru mapped to the onset options
  (under a day → today, 1–6 days → few_days, 7–27 days → weeks, 28 days or more → months) with the
  amount + unit offered for `onset_unit`/`onset_amount`; colloquial yes/no/unknown ("evt", "hı hı",
  "yoq", "bilmiyom", "ağrım yok"); numbers, scale ranges ("8-9 arası" → ask), weight and height.
  The interpret endpoint calls the model lane only when this finds nothing; with the model down it
  still asks again as before. Interpret candidates now carry `confidence` (`confident` |
  `needs_check`) and `related` values; the response carries a meta `intent` (`why_asked`,
  `not_understood`, `repeat`, `call_staff`, `stop`, `off_topic`) that is never an answer.
- The booth's own yes/no matcher folds diacritics and treats "ne alakası var", "ne demek", "?" and
  the like as "not understood", never as a yes to a "Yani …, doğru mu?" read-back.
- Narrative-first interview (backend and protocol): the narrative takes several patient turns
  (`POST /narrative` with `text` per turn and/or `done`; "Başka yok"-style replies end it), with facts
  extracted after each turn and `SessionState.narrative.covered` listing the items covered so far. It ends
  on done, the signed turn limit or the signed time limit (`content/interview/narrative.yaml`, 4 turns /
  180 s, signed in `content/interview/SIGNOFF.md`, see *Changed*; production kept a single turn until
  signed). Any question-phase reply (`POST /answers` `text`, or a free-text answer) fills other items it
  mentions as pending facts (`origin: "reply"`, `confidence: "needs_check"`, `SessionState.deferred`): not
  asked again, confirmed in one batch at the end, never red flags (still asked directly). Follow-ups after
  the narrative: red flags and required T0 first, then gaps in the same section or module as what the
  patient described, then the rest; `Question.context` gives the signed label of the related fact for a
  templated lead-in. Fatigue counts only questions actually asked. P2/P3/P6/P10/P13/P15 hold (state
  machine extended with narrative turns and reply facts).
- Ranker v2 wiring in services/api: the rank request carries `candidates` (`item_id`, signed `label_tr`,
  `precedence` 0/1/2 from the engine's follow-up groups) and a context of signed labels and coded values
  (`answers`, `facts`, `asked`; free text never sent). The engine accepts a pick only inside its first
  group, else static order (also on non-200 or a missed deadline). The ranker's `reasoning` is stored only
  as `ranker_reasoning` in the `question_presented` event (ignored by replay); never logged, measured,
  summarised or shown.
- Question-quality review (proposal, nothing signed or changed in the packs):
  `docs/review/question-quality-2026-12.md`: item-by-item findings for genel/common, dahiliye,
  kardiyoloji and ortopedi, the onset merge into one free-duration item, a fatigue cap of 15, and warmer
  narrative opening and continuation prompts.
- LLM lane accuracy (offline; live re-run pending): extraction prompt `extraction.v3` (questions,
  conditionals and other people's symptoms are not facts, no unmentioned items, rash ≠ allergy,
  vomiting ≠ nausea, generic `pain`, main complaint in the patient's words, free-text values in proper
  Turkish orthography with verbatim quotes), `ranker.v2` (hypothesis-driven: a hidden differential
  of up to five working hypotheses, each candidate scored by how well it splits them or rules a
  dangerous one in or out; the pick stays inside the eligible slice and the frontier's precedence,
  never an answered item; hypotheses are internal only and returned to services/api solely for
  storage with the ranker event) and `summary.v2` (cross-referenced
  item ids, natural wording for "Bilmiyorum"). Previous versions stay available via
  `ONVIZIT_PROMPT_<LANE>=v<N>`.
- Extraction polarity check: a yes/no "no" needs a negation and an "unknown" an uncertainty cue in the
  quote, in the session language; drops counted as `no_without_negation` / `unknown_without_uncertainty`
  in `onvizit_inference_extraction_dropped_total`. Triage is unchanged (LLM facts are still only
  proposals the patient confirms).
- Ranker eval: 18 new cases where the most informative next question is clear, and an
  `informative_rate` metric next to top-1 accuracy.
- Eval sets: 23 hard precision cases (`evals/datasets/extraction_hard.yaml`, tr/en/ar/ru and Turkish
  typed without Turkish letters); gold labels made consistent with the extraction rules, every change
  listed in `evals/datasets/CHANGES.md`.
- Chat interview polish: a recording capsule (cancel, visible "Dinliyorum…", timer, live waveform,
  larger confirm), one mic⇄send button, dashed example chips ending in "Başka bir şey", long
  assistant turns as short bubbles with the closing question in bold, shimmer "thinking" text, a
  section eyebrow with "n / N" in the header, and "Neden soruyoruz?" when a question carries a reason.
- Patient sessions in Turkish, English, Arabic (RTL) and Russian. Staff pick the patient's language;
  staff screens stay Turkish. Translations are AI drafts (`content/packs/i18n`), offered only with
  `ONVIZIT_BOOTH_LANGUAGES` and, until clinically signed off, `ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS`
  (refused in production). Triage runs on answer codes only, so it is identical in every language.
- Chat-style interview replacing the per-screen flow: spoken assistant bubbles with replay, one
  composer for voice and typing, open questions with optional example chips ("Bilmiyorum" always),
  "Yani …, doğru mu?" confirmation cards, collapsed fact cards with in-place "Düzelt", onboarding.
- `POST /sessions/{id}/staff-call` ("Görevli çağır") and `PUT /sessions/{id}/answers/{item_id}`
  (corrections re-run the engine; a correction never clears RED).
- `GET /booth/languages`, `GET /booth/phrases`, `POST /sessions/{id}/answers/{item_id}/interpret`.
- 26 departments (14 with department red flags) and the outpatient exam-form questions: onset as
  amount + unit, pain score/frequency/site/quality, past history, fall risk, blood group, height and
  weight, obstetric module. All pending clinical sign-off (`docs/review/pack-wording-2026-12.md`).
- Research records carry the session language. Pre-visit intake research notes in `docs/research`.
- Booth finish flow (`finish.css`, i18n group `finish`): readback shows a question/answer checklist
  (skips read "Atlandı"), asks "Bu bilgiler doğru mu?" and opens attestations and the signature box only
  after "Evet, doğru"; "Düzeltmek istiyorum" calls a staff member (an approved summary cannot be edited
  at readback). Signature pad: speed/pressure-varied ink, "Geri al" (undo), "Adınızı kutuya imzalayın",
  one-line note on what the signature means (wording pending compliance review). Done: "Her şey tamam"
  with the department, a "Sıradaki adım" block and the 45 s auto-return as a ring inside "Kapat" (still
  under reduced motion). SuccessMark: self-drawing check with a soft burst (no confetti).
- "Görevli çağır" asks first in a bottom sheet ("Bir görevli çağrılsın mı?"), then a solid green
  "Görevli geliyor" pill stays until the session moves to another screen. Same `POST /staff-call`.
- Follow-up: the existing typed-name signature ("Klavye ile imzala") still needs a compliance decision;
  no new typed alternative was added.
- Patient intro before consent (booth): three short steps in the patient's language on how the talk
  goes, greeting by the hospital clock (never by name), a quiet CSS-only daypart tint, "Dinle" reads
  each step aloud through the booth's own TTS on tap only, "Hemen başla" skips. Shown once per session.

### Changed
- Booth chat: the answers now sit in a grey tray inside the question's own card (solid options, ink
  with a check when chosen, "Bilmiyorum"/"Başka bir şey" on their own row; no floating "Örneğin" row).
  Question bubbles mute the lead-in (`--c-text-2`, 500) and keep the question dark and bold, from the
  sentence structure only (pack text unchanged). One button pair everywhere (`.ov-btnpair`, new
  `quiet` Button variant): read-back card, staff-call sheet (green "staff told" status tray), tired
  dialog, summary inline edit.
- Summary and readback: one checklist card (mark, muted question, dark answer, quiet "Düzelt" on the
  summary) instead of a grid of tiles; the summary closes with "Sırada ne olacak?" (true lines only:
  read and sign next, kept in Önvizit, not sent elsewhere). Consent shows its short notice as checklist
  rows (the same hashed words) and "Devam et" changes in place to "Kaydediliyor…" then "✓ Hazırız"
  (`StateButton`, polite status, width held, done held 600 ms, never before RED). i18n group `booth2`.
- Answer tray variants: yes/no as two 80 px cells (icon + word), the 0–10 severity row inside the tray
  (anchor words 18 px, chosen key ink with a check), and the pack's onset item (`single_choice` with
  codes today/few_days/weeks/months) as a four-cell strip (radiogroup, arrow keys, today's weekday as a
  small line, no preselection). Same answer codes; no new API fields, no pack edits.
- Patient-facing wording rewritten to sound warm and natural (pending re-signoff).

### Fixed
- Summary validator rejected correct readbacks: "iki gündür" for a fact "2 gün" (numbers now compare
  by value, still per sentence) and "Ağrınız 3 gündür." citing only the duration (clinical terms are
  grounded in any fact of the same summary).
- Extraction proposed values the patient never said (e.g. onset "Bugün", severity 5 from "basim
  agriyo"): a fact is kept only if its quote supports the value.
- Voice: relay errors were ignored, last words were lost on stop, audio before the socket opened was
  dropped; typed text was replaced by an empty transcript after switching from voice.
- The booth department list now comes from the api.

### Added
- Önvizit Keycloak login theme (`infra/keycloak/themes/onvizit`) for the staff and ops realms:
  Turkish only, glass card, kiosk-sized fields for staff; synced live by `keycloak_set_origins.py`.

### Fixed
- Booth session start failed with "Beklenmeyen bir sorun oluştu." (OpenBao permission denied): the
  `onvizit-api` policy lacked `transit/datakey/plaintext/pii-data`, used to seal patient identifiers.
  New CI check `check_openbao_policy.py` maps every transit call in the api to the policy.
- Staff sign-in tokens were rejected by the api (booth "Oturum açmanız gerekiyor."): compose and the
  k8s overlays never set `ONVIZIT_OIDC_STAFF_ISSUER`, so the api expected the internal issuer.
  `check_oidc_callbacks.py` now fails CI when any realm's api issuer is unset.
- The booth language pill showed one unclickable option; it is now a plain "Türkçe" label.
- Booth could not start a session (503 "Sistem şu anda yanıt vermiyor"): the device token's discovery
  over the internal Keycloak address rejected the public issuer Keycloak advertises. It is now trusted.
- `gen-env.sh` no longer fills `ONVIZIT_RESEARCH_VOICE_ID` / `ONVIZIT_ETHICS_APPROVAL_REF` with random
  values (a random voice id made research audio fail with 502).

### Changed
- Research is switched on per deployment: `ONVIZIT_RESEARCH_ENABLED` + `ONVIZIT_ETHICS_APPROVAL_REF`
  reach both the api and the booth (the booth offers research only when both are set, like the api).
- Liquid glass design: translucent material (`packages/ui/src/glass.css`) with solid fallbacks for
  reduced transparency, more contrast and no backdrop-filter. Booth: glass cards, floating bars, glass
  answer chips with a check ring, section progress bars; the RED takeover stays solid. Ops: glass
  sidebar and top bar, KPI tile strip, glass chart/table cards, pill filters. Visual only.
- Research audio defaults to the stock gender-neutral ElevenLabs voice "River".

### Fixed
- Staff and ops sign-in failed with "invalid redirect_uri": Keycloak allowed `/auth/callback` and
  `/api/auth/callback/*`, the apps send `/bff/auth/callback`. Realms and the pod origin sync now use
  the real path; `scripts/ci/check_oidc_callbacks.py` keeps them in step.
- A booth BFF unit test fixture had a fixed `resume_until` and started failing once that time passed.
- Database migrations never ran on deploy: the api served on an empty schema (first session would
  fail). Compose now runs `python -m onvizit_api.migrate` before uvicorn; k8s runs it as an api
  initContainer.

## Summary stays on the booth; research capture (#18, merged 2026-12-10)

### Changed
- The pre-visit summary goes nowhere: no hospital system, no doctor delivery. The booth shows the signed
  summary to the patient at the end; all "sent to your doctor" copy is gone and consent texts match.
- Research (with consent): the API stores an anonymised record under a random research id with no link
  to the visit: transcript and free text with names/ID/protocol number removed, coded answers, summary
  text, and audio converted to a synthetic voice. Raw intake audio is deleted at the research answer,
  at session end, on consent withdrawal, or after 24 h. The withdrawal code deletes the record.
- `POST /research` no longer takes `recording_id`; the read-back recording stays signature evidence only.
- Packs: triage texts no longer promise delivery (sign-off revision 2 in `content/packs/SIGNOFF.md`).

### Added
- `POST /sessions/{id}/recordings/intake`: temporary raw intake audio (voice consent, research on).
- Inference `POST /internal/voice/anonymise` (caller api only): ElevenLabs voice changer,
  `eleven_multilingual_sts_v2`, one fixed synthetic voice (`ONVIZIT_RESEARCH_VOICE_ID`), noise removed.
- MEDLOG lane `voice_anonymise`; metrics for intake recordings, research records and voice anonymising.

### Removed
- FHIR/HIS export, export grants and the `export.fhir` four-eyes action (migration 0003 drops the table).
- Roles `his_integration` and `ops_break_glass`, the `onvizit-his` client and its secret.
- Clinician note and FHIR mappers (protocols, clinical-schemas); clinician review metrics and the
  clinician rates on the ops MEDLOG screen; the unused clinician realm label.

### Fixed
- Pod bootstrap: a non-healthy status report aborted the deploy (`report()` ended in a bare `[[ ]] &&`).

## Initial build (#17, merged 2026-12-10)

### Added
- Monorepo scaffold, shared API/UI/safety contracts, and the no-placeholders CI gate.
- Protocol engine: pack DSL and compiler, deterministic triage, question frontier with an 800 ms ranker
  deadline and static fallback, event replay, hash chain, patient summary and clinician note.
- Department packs: common core, kardiyoloji, dahiliye, nöroloji, göğüs hastalıkları, ortopedi, genel.
- Clinical schemas: pre-visit note, patient summary with document hash, FHIR R4 bundle export.
- API: booth sessions, per-scope consent with text hashes, anonymised AI lanes, read-back recording,
  patient and server signatures, hash-chained audit, MEDLOG, ops routes with four-eyes approval.
- Inference: ranker and extraction lanes on vLLM, ElevenLabs STT/TTS, on-demand Lambda GPU with idle
  shutdown, egress allow-list, clip cache.
- 159 pre-rendered Turkish clips, cached in object storage and recorded in `content/clips/manifest.json`.
- Booth UI (P1–P10) and ops console (A1–A9) on a shared design system.
- Keycloak realms for booth, staff and ops; WebAuthn required for ops.
- Observability: OTel to Prometheus, Loki and Tempo; GlitchTip; SLO rules generated from `docs/slo`.
- CI: lint, type checks, coverage gates, property tests, e2e with axe, gitleaks, semgrep, trivy,
  egress and metrics catalogue checks.
- Prod compose profile: on-box S3 (SeaweedFS 4.57, SSE-S3, per-identity credentials) for recordings.
- Ops realm: `ops_break_glass`, and `his_integration` with service account `onvizit-his` (ships disabled:
  no HIS integration in this deployment).
- Clinical sign-off of all shipped packs (2026-12-10), recorded per value and in `content/packs/SIGNOFF.md`
  with the signed pack hashes; CI now fails on any unsigned value.
- Extraction evals: 10 negative cases (other person, hypothetical, questions, admin talk); evals run in CI.

### Security
- The inference HTTP client honours `HTTPS_PROXY`/`NO_PROXY` while keeping the egress allow-list.
- Container images drop packages with known HIGH/CRITICAL CVEs.

### Fixed
- Single-box pod never served the booth: the API refused filesystem storage in staging and crash-looped.
  The prod profile now uses on-box S3; the pod's status check catches this class of failure.
- Inference image creates its GPU state directory (crash once a Lambda key was set).
- Inference no longer crashes at startup when the Lambda API is unreachable; the GPU loop retries the
  reconcile and launches nothing until stray instances are known.
- GlitchTip worker: v5 removed `run-worker.sh`; it now runs `run-celery-with-beat.sh`.
- Pod bootstrap: the template's 100 GB volume was never mounted, so builds hit ENOSPC on the 8 GB root.
  It is now formatted once and bound under `/var/lib/docker` and `/var/lib/containerd`.
- Pod bootstrap: Docker Hub pulls go through `mirror.gcr.io` (anonymous rate limit), with retries; the
  failure tag names the service that did not become healthy.
- A red-flag question could become unanswerable after finish-early or the time cap (P6/P8).
- Booth BFF now relays the API booth cookie; clips and TTS go to the inference service.
- RED takeovers record `red_acknowledged` with the staff identity and the actual RED rule.
- Four-eyes approval from the ops console; GPU warm/stop from ops and the booth.
- Anonymisation catches names typed without Turkish letters, with word boundaries.
- FHIR coded answers follow the signed summary; break-glass export needs WebAuthn.
- Signing requires every summary section approved; fact and summary edits accept typed values.
- tr-TR number entry ("1.000" is one thousand), invalid entries block "Devam", min/max enforced.
- Booth idle handling: 90 s prompt with an explicit new-patient reset; staff screen locks after 2 min.
- Ops console: honest safety status, grouped deltas, chart label collisions, GPU stop confirmation.

### Changed
- Internal service calls use one token per caller; the role comes from the token.
- Booth text is at least 18 px, with a "Yazıyı büyüt" option; primary actions stay on screen.
