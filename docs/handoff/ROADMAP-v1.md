# Önvizit: roadmap to v1.0.0 (kept current)

**Goal:** one full kit with every feature on the hospital server, seen working on site, the owner's go, tag v1.0.0.

Refreshed 2026-12-23. Each line: the item, the owner decision(s), its issue and PR or branch, and its state (**done** / **in PR** / **building** / **waiting on owner/site** / **not started**). Items already tracked by an open PR link that PR.

**Counts:** done 13 · in PR 27 · building 13 · waiting on owner/site 10 · not started 11 · total 74


## A. Hospital hotfix kits

Small kits on the on-prem stack while real patients are on (decision 153).

- [x] P0 kit `g6b65cae1db`: booth voice, STT gate, on-prem consent texts, narrative never strands, decision 148 line (decisions 148, 149, 153, 154): #330 #331 #332 #333 #335 · **done**
- [x] Kit 2b `g76a0272b54`: pre-eclampsia ≥20 wk, T.C. errors visible, cut extractions merged late, no "Görevli çağır", N1–N6, `media apply-delta`, the N8 install gate (decision 155): #371 #343 · **done**
- [ ] Hotfix kit 3 `g7e538eacb0` (run 51276429415): told gate question → öykü note, unknown-week pregnancy red, no flash on load, N9, read-back line, favicon; install and check on site (decisions 158, 161, 162, 165): #379 · **waiting on owner/site**
- [ ] Kit 3b: model guard, responsive first screens, Viva still, Bağlantılar P0, 300/h, kiosk error codes, calm error screen, one pre-visit per appointment, test-data purge (decisions 168, 173, 174): #380 (`claude/kit-hotfix-3b`) · **building**

## B. Release train and the full kit

One branch with every open PR, CI once, the full kit from it, then into main.

- [ ] Release train `claude/release-train`: 34 PRs in; #314, #350, #351, #360, #361, #362, #370, #374, #375, #376 and 8 branches still to merge; one alembic head: #381 · **building**
- [ ] Owner decisions file complete 1–175 (140–142 on #308, 144 on #314, 158–175 on #370): #370 #381 · **in PR**
- [ ] Combined clip manifest and media pack pinned by the full kit: #386 · **not started**
- [ ] The full kit built from the train and installed on site: #302 · **not started**

## C. Owner sign-offs still pending

Each needs a recorded owner decision before it ships.

- [ ] en/ar/ru of the calm error screen and "Bu randevu için ön görüşmeniz tamamlandı." (decision 168): #382 · **waiting on owner/site**
- [ ] Gender-neutral Russian patient buttons (готов, закончил, устал, сам): drafts to write first (decision 175): #383 · **not started**
- [ ] One list: #328 report sheet en/ar/ru, #311 output wording, foot side-view words, #320 longer intro, RB-68 voice speed, the Ö animation, Vela's cloud voice sample (decision 179): #384 · **waiting on owner/site**
- [ ] Native-speaker review of the en/ar/ru texts signed on the AI-draft basis (decisions 144, 146, 147, 157, 160, 162, 165, 166, 170, 171, 175): #385 · **not started**
- [ ] ROUND2/ROUND3 documents for the P1–P15 / MEDLOG reconciliation: #5 · **waiting on owner/site**
- [ ] The owner's go on the v1.0.0 kit (decisions 138, 153): #303 · **waiting on owner/site**
- [x] Signed on 23 Dec: 158–179 (pregnancy week, story wait, revision 33, gate öykü note, sign-off list 1–7, Vida a man, read-back, T.C. extra lines, back-pain screen, booth errors, consent en/ar/ru, Vida's lines, Vela a woman, no staff button, designated model only, Russian feminine, Vida's voice, who speaks which lines, Dinle mouth, Vela's sample) (decisions 158–179): #370 · **done**

## D. Media: voices and videos

Owner: video and voice for Viva and Vida, voice for Vela, in every language.

- [x] Viva en/ar/ru: 1,986 clips + 15 settings lines rendered, on media/pack (decision 144): #314 · **done**
- [x] Viva's 16 hearing clips and the lean_in / cup_ear videos (decision 162): #353 #340 · **done**
- [x] Revision 33's 728 clips (tr/en/ar/ru) (decision 160): #350 · **done**
- [x] Vida's 5 masculine en/ar/ru lines re-rendered (decisions 164, 171): #314 · **done**
- [ ] Voices chosen by each character's sex, with a check (decisions 164, 172): #375 · **in PR**
- [ ] Final combined media pack: one manifest, mouth envelopes, on media/pack, pinned by the full kit: #386 · **not started**
- [ ] Vida: his male voice is chosen and he asks the prepared follow-up questions; count and render his lines in tr/en/ar/ru, his figure speaking (decisions 164, 171, 176, 177): #387 · **not started**
- [ ] Vela: a female on-prem voice set on site, a cloud voice sample for the owner; every unscripted line heard with her badge (decisions 103, 104, 172, 177, 179): #388 #375 · **waiting on owner/site**
- [ ] Every character's voice and picture in sync for every line and language, Viva's mouth on "Dinle" (`claude/av-sync`, no PR yet) (decision 178): #389 #318 · **building**
- [ ] The 349 catalogue lines that failed on 22 Dec re-rendered on the free on-prem provider: #403 · **waiting on owner/site**

## E. Booth UX, design and motion

- [ ] Layout fits every screen: no overlap at 960×960, dynamic sizing, the new designs (`claude/design-polish`, kit 3b): #390 #329 · **building**
- [ ] Viva still when idle, a nod only after an event: #391 #376 · **in PR**
- [ ] Ö animation on the T.C. screen: the colourful orb fills the Ö now and then (`claude/orb-tc-fill`) (decision 156): #392 · **building**
- [ ] Calm error screen with a reference code; a staff banner instead of a button (decisions 168, 173): #393 · **building**
- [ ] Keyboard-first: admin sign-in, the T.C. from a keyboard, typed answers mid-interview: #394 · **building**
- [ ] Russian: Viva and Vela in the feminine (`claude/ru-feminine`) (decision 175): #395 · **building**
- [ ] All booth languages, Arabic formal plural, read-back in the patient's language (decisions 144, 157): #314 · **in PR**
- [ ] Listening by voice activity, quality meter, distance hint (decision 162): #340 #353 · **in PR**
- [ ] Vida shown when named, Vela voice-only (decisions 162, 164, 172): #341 #318 · **in PR**
- [ ] T.C. and microphone messages; glass/squircle buttons (decisions 162, 166): #363 · **in PR**
- [ ] Fluid layout, keypad keyboard, answer echo, real checkboxes: #329 · **in PR**
- [ ] "Sorun bildir" redesign: #328 · **in PR**
- [ ] No flash of the old screen on load: #366 · **in PR**
- [ ] Viva looks away while the T.C. is typed (decision 45): #320 · **in PR**
- [ ] Body map follow-up (no render storm, crisp masks): #360 · **in PR**
- [ ] Read-along letter timing and research reading data (decisions 163, 170): #351 · **in PR**
- [ ] RB-68 voice speed (text and picture size are done) (decisions 129, 132): #272 · **waiting on owner/site**
- [x] Orb design: booth and admin, favicon on both panels (decision 156): #367 #368 #379 · **done**

## F. Admin panel

- [ ] Whole-panel redesign: grouped menu, ⌘K, Genel bakış, Ayarlar, Sorular merged, tables, unslop tokens (`claude/admin-redesign-2`) (decision 150): #396 #362 #361 #327 #319 #324 · **building**
- [ ] Bağlantılar redesign: impact first, honest states; P0s in kit 3b: #397 #374 · **in PR**
- [ ] Kiosk hataları: codes, list, badges, per-kiosk limit reset (decision 168): #398 · **building**
- [ ] Honest endpoints N1–N9, model-down banner and backfill (N7) (decision 162): #343 #356 · **in PR**
- [x] Admin design pass and question management: #281 #282 · **done**

## G. Safety and clinical correctness

- [ ] RED in the staff view (verified on site) (decision 145): #286 #312 · **in PR**
- [ ] "Bilmiyorum" to a red flag: non_red + Yanıtlanmadı (verified on site) (decision 145): #287 #312 · **in PR**
- [ ] Told red flags asked, then confirmed (decisions 152, 160): #288 #312 #350 · **in PR**
- [ ] Model note and lanes clean; disabled lanes skipped: #289 #279 #356 · **in PR**
- [ ] Decision 148 staff line; gate questions → öykü note (decisions 148, 161): #335 #372 · **in PR**
- [ ] Told facts not asked again (decision 152): #336 #326 #350 · **in PR**
- [ ] Family history only where needed; T0 order by the told complaint (decisions 151, 160): #337 #369 #350 · **in PR**
- [ ] Missing red flags: 33 must-add items, retinal detachment, fall, colic, pre-eclampsia (decisions 155, 158, 160): #338 #350 #365 · **in PR**
- [ ] Psychiatry gentle path (decision 160): #342 #350 · **in PR**
- [ ] Back-pain screen on back and leg pain (revisions 36–37) (decisions 167, 169): #350 · **in PR**
- [x] Narrative never strands the patient (verified, 240 visits): #333 #326 · **done**
- [ ] Model guard: no default name, optional allowlist, thinking off, token caps, ≤3.5 s patient wait (decision 174): #399 · **building**
- [ ] One pre-visit per appointment; resume; admin reopen (decision 168): #400 · **building**
- [ ] Sim round 31 and a live-model round: #301 #310 · **in PR**
- [ ] Lane evals on the designated model with thinking off: #12 · **not started**

## H. Production readiness (53-item audit)

36 ok → 43 with the four audit PRs; the rest below.

- [ ] Clock, load test, backups, liveness, entrypoint, limits, audit: #344 #345 #347 #348 #352 #355 #349 · **in PR**
- [x] Pod-health alerts, acceptance speech round trip, chaos drill, no-certificate kiosks, N8 gate: #357 #358 #359 #306 #371 · **done**
- [ ] Last code gaps: retention last-run in health, api docs off on-prem, dependency scan in the kit build: #401 · **not started**
- [ ] Site and owner actions: certificates expire 9 Jan 2027, boot without a login, off-box backups, clock source, 10-kiosk load test, real admin: #402 #15 · **waiting on owner/site**

## I. Retest and acceptance on site

- [x] The 9-visit sample-patient retest (decision 138): #290 · **done**
- [x] ≥10 rounds × 20 visits × 2 booths on the hotfix kits (rounds 1–17): #271 · **done**
- [ ] Test-data purge after every round: #404 · **building**
- [ ] Full-kit acceptance checklist (install, drill, acceptance, rounds with thinking off, six sizes, admin walk, GPU check, kiosk facts, voices): #403 · **not started**
- [ ] Pilot on real volunteers (after v1.0.0): #16 · **waiting on owner/site**

## J. Release

- [ ] Docs for v1.0.0, the v1.0.0 tag and GitHub release, the final media pack on media/pack: #304 · **not started**
- [ ] Default branch to main, close #271, remove stale branches, close #241: #405 · **not started**

## Nobody is working on these yet

- **Certificates expire 9 Jan 2027** (STT and appointment services): pins or renewed certificates (#402). Suggested: the on-site session sets the two SPKI pins now, after the owner's yes.
- **Final combined media pack** (#386): suggested: the release-train agent builds one manifest and pack once #314, #350, #353 are in.
- **Vida's lines** (#387): decisions 176–177 are given; suggested: a voice agent counts his follow-up lines, quotes, renders them in 4 languages and adds them to #386.
- **Vela's cloud voice sample** (#388, decision 179): suggested: the voice agent renders a four-language sample for the owner.
- **Vela's on-prem voice on site** (#388): suggested: the on-site session picks a female voice of the hospital TTS after #375 is in a kit.
- **Russian neutral buttons** (#383): suggested: the ru-feminine agent drafts them with back-translations for the owner.
- **Owner sign-off list** (#384, #382): suggested: the build session sends one short list to the owner.
- **Native-speaker review** (#385): suggested: the owner names reviewers; a docs agent prepares the per-language lists.
- **Production code gaps** (#401): suggested: a small agent on the train (retention last-run, api docs off, dependency scan).
- **Lane evals on the designated model** (#12): suggested: the on-site session runs `onvizitctl eval --lane all` after kit 3b.
- **Interview typing (keyboard-first part 3)** (#394): suggested: the booth agent of #390 adds it.
- **Department mapping import confirmation** (#296), **kiosk GPU check and kiosk facts**, **the 349 failed catalogue lines** (#403): suggested: the on-site session reports them on #271.
- **Admin follow-ups**: "Test ve kabul" acceptance runs and test devices (need an API), hearing events as a monitoring source (#396): suggested: the admin redesign agent after the main pages.
- **Release wrap-up** (#405): default branch to main, stale branches, #241: suggested: the build session at the tag.
- **RB-68 voice speed** (#272): built for nothing yet; the owner decides (#384).

## Where things are
- Coordination with the on-site session: #271 (board comment 7965307617).
- Owner decisions: `docs/handoff/owner-decisions.md` (158–175 on `claude/decisions-158`, #370).
- This roadmap as a file: `docs/handoff/ROADMAP-v1.md` on `claude/decisions-158`.
- Production audit: `docs/handoff/onprem-prod-readiness.md` (#349). Release audit: `docs/handoff/release-verification.md`.
- The roadmap of 22 Dec is in this issue's edit history.
