# Release verification matrix (before v1.0.0)

Audit of 2026-12-22 against origin/main `b9ce6b09` (#280), read-only: no product code was changed. Sources:
every GitHub issue (#1–#16, #160–#272, open and closed), the roadmap issue #265, `docs/handoff/HANDOFF.md`,
`docs/handoff/owner-decisions.md` (1–131 on main, 122–125 on `claude/localisation`, 132 on `claude/option-icons`),
`docs/ROADMAP.md`, `docs/roadmap/onprem-rebuild.md` (RB-01–RB-47), the RB-48–RB-69 issues, `CHANGELOG.md`,
`docs/DEFINITION_OF_DONE.md`, the sim reviews r25–r30, the on-site reports on #271 (up to 2026-12-22 11:48 UTC)
and the open PRs #254, #260, #262, #271, #279 plus the unpublished branch `claude/no-it`.

**Status key**
- **DONE-VERIFIED**: on main, a named test runs in CI (green on `b9ce6b09`), and it was seen working live: a
  sim round on the cloud pod, the on-site kit (#271), or CI's own install of the bundle where the item is the
  install itself.
- **DONE-UNTESTED**: on main with a CI test, but never seen working live (no kiosk, no spoken visit, no live
  model, no real admin in the panel). Where no test exists either, column (b) says "none".
- **ON-BRANCH**: built only on an open PR or branch, not on main.
- **MISSING**: not built, or built but not wired, or a release step not done.
- **DEFERRED-BY-OWNER**: the owner dropped it, superseded it or kept it for later.

**Counts (147 rows):** DONE-VERIFIED 53, DONE-UNTESTED 56, ON-BRANCH 19, MISSING 14, DEFERRED-BY-OWNER 5.

CI on main `b9ce6b09`: every job green (protocols, properties P1–P15, api 6 shards + combine, inference, ctl,
gateway, evals, simulator, node, e2e + axe, installer, bundle smoke-install, PHI canary, gitleaks, semgrep,
trivy, field map, egress, metrics). Nightly mutation and schemathesis were skipped on that push.

## Gaps to close before v1.0.0 (ranked by risk)

1. **Model lanes fail on the hospital server with main's kit.** On kit `g2c850c965e` extraction never answered
   (~7 s cut-off) and the note and patient story were `schema_valid=false`, so visits end on fallbacks (no model
   story, no doctor note, no ICD suggestions). The fix is on #279 (head `d5fc929e`, CI still running) and kit
   `gd5fc929e94` has **not been retested on site**. Blocks RB-23, RB-27, RB-28, d.2, d.76.
2. **Kiosks cannot reach the booth.** The pod is not on the host network and only SSH is forwarded; booth :8443
   and admin :8444 do not answer from the hospital network (#271, 11:44). Stream I (`claude/no-it`: kit CA with IP
   SANs, `--bind`, SSH-tunnel fallback, department discovery) has **no PR and no CI run**; the STT cert-expiry
   warning and SPKI pin promised in #271 (11:29) are not built anywhere. Without this nothing below in "Booth UI"
   can be verified on a kiosk.
3. **No visit has run in a browser or by voice at the hospital.** The on-site acceptance (25/25) is scripted and
   text-only; the sample-patient test (throwaway admin, ~6 made-up patients, a RED and a "Bilmiyorum" case) has not
   run. Every booth-UI, voice-turn, mascot, scene and research item is DONE-UNTESTED for this reason. DoD
   ("A visit runs from TC entry to işaretlendi by voice, by tap and by typing") is open.
4. **Nothing has ever been verified with the live model.** Sim rounds r25–r30 are rules-only on the cloud pod
   (no model, no GPU). Model follow-ups (RB-41), previous-visit context questions (RB-46), ICD council (RB-28),
   translation of patient questions (d.118) and the lane eval gate (`onvizitctl acceptance --evals`) have unit
   tests only. DoD needs "one simulator round with the live model, no open Blocker or Major".
5. **Revision 30 and the r30 fixes are not simulated.** #280 (T1 dahiliye cough red flags, T2–T5) merged after
   round 30; sim round 31 (stream F) has not run. Open sim findings still listed in r30 §(c): R3 (no child belly
   red flags, child RED-core closing; needs sign-off), R9 (RED core "Ateşiniz" to a relative; needs sign-off), R6,
   R7, R10, L1, D1 loops, N3, N5–N8, N14–N18, D6, M1–M9, S9, S11. None unsafe.
6. **Owner-signed work is not on main.** Localisation/body map (RB-58/59/60, d.122–124) and the signed "siz"
   revision (d.125, 15 lines with new clips) live only on #254 and #262; the size control (RB-68, d.129, d.132),
   3D icons (RB-51) and RB-69 icons only on #260. All three PRs are **conflicting with main** (`dirty`) and have no CI
   run on their heads. Decisions 122–125 and 132 are missing from main's `owner-decisions.md`.
7. **Owner requests of 2026-12-22 not started on any branch:** admin question management (stream J: browse
   questions and follow-ups per department, change or deactivate with red flags locked, regenerate voice and video
   on a change, alerts), the admin design pass (stream E: sign-in, the "İlk defa / şifrem yok" first-time path, one
   button family), and the department mapping (stream K: the appointment service's service list → the 89
   examination forms → question packs). Main has only the routing table (`department_routes.py`, migration 0023).
8. **Research word highlight is not wired.** RB-64 stores word timings and the api has
   `POST /sessions/{id}/research/story-align`, but `BoothApp` renders `StageStory` with the default
   `NO_WORD_TIMINGS`, so no word is highlighted while the patient reads (owner's "research highlight while read").
9. **Release steps not done:** no `v1.0.0` tag and no GitHub release (no tags at all); `media/pack` still holds
   `df07fc0a0a17` (772 clips, 38 videos), not #262's 810/76 pack; the real admin is not enrolled; `HANDOFF.md`'s
   status board is stale (says main `9df2320`, 2026-12-21); 11 delivered issues are still open (#230, #231, #234–#240,
   #247, and #15); the branch `claude/rb-26-field-map` (clear-text strings in history) still exists (owner, d.86.7).
10. **Hardening numbers are from the build box only.** #15's load test FAILED latency at 10 kiosks on a busy
    4-core box and passed at 3; chaos and restore drills passed there. None has been rerun on the hospital server.
    A container restart with the profile boot hook (d.109) has not been observed.

Owner-only items (not software gaps): `onvizitctl admin enrol` for the real admin; approval of the answer-card
sheet, the body map (hands redraw) and the admin design; the go for real patients; the pilot (#16); the
ROUND2/ROUND3 documents (#5).

## Matrix

| ID | Item | (a) Where | (b) Test (CI) | (c) Live | (d) Status |
|---|---|---|---|---|---|
| **Release and process** | | | | | |
| REL-1 | `v1.0.0` tag, release with install file and media pack (HANDOFF step 4, #265 H) | not done; no tags or releases | `release.yml`, `bundle.yml` exist | — | MISSING |
| REL-2 | Handoff status board kept current (d.107, d.108) | `docs/handoff/HANDOFF.md` | — | stale: main `9df2320`, 2026-12-21 | MISSING |
| REL-3 | One decision record on main | main has 1–121, 126–131; 122–125 on #254/#262; 132 on #260 | — | — | ON-BRANCH |
| REL-4 | Delivered issues closed | #230, #231, #234–#240, #247 delivered by #233, #243, #252, #244, #242 but open; #15 open | — | — | MISSING |
| REL-5 | DoD "for the rebuild": live-model sim round, `selfcheck all` on pod, visit by voice/tap/typing, owner's SQL read + context write, owner acceptance | — | — | only `acceptance` 25/25 (text) | MISSING |
| REL-6 | Leftover branch with clear-text history deleted (d.48, d.59, d.86.7) | `claude/rb-26-field-map` still on origin | — | — | DEFERRED-BY-OWNER |
| REL-7 | CHANGELOG "Unreleased" kept | `CHANGELOG.md` | `scripts/ops/changelog_union.py` | — | DONE-VERIFIED |
| **On-prem install and operations** | | | | | |
| RB-07 | On-prem profile, key files, encrypted file store | main (#201) | `test_config_onprem.py`, `test_storage_encrypted.py`, `test_disk_encryption.py` | on-site: keys ok | DONE-VERIFIED |
| RB-08 | Static export of both frontends, no new route (DoD 11) | main (#201, #203) | `staticExport.test.tsx`, `static.spec.ts`, CI `build_static.sh`, `no_new_route_handlers.sh` | on-site: both panels served | DONE-VERIFIED |
| RB-09 | Gateway: static, headers, proxy, STT relay, HTTPS/HTTP | main (#203) | gateway `test_static.py`, `test_headers.py`, `test_proxy_contract.py`, `test_tls.py`, `test_ws.py` | on-site: gateway-booth/admin ready | DONE-VERIFIED |
| RB-12 | `onvizitctl` config, supervisor, health, verify, boot | main (#203, #205) | ctl `test_supervisor.py`, `test_health.py`, `test_verify.py`, `test_config.py` (spot-run 224 passed) | on-site: 7 kits upgraded, health, restart | DONE-VERIFIED |
| RB-13 | Bundle, `install.sh`, offline install, upgrade, rollback | main | `scripts/bundle/tests/test_install.py`; CI installer job | on-site: installs + upgrades, previous release kept; #246 `unshare -n` | DONE-VERIFIED |
| RB-42 | Free ports, printed links, links in panel (d.7) | main | ctl `test_ports.py` | on-site: links printed (internal only) | DONE-VERIFIED |
| RB-56 | Offline move kit (scp + setup) | main (#242, #246, #275 macOS packing) | `scripts/tests/test_move_kit.py` | on-site: every kit moved, sha256 ok | DONE-VERIFIED |
| D100 | Bundled PostgreSQL 16 under the supervisor | main | ctl `test_localdb.py`, `test_localdb_programs.py` | on-site: PG 16.16, 55 tables owned | DONE-VERIFIED |
| D67 | C-library detection, table ownership | main | ctl `test_libc.py` | on-site preflight libc ok | DONE-VERIFIED |
| D109 | Restart path: `onvizitctl boot`, profile hook when no cron (#275) | main | `test_install.py`, ctl `test_systemd.py` | hook installed and taken over; no container restart observed | DONE-UNTESTED |
| OPS-1 | Bounded clock offset for one-time codes; running offset in health (#275) | main | ctl `test_auth_clock.py`, api `test_local_auth.py` | on-site: auth suite 15/15 with 633–634 s | DONE-VERIFIED |
| OPS-2 | `clock-offset --from-ntp`, hourly `ntp_host` refresh | #279 | `test_clock_sync.py`, ctl `test_auth_clock.py` (branch) | on-site (early kit): 634 s via NTP, `ntp_status=ok` | ON-BRANCH |
| OPS-3 | `onvizitctl settings get/set`, `secrets set` | #279 | `test_settings_cli.py`, ctl `test_cli.py` (branch) | on-site: model/TTS/STT/appointments set | ON-BRANCH |
| OPS-4 | Host names on `*.url` (private-only, pinned, TLS on name) | #279 | obs `test_onnet.py`, inference `test_egress.py` (branch) | on-site: STT and appointments host names accepted | ON-BRANCH |
| OPS-5 | `acceptance-patient`, `department-route`, `admin enrol/disable`, `log-level` CLI | main (#275) | `test_acceptance_patients.py`, `test_department_routes.py`, `test_admin_accounts.py` | on-site: patient added, throwaway account disabled | DONE-VERIFIED |
| OPS-6 | Kiosk reach by IP:port: kit CA with IP SANs, `--bind`, `access ca`, SSH tunnel fallback (stream I) | branch `claude/no-it` only, no PR | none in CI | on-site: pod not reachable from the hospital network | ON-BRANCH |
| OPS-7 | STT cert-expiry warning (21/7/1 days) and optional SPKI pin | not found on any branch | — | STT cert expires in ~18 days (#271 07:53) | MISSING |
| ISS-15 | Hardening: load, chaos, restore drill, SLO burn without Prometheus | main (#245); issue open | `test_load_test.py`, `test_chaos_drill.py`, ctl `test_drill.py` | build box only; load FAIL at 10 kiosks (rerun 2026-12-22 after the replay fix: CPU/request 175 → 71 ms, answers p95 5082 → 1644 ms on the shared box; `docs/runbooks/load-test.md`) | DONE-UNTESTED |
| RB-40 | Pod acceptance (`onvizitctl acceptance`, `selfcheck`, runbook) | main | ctl `test_acceptance.py`; `docs/ops/install.md` | on-site: PASS 25/25 | DONE-VERIFIED |
| RB-40e | Lane eval gate (`onvizitctl eval --lane`, `acceptance --evals`, `evals/thresholds.yaml`) | main | `evals/tests/test_lanes_eval.py` (spot-run evals 1443 passed) | not run on site | DONE-UNTESTED |
| **Endpoints and model lanes** | | | | | |
| RB-14 | Model client seam, Responses-style adapter, probe | main (#201) | `test_model_seam.py`, `test_responses_adapter.py`, `test_model_jsonout.py` | on-site: planner `valid` | DONE-VERIFIED |
| RB-15 | Model pool (256 parallel, priorities, breaker, usage rows) | main (#203) | `test_model_pool.py` (spot-run), `test_model_usage.py` | lanes call through it on site; concurrency not tried | DONE-VERIFIED |
| LANE-1 | OpenAI-only wire fields, `json_mode` step-down, per-lane timeouts, call logs | #279 | `test_chat_server_onsite.py` (branch) | on-site (kit `g2c850c965e`): all lanes HTTP 200 | ON-BRANCH |
| LANE-2 | Extraction not cut at 7 s; note/story "rejected" instead of `schema_valid=false` | #279 head `d5fc929e` | branch tests; CI running | **not retested** (kit `gd5fc929e94`) | ON-BRANCH |
| RB-16 | STT and TTS adapters, conformance, live speech path (d.66, d.101, d.102) | main (#203, #268) | `tests/adapters/test_conformance.py`, `test_voice_stt.py`, `test_voice_tts.py`, `test_voice_live.py` (spot-run), `test_rb67_endpoints.py` | on-site: STT transcribes a Turkish clip (0.15 s), TTS mp3 (0.4 s); no spoken visit | DONE-VERIFIED |
| RB-19 | TC-only lookup, per-kiosk limits, audit row | main | `test_booth_lookup.py` (spot-run), `test_appointments.py` | on-site: acceptance lookups | DONE-VERIFIED |
| RB-19b | Appointment service of another shape by settings, synthesized id | #279 | `test_appointments_wire.py` (branch) | on-site: live service answers, made-up TC "not found"; no found appointment yet | ON-BRANCH |
| D92 | Admin telemetry for every endpoint | main | `test_admin_telemetry.py` | health shows endpoints; panel page not seen | DONE-UNTESTED |
| **Admin panel** | | | | | |
| RB-10 | Local accounts, sessions, one-time code + QR (d.86.1), first-login fixes | main (#203, #275) | `test_local_auth.py` (spot-run), `test_admin_accounts.py`, gateway `test_admin_signin.py` | on-site: auth suite 15/15 (throwaway); real admin not enrolled | DONE-VERIFIED |
| RB-11 | Settings registry, probe before save, write-only secrets | main (#205) | `test_settings_registry.py`, `test_settings_api.py`, inference `test_runtime_settings.py` | on-site: settings stored and read live | DONE-VERIFIED |
| RB-38 | Admin pages: settings, health, telemetry, links, records | main | ops-web `onprem.test.tsx`, `screens.test.tsx`, e2e `onprem.spec.ts` | panel not yet used by a signed-in admin on site | DONE-UNTESTED |
| RB-67 | Every endpoint and setting in the panel; transcript to the model (d.127) | main (#268) | `test_rb67_settings.py` (spot-run), `rb67.test.tsx` | not in a live visit | DONE-UNTESTED |
| D54 | Intro lines, colleague name/mode, pen sound, speed, clips on/off in the panel | main | `test_settings_registry.py` | — | DONE-UNTESTED |
| RB-45 | Question catalogue: view, edit, regenerate text/voice/video (d.72) | main (#217, #220) | `test_catalogue.py`, `test_catalogue_media.py`, `questions.test.tsx` | — | DONE-UNTESTED |
| ADM-J | Per-department questions and follow-ups, change/deactivate (red flags locked), regen on change, alerts (owner 2026-12-22, stream J) | not on any branch | — | — | MISSING |
| ADM-E | Admin design pass: sign-in, "İlk defa / şifrem yok" path, one button family, tokens (stream E) | not on any branch | — | — | MISSING |
| D82 | Check the written pre-visit rows from the panel | main (`Records.tsx`, `admin_previsit.py`) | `test_admin_previsit.py`, `test_previsit_admin.py` | — | DONE-UNTESTED |
| D99 | Acceptance test identities create/edit/delete, marked test | main (0017) | `test_acceptance_patients.py` (spot-run) | on-site via CLI | DONE-VERIFIED |
| D106b | Missing-media banner, complete the rest per department (d.93) | main | `forms.test.tsx` | — | DONE-UNTESTED |
| D110 | Media masters, quality choice, quote before regenerate | main (0018) | `test_catalogue_media.py`, inference `test_media_quality.py` | — | DONE-UNTESTED |
| D112 | Higgsfield path/fields editable with probe; cloud keys wirable (d.86.4) | main | inference `test_higgsfield.py` | cloud providers not connected on site | DONE-UNTESTED |
| D88 | New department form → its voices and videos quoted and generated | main (`routes_forms.py`) | `test_forms_admin.py` | no form imported on site | DONE-UNTESTED |
| RB-50 | Anonymised conversation traces | main (#252), issue #234 open | `test_traces.py` (spot-run) | cloud pod records none (r28–r30); not checked on site | DONE-UNTESTED |
| RB-57 | Latency per line, report-a-line control (d.121) | main (#252), issue #247 open | `test_line_reports.py` (spot-run) | — | DONE-UNTESTED |
| RB-65 | Research and pre-visit telemetry, churn | main (#267) | `test_admin_telemetry.py` | — | DONE-UNTESTED |
| **Pre-visit row, output, departments** | | | | | |
| RB-17 | Migration 0008: plain row, revisions, ticket, red latch trigger (d.8) | main (#203) | `test_previsit_migration.py`, `test_migrations.py` | on-site: migrated to 0022/0023 | DONE-VERIFIED |
| RB-18 | Pre-visit store: bind, revisions, context read, erasure | main (#205) | `test_previsit_store.py` | on-site: acceptance writes the row | DONE-VERIFIED |
| RB-26 | Neutral field map, raw-form guard, form builder, validator | main (#203) | CI `field-map` job, `test_form_to_field_map.py`, `test_no_raw_form.py` | no real form imported on site | DONE-UNTESTED |
| RB-29 | Placement, HTML, write on finish, SQL contract | main (#210) | `test_previsit_output.py` (spot-run), `test_previsit_flow.py`; `docs/contracts/previsit-sql.md` | on-site: `row schema_valid`; owner's SQL read not done | DONE-VERIFIED |
| D89 | JSON per department form ids/names/selectors; general form as fallback (d.61, d.87, d.91) | main | `test_forms_admin.py`, `test_previsit_output.py` | the 89-department file not imported on site | DONE-UNTESTED |
| K-1 | Routing table code/name → pack, Turkish-insensitive, unmapped warning | main (0023, `department_routes.py`) | `test_department_routes.py` (spot-run) | no route set on site | DONE-UNTESTED |
| K-2 | Departments discovered from the live appointment service ("Yeni görülen bölümler") | branch `claude/no-it`, no PR | none in CI | — | ON-BRANCH |
| K-3 | Service list (code + ID + name) → 89 examination forms → packs, loaded on site (stream K) | not on any branch | — | — | MISSING |
| RB-48 | Pre-visit HTML as the doctor's hover card (d.115, d.118, d.119) | main (#233), issue #230 open | `test_previsit_output.py` card tests | not seen in the agenda | DONE-UNTESTED |
| RB-63 | Partial visits saved, "Tamamlanmadı" (d.126) | main (#267) | `test_previsit_partial.py` (spot-run) | — | DONE-UNTESTED |
| D106 | "Hastanın doktora soruları" and Viva's closing question | main | `test_closing_question.py` (spot-run) | sim r25–r30 (`pq` route) | DONE-VERIFIED |
| D84 | Özgeçmiş, Aile öyküsü, siblings, children, pregnancy 18–60 (rev 23, d.85) | main | `test_signoff_r22_review_api.py`, protocols sign-off tests | sim r25 ("revision 21–23 items work") | DONE-VERIFIED |
| D65 | ICD-10/ICD-11/map import from the panel (d.86.3) | main (`icd_admin.py`, `Icd.tsx`) | `test_icd_admin.py`, `icd.test.tsx` | owner's list not imported on site | DONE-UNTESTED |
| D76 | ICD-10 and ICD-11 in the JSON and HTML | main | `test_previsit_output.py` | ICD lane never answered live | DONE-UNTESTED |
| D63 | Production EHR host as a setting, never committed | main | `check_no_raw_form.py` | — | DONE-UNTESTED |
| **Interview engine and signed content** | | | | | |
| ISS-3/4 | DSL v2, CAF runtime, P1–P15 | main | CI safety-properties job (P1–P16) | sim r25–r30 | DONE-VERIFIED |
| ISS-6 | Every cap, weight and patient line signed | `content/packs/SIGNOFF.md` | `test_signoff_*` | — | DONE-VERIFIED |
| RB-20 | Flow v2: session from a ticket, prefill, respondent, existing row | main | protocols `test_flow_v2.py`, `test_previsit_flow.py` | on-site acceptance; sim | DONE-VERIFIED |
| RB-22 | Open prompts, told red flags first, direct-ask list (d.16, d.19, d.97, d.111) | main | `test_open_prompts.py`, `test_open_follow_prompts.py`, `test_narrative_first.py` | sim r26–r30 | DONE-VERIFIED |
| RB-24 | Boolean red, latched, interview continues, no alert (d.1, d.64) | main | properties `test_p10_red_same_turn.py`, `test_engine.py`, `test_previsit_flow.py` | sim r25–r30 (all RED cases reached RED) | DONE-VERIFIED |
| D15 | Never ask what the appointment service gives | main | `test_flow_v2.py` | sim: no demographic question | DONE-VERIFIED |
| D17/98 | "Why are you asking", premise denial, side replies without advice (d.99) | main | `test_side_replies.py`, `test_premise_denial.py`, `test_dialogue_audit.py` | sim r25–r30 (`side-reply-guard.v1`) | DONE-VERIFIED |
| D105 | Later denial after "Evet": one Vela check | main | `test_premise_denial.py` | sim r26–r30; D1 loops "mostly fixed" | DONE-VERIFIED |
| D103 | One voice per character; Vela off-screen for live lines (d.104) | main | `test_voice_identity.py` | sim r27–r30 speaker counts | DONE-VERIFIED |
| RB-23 | Extraction fan-out, TC scrub, red check, context flags | main (#205); fix on #279 | `test_extract_fanout.py`, `test_model_tc_guard.py`, `test_red_check.py` (spot-run) | on-site: extraction never answered on main's kit | ON-BRANCH |
| RB-41 | Model-phrased follow-ups: guard, live speech, fallback, switch (d.2) | main | `test_followup_lane.py` (spot-run), properties P1 | never with a live model (sims rules-only) | DONE-UNTESTED |
| RB-46 | Previous-visit context questions by Vida, answers written back (d.73, d.74) | main (#217) | api/inference/evals `test_context_questions.py`, `test_context_questions_properties.py` | never live (no context row, no model) | DONE-UNTESTED |
| RB-47 | Paediatric answerer: parent or child, wording, child mode (d.75) | main | `test_answerer.py`, `test_rb47_answerer.py`, `child.spec.ts` | sim r28–r30 parent sessions; child answering never | DONE-VERIFIED |
| REV-20–24 | Revisions 20–24 (d.34, d.64, d.68, d.81, d.83, d.85, d.90, d.95, d.114) | main | `test_signoff_r20_api.py` … `test_signoff_r22_review_api.py`, `test_r24_flow.py` | sim r25–r27 | DONE-VERIFIED |
| REV-25 | Colic rule reads pain score ≥ 8 (d.117) | main (#253) | `test_r27_flow.py`, `test_r28_flow.py` | sim r28–r29 | DONE-VERIFIED |
| D120 | N12 severity read-back | main | `test_severity_readback.py` | sim r30 (N12 holds) | DONE-VERIFIED |
| REV-28 | Paediatric unknown red flags YELLOW, tears, "incittim" (d.128) | main (#270) | `test_r28_flow.py` | sim r29, r30 | DONE-VERIFIED |
| REV-29 | Told injury kept (S1), "Yanıtlanmadı" staff line (S2) (d.130) | main (#277) | `test_signoff_r29_api.py`, `test_r29_flow.py` | sim r30 (S1, S2 hold) | DONE-VERIFIED |
| REV-30 | Dahiliye cough red flags T1 (d.131); T2–T5 masking and wording fixes | main (#280) | protocols `test_signoff_r30.py`, `test_r30_flow.py` (spot-run) | sim round 31 not run | DONE-UNTESTED |
| SIM-OPEN | Open sim findings: R3, R9 (need sign-off), R6, R7, R10, L1, D1 loops, N3, N5–N8, N14–N18, D6, M1–M9, S9, S11 | — | — | listed open in r30 §(c) | MISSING |
| ISS-5 | Reconcile P1–P15 and MEDLOG with ROUND2/ROUND3 | needs the owner's documents | — | — | MISSING |
| **Model-written results** | | | | | |
| RB-27 | Grounding, doctor note, patient story, template fallback | main (#205); fix on #279 | `test_grounding.py`, `test_note.py`, `test_story_text.py` (spot-run), evals `test_model_text.py` | on-site: both `schema_valid=false` on main's kit | ON-BRANCH |
| RB-28 | Offline ICD tables and suggestion council (d.68) | main (#205, #217) | `test_icd_council.py` (spot-run), `test_icd_sync.py`, evals `test_icd.py` | never live | DONE-UNTESTED |
| RB-30 | Story approval, finish without approving, "işaretlendi" | main | `test_previsit_flow.py`, `finish.test.tsx`, `storyTakes.test.tsx` | sim sessions reach the end; on-site `interview done` | DONE-VERIFIED |
| D118 | Patient questions translated to Turkish for the doctor | main | inference `test_translate_lane.py` | never live | DONE-UNTESTED |
| **Booth UI, characters, media** | | | | | |
| RB-21 | Onboarding: TC keypad, appointment choice, verification, mic check | main | `podFlow.test.tsx`, `stage.spec.ts` | no kiosk run | DONE-UNTESTED |
| RB-31 | Round control, patient-screen leaks, speaking rate | main (#201) | `roundControls.test.ts`, `speechRate.test.tsx` | no kiosk run | DONE-UNTESTED |
| RB-32 | Stage shell UI v5 (d.71), liquid glass, logo footer (d.42, d.57) | main | `stage.test.tsx`, `stage.spec.ts`, `glass.spec.ts` | no kiosk run | DONE-UNTESTED |
| RB-33 | Voice turn, always listening + typing (d.22), barge-in (d.10c) | main | `voice.spec.ts`, `voiceCapture.spec.ts`, `stageTurn.test.ts` | no spoken visit anywhere | DONE-UNTESTED |
| RB-34/35 | Mascot pipeline, MascotStage state machine, PiP → full (d.5, d.18, d.21, d.23, d.25, d.29) | main (#201) | `test_mascotbuild.py`, `test_mascot_index.py`, `stageMascot.test.ts`, `motion.spec.ts` | no kiosk run | DONE-UNTESTED |
| RB-36 | Fixed-line lip-syncs (d.93, d.94), media pack `df07fc0a0a17` | main + `media/pack` | CI clip-manifest (`verify_manifest.py`) | on-site: 772 clips, 38 videos imported | DONE-VERIFIED |
| RB-04 | Signed lines rendered, manifest by hash (d.80, d.113) | main | CI clip-manifest | sim: 915/923 Viva lines from clips | DONE-VERIFIED |
| D14 | Default 1.2x, same rate for video and voice; patient control | main | `speedControl.test.tsx`, `speed.spec.ts` | no kiosk run | DONE-UNTESTED |
| D40 | Viva intro, Vida voice-only colleague, hand-over line (d.41, d.45, d.53, d.62) | main | `intro.spec.ts`, `dialogue.test.tsx` | no kiosk run | DONE-UNTESTED |
| D11 | Soft pen sound tied to writing, stops on barge-in (d.39, d.51, d.58) | main | `stageMascot.test.ts` | no kiosk run | DONE-UNTESTED |
| D24 | Evet/Hayır distinct by colour, icon and shape; icons per option, offline (d.28) | main | `shape.spec.ts`, `picker.spec.ts` | no kiosk run | DONE-UNTESTED |
| D37 | Editable chat history and collected panel | main | `collected.spec.ts`, `chatx.test.tsx` | no kiosk run | DONE-UNTESTED |
| D77 | Peek over covers, celebrations (d.78, d.79) | main | `stageLayout.spec.ts`, `stageCelebrate.test.ts` | no kiosk run | DONE-UNTESTED |
| D75c | Child mode: playful elements by age | main | `child.spec.ts`, `child.test.tsx` | never | DONE-UNTESTED |
| RB-49 | Buttons use the space, never overlap the characters (d.116) | main (#243), issue #231 open | `stageLayout.spec.ts`, `mascotClear.spec.ts` | no kiosk run | DONE-UNTESTED |
| RB-51 | Claymorphic answer options | main (#244), issue #235 open | `boothPolish.test.tsx` | no kiosk run | DONE-UNTESTED |
| RB-51b | 3D object icons on answer tiles (58 Fluent 3D, MIT) | #260 (conflicting) | `optionIcons` unit + e2e on branch | owner sheet pending | ON-BRANCH |
| RB-52 | Arabic font | main (#244), issue #236 open | `boothPolish.test.tsx`, `i18n.spec.ts` (ar baselines) | no kiosk run | DONE-UNTESTED |
| RB-53 | Collected-list notch animation | main (#244), issue #237 open | `boothPolish.test.tsx`, `collected.spec.ts` | no kiosk run | DONE-UNTESTED |
| RB-54 | Vida's tablet writing sound | main (#244), issue #238 open | `boothPolish.test.tsx` | no kiosk run | DONE-UNTESTED |
| RB-55 | Speaker card with live voice meter | main (#244), issue #239 open | `boothPolish.test.tsx` | no kiosk run | DONE-UNTESTED |
| RB-61 | Final report scene: printer, paper plane or research table | main (#266) | `scene.spec.ts`, `sceneWords.test.tsx` | no kiosk run | DONE-UNTESTED |
| RB-62 | Viva's notepad shows the summary | main (#266) | `notepad.spec.ts`, `notepad.test.ts` | no kiosk run | DONE-UNTESTED |
| RB-66 | Back to TC entry after each session, earlier pages unreachable | main (#264) | `sessionLock.test.tsx`, `sessionLock.spec.ts`, `test_booth_rules.py` | no kiosk run | DONE-UNTESTED |
| RB-68 | Patient size control (text + pictures), larger cards (d.129, d.132) | #260 (conflicting), issue #272 open | branch unit + layout e2e | owner sheet pending | ON-BRANCH |
| RB-69 | Pictures for missing-icon groups A, B, C (d.129) | #260 | branch tests | — | ON-BRANCH |
| D127 | "What we heard" confirm before sending | main (#268) | `rb67.test.tsx` | no spoken visit | DONE-UNTESTED |
| MEDIA-2 | Clips r26: localisation lines, 28 lip-syncs, pack 810 clips / 76 videos (d.123, d.125) | #262 (conflicting); `media/pack` not updated | `localise-voice.test.ts`, `test_localisation_booth.py` (branch) | — | ON-BRANCH |
| **Localisation and body map** | | | | | |
| RB-58 | Where-is-it follow-ups for told pain, anatomical record terms (d.122, d.123) | #254 (conflicting), issue #249 open | protocols, evals 16 personas, API 239 (branch) | — | ON-BRANCH |
| RB-59 | Body map, 87 regions, Kramer and burns modes (d.124); hands redraw requested | #254, issue #250 open | `body map` e2e, mascotClear (branch) | prototype approved by testers; owner approval pending | ON-BRANCH |
| RB-60 | Localisation-driven differentials and next questions | #254, issue #251 open | branch tests | 13 areas "needs clinical drafting" | ON-BRANCH |
| D125 | "siz" revision (15 lines, new clips and lip-syncs) | #254, #262 | branch tests | — | ON-BRANCH |
| **Research** | | | | | |
| RB-37 | Read-aloud capture, original voice (d.96), dated folders, withdrawal code | main | `test_research.py`, `test_research_story.py`, `research.spec.ts` | no mic run | DONE-UNTESTED |
| RB-43 | Batch download of recordings with text (d.55) | main (#205) | `test_research_batch.py`, `researchBatch.test.tsx` | — | DONE-UNTESTED |
| RB-64 | Word timings stored per take | main (#267) | `test_research_timing.py` (spot-run) | — | DONE-UNTESTED |
| RB-64b | Word highlighted while the patient reads | release-gaps PR: the read-back follows the clip's position; the table's reading guide uses `story-align` | `readAlong.test.ts`, `sceneWords.test.tsx`, `scene.spec.ts` (stub voice), `test_research_timing.py` | no kiosk run | DONE-UNTESTED |
| D69 | 10-year retention for research, rows, backups (d.86.5) | main (settings) | `test_settings_registry.py` | — | DONE-UNTESTED |
| RB-63r | Partial research recordings flagged | main (#267) | `test_previsit_partial.py` | — | DONE-UNTESTED |
| **CI gates, simulator, contracts** | | | | | |
| ISS-1 | CI gates (placeholders, imports, egress, gitleaks, semgrep, trivy, axe, metrics) | main | `.github/workflows/ci.yml` | green on `b9ce6b09` | DONE-VERIFIED |
| RB-01/02 | Rebuild documents, canonical contracts | main (#151, #201) | `test_rebuild_docs.py`, `test_onprem_contract_doc.py` | — | DONE-VERIFIED |
| RB-03 | Clip store preserved, hashes | main (#201) | CI clip-manifest | on-site media import | DONE-VERIFIED |
| RB-05 | Loopback stubs, synthetic identities, contract kits | main (#201) | `tools/devtools/tests/*` | on-site commissioning with stand-ins | DONE-VERIFIED |
| RB-06 | PHI canary, raw-form guard, property index | main (#203, #276) | CI phi-canary (`test_phi_canary.py`, spot-run), repo-guards | sim r28–r30: no PHI in logs | DONE-VERIFIED |
| RB-39 | Simulator in the repo, personas, review panel | main (#203, #232) | `tests/sim/tests/*` (spot-run), CI simulator | rounds r25–r30 | DONE-VERIFIED |
| SIM-31 | Sim round 31 (rev 30 + the new model wire) (stream F) | not run | — | — | MISSING |
| SIM-LM | Sim round with the live model (DoD) | not run | — | all rounds rules-only | MISSING |
| SAMPLE | On-site sample-patient test: throwaway admin, ~6 made-up patients, RED and "Bilmiyorum" cases (stream G) | not run | — | — | MISSING |
| **Cloud MVP issues (#1–#16)** | | | | | |
| ISS-2 | Design system `packages/ui` | main | `packages/ui/tests` | — | DONE-VERIFIED |
| ISS-7 | Event store, MEDLOG, audit chain, consent ledger | main | api tamper tests, P15 replay | sim | DONE-VERIFIED |
| ISS-8 | Booth P1–P10 typed (cloud flow 1) | main | `booth.spec.ts` | cloud pod | DONE-VERIFIED |
| ISS-9 | Clinician web | dropped (d.76) | — | — | DEFERRED-BY-OWNER |
| ISS-10/11 | Cloud ops console; ElevenLabs clip pipeline | main | `ops.spec.ts`; CI clip-manifest | cloud pod | DONE-VERIFIED |
| ISS-12 | Cloud GPU scale-to-zero + GEPA | superseded by the pod's own model (d.3, d.101, d.102) | — | — | DEFERRED-BY-OWNER |
| ISS-13/14 | Data residency; production AWS | resolved / not planned | — | — | DEFERRED-BY-OWNER |
| ISS-16 | Pilot: median ≤ 7 min on real volunteers | after the go | — | — | DEFERRED-BY-OWNER |

### Decisions with no behaviour of their own

Record, spend, asset choice or work-style decisions, covered by the rows above or by no code: 6, 13, 20 (blend
study), 26, 30, 31, 31b, 31c, 32, 33, 35, 36, 43, 44, 46, 47, 48, 49, 50, 52, 56, 59, 60, 62, 67 (see D67), 70, 86
(items map to D65, D112, D69, RB-10, REL-6), 92, 94, 97, 100–102 (see D100, RB-16), 107, 108, 112 (approvals). Every
other decision 1–132 is named in a row: d.1 RB-24; d.2 RB-41; d.3, d.100 D100; d.4–5, d.18, d.21, d.23, d.25, d.29
RB-34/35; d.7 RB-42; d.8 RB-17; d.9 RB-19; d.10 RB-33/D11; d.11, d.39, d.51, d.58 D11; d.12, d.26, d.30, d.35,
d.42, d.57, d.71 RB-32; d.14 D14; d.15 D15; d.16, d.19, d.111 RB-22; d.17, d.98, d.99 D17/98; d.22 RB-33; d.24,
d.27, d.28 D24; d.34, d.64, d.68, d.81, d.83, d.85, d.90, d.95, d.114 REV-20–24; d.37, d.38 D37; d.40, d.41, d.45,
d.53, d.62 D40; d.54 D54; d.55 RB-43; d.61, d.87, d.89, d.91 D89; d.63 D63; d.65 D65; d.66 RB-16; d.69 D69; d.72
RB-45; d.73, d.74 RB-46; d.75 RB-47/D75c; d.76 D76; d.77–79 D77; d.80, d.113 RB-04; d.82 D82; d.84 D84; d.88 D88;
d.93, d.94 RB-36/D106b; d.96 RB-37; d.103, d.104 D103; d.105 D105; d.106 D106; d.109 D109; d.110 D110; d.115,
d.118, d.119 RB-48; d.116 RB-49; d.117 REV-25; d.120 D120; d.121 RB-57; d.122–125 RB-58/59/D125; d.126 RB-63;
d.127 D127; d.128 REV-28; d.129, d.132 RB-68/69; d.130 REV-29; d.131 REV-30. RB-25 was dropped (d.1) and RB-44 was
never assigned.

## Spot runs (this audit, worktree on `b9ce6b09`)

All green; none of them changes a status, because they repeat what CI already proves (column b) and none is a
live check (column c).

| Suite | Command (from the package folder) | Result |
|---|---|---|
| protocols (no properties) | `uv run pytest -q -o addopts="" tests --ignore=tests/properties` | 9126 passed, 1 skipped (13 min) |
| inference, 13 files (follow-up lane, grounding, ICD council, extraction fan-out, context questions, TC guard, red check, side reply, note, story, live voice, RB-67 endpoints, model pool) | `uv run pytest -q -o addopts="" tests/test_followup_lane.py …` | 255 passed |
| ctl | `uv run pytest -q -o addopts="" tests` | 224 passed, 5 skipped |
| evals + simulator unit tests | `uv run pytest -q -o addopts="" evals/tests tests/sim/tests` (repo root) | 1443 passed, 2 skipped |
| api, 15 files on Postgres 16 (r30 flow, partial saves, department routes, acceptance patients, RB-67 settings, traces, line reports, research timing, pre-visit output, context questions, RB-47 answerer, closing question, booth lookup, local auth, PHI canary) | `ONVIZIT_TEST_PG=… uv run pytest -q -o addopts="" tests/test_r30_flow.py …` | 277 passed |

Not run here: the node suites (no `node_modules` in this checkout; CI node and e2e jobs are green on `b9ce6b09`),
the full api suite, properties and the open PRs' branch tests.
