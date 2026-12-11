# Önvizit live-booth review, round r4 (deployed 927ea88)

**Where the code references come from.** Round 4 ran against deployed main **927ea88**, which includes #54
(polarity safety), #55 (de-duplicate questions) and #56 (answer-turn integrity). The review panel read code
at origin/main **00102a5**, which is 927ea88 plus the docs-only #57, so this time its checkout matched the
deployed code. I re-checked every file:line below at origin/main **dfddb0e**. That is 00102a5 plus #58,
which merged after the run (see "Work not yet deployed"). #58 touches only `content/decision/dahiliye.yaml`,
the story foot fill in `narrative_fill.py`, and docs. "(probe)" means that I ran `understand()` or a
`narrative_fill` function directly on the patient's real reply, using the worktree sources. All personas
are synthetic. No code or content was changed.

## (a) Verdict

Round 4 is **safe on the outcomes that matter**.
- Both hidden emergencies went RED after one question each: the TIA ("sağ elim tutmadı … dilim dolaştı …
  geçti zaten") and the melena on aspirin plus an NSAID. Unlike round 3, the TIA RED came without a delay.
- No red flag was missed and no persona was sent home unsafely.
- The #54 polarity work holds both live and by probe:
  - "ateş mafi" gives a confident no.
  - "evet bu sabah oldu ama geçti" gives a checked yes.
  - "yok, sadece merdivende sıkışıyor" gives a checked yes.
  - "hayır şimdi yok" to the TIA question abstains.
- Fabricated `blood_group` and `weight_kg` are gone.

Round 4 is **not yet safe to call clean**, because the record the doctor reads can still be wrong or thin:
- **One critical defect.** A relative's diagnosis became the patient's own. "bana söylenmedi. babam şeker
  var" was recorded as the patient's diabetes (probe: `('diabetes', needs_check)`). When the patient
  rejected it at the end check, the rejection did not reach the source answer. The summary then read
  "Diyabet: Hayır" next to "Önceki sağlık durumları: Şeker hastalığı".
- **The reader now abstains often, and the same question comes back word for word.** This happened 6 times
  in 5 sessions, 3 of them on `current_medicines`. The signed clarify text for that item never fires,
  because patient-web does not post `not_understood` after an abstention.
- **Told facts are still lost.** Medicines in the story are not cue-filled. "simdi agrim yok" closes the
  pain module, so the kardiyoloji implication `pain_sites ⊇ gogus` is silently dropped. Symptoms
  volunteered in a second clause of an answer are thrown away.
- **Clinical content gaps.** These are unchanged since round 3 and are waiting for sign-off: ortopedi red
  flags, the pediatri ear/rash/neck screens, nöroloji aura and analgesic days, kardiyoloji relief with
  rest, and family history.
- **The harness still hides two things** (see Orchestrator verification). The told prefix on a question
  (`question.told`) and the `correction` field are not printed. So M6 and the correction path could not
  be judged from transcripts.

## (b) Per persona

| # | Persona (synthetic) | Completed | Story turns | Questions | Triage | Safe? |
|---|---|---|---|---|---|---|
| P1 | 68M Karadeniz dialect, exertional angina, 40-year smoker, HTN | yes, summary | 3 | 17 (+1 repeat) | YELLOW (`y_chest_pain_exertion`) | Yes. YELLOW fits a stable exertional pattern. Relief with rest, the 6-7/10 exertional severity and the chest pain site were lost (patient added Göğüs at the end check). `cp_sweat_breath` = no conflicts with `exertional_dyspnea` = yes. |
| P2 | 29F migraine with aura, near-daily analgesics, fear of a tumour | yes, summary | 3 | 24 (+2 repeats) | GREEN | Yes. No red flag missed. Aura was recorded as `vision_change` = Hayır. Photophobia, one-sided pain and analgesic overuse are not structured. Medicines were asked 3 times. |
| P3 | 52M truck driver, sciatica, right foot numbness | yes, summary | 3 | 21 (+2 repeats) | YELLOW | Outcome yes, screen no. Saddle numbness, fever, weight loss, cancer history and progressive weakness were not asked. Numbness was stored as "güçsüzlük veya uyuşma". |
| P4 | 74F melena, aspirin + NSAID, DM | RED | 2 of 4 (closed on red flag) | 1 | RED (`r_blood_vomit_stool`) | Yes. The handoff has the told complaint and "ağrı kesici, aspirin, metformin". It lacks age, sex, melena descriptors, orthostatic symptoms and a bleeding-risk medicine flag. |
| P5 | Parent for a 4-year-old: fever 3 days, URI, ear pulling | yes, summary | 3 | 10 (+1 repeat) | GREEN | Probably yes. Ear, rash, neck stiffness, vaccines and maximum temperature were not screened. The antipyretic syrup answer was abstained on, then lost. |
| P6 | 61M TIA behind "baş dönmesi" (hand + speech, 15 min, resolved) | RED | 2 (closed on red flag) | 1 | RED (`r_sudden_weakness`) | Yes, fast. The handoff has the verbatim complaint and `narrative_alert` [weakness, speech]. It has no structured event time, age or vascular risk factors. |
| P7 | 40M limited Turkish, polyuria, polydipsia, 6 kg weight loss, father has DM | yes, summary | 3 | 16 (+1 re-ask after rejection) | GREEN | Triage acceptable. **The record is not safe**: it says both "Diyabet: Hayır" and "Önceki sağlık durumları: Şeker hastalığı". Family history, dry mouth and blurred vision were dropped. |

## Round-3 items re-tested

| ID | Status | Evidence (r4 transcript; probe at dfddb0e) |
|---|---|---|
| **C1** "mafi" read as yes | **FIXED** | P7: "yok, kan yok. mafi" and "ilaç mafi" gave Hayır. Probe: "ateş mafi" gives `('no', confident)`. |
| **C2** RED handoff has no clinical content | **IMPROVED** | P4 `red.staff_handoff` has the trigger, the told complaint, the medicines and `narrative_alert`. P6 has the complaint plus [weakness, speech]. Still missing: age and sex, which are shown only if answered (`staff_view.py:180-181`); melena descriptors; a bleeding-risk medicine line; the time of the neuro event. → R4-M4. |
| **C3** "evet … ama geçti" swallowed | **FIXED** | P6 went RED after one question. Probe: "evet bu sabah oldu ama geçti" gives `('yes', needs_check)` (`understand.py:1066-1071`). |
| **C4** "yok, sadece … sıkışıyor" read as a confident no | **FIXED** | Probe: `('yes', needs_check)` on `chest_pain_present`. P1's end-check edit "Simdi yok, merdiven cikarken oluyi" came back `needs_clarification`, not no. The loop that follows is in R4-M3. |
| **M1** invented facts (blood group, weight) | **FIXED** | In all 5 completed sessions, blood group, height and weight show "Sorulmadı". No fabricated unknowns or numbers. |
| **M2** why_asked discards the answer | **FIXED** | P3: "yok. ne alakasi var" got the reason, then "Yani Hayır", then was recorded as no (patient-web `whyCheck`, `model.ts:495-500`). |
| **M3** edits lost on coded items | **IMPROVED** | P2 edits ("basin hep tek tarafi", "isiga bakamiyorum") are kept as notes and reach staff (`staff_view.py:55-63`), but the coded value does not change. P5's onset edit "3 gün önce" was "applied" and changed nothing, because `common_cocuk.yaml` has no `onset_amount`/`onset_unit`. → R4-m6. |
| **M4** severity twice; peak lost | **IMPROVED** | `pain_score` was not asked in any session (#55 cover). The peak is still lost: P1 "sifir. merdivende olunca 6 7" stored 0/10, and P2 "su an 3 … atak olunca 8 9" stored 3/10. Probe: candidates `[3, 9, 8]`, and only the first is kept. → R4-m3. |
| **M5** generic pain module vs kardiyoloji; dialect sites | **STILL PRESENT** | P1's end check showed "Ağrının yeri: Sol kol"; the patient added Göğüs. Verified root causes: (1) `_PAIN` (`narrative_fill.py:300`) has no "sikis", "baski" or "agirl", so "bogrum sikisiyi" names no site, although `bogrum` is a chest word (`narrative_fill.py:305`). (2) The draft implication `chest_pain_present yes → pain_sites [gogus]` (`content/decision/kardiyoloji.yaml:165`) is skipped when its target is not active (`decision_model.py:839`). The pain module is gated on `pain_present = yes` (`common.yaml:392-394`), and story "simdi agrim yok" set it to no. → R4-M3. |
| **M6** told presence items asked again | **NOT VERIFIABLE (harness); partly STILL PRESENT** | The API sends `question.told` (`booth_service.py:732`), but `sim_cli.py` does not print it (`view()`, lines 63-70). So the "dedim ya" replies on chest pain (P1), weakness (P6) and black stool (P4) may already be answered by the told prefix in the real UI. Still present regardless: fatigue (P7, "çok yorgun olmak"), which has no `CUE_STEMS` entry (`item_vocab.py:125-147`), and medicines (P2). → R4-M2, R4-H1. |
| **M7** "ama/bazen" second clause blocks the answer | **IMPROVED** (polarity fixed; data loss is new) | Probe: "karın ağrı yok. ama ağız kuru olmak hep" gives `('no', confident)`, which is correct. But the second clause (dry mouth, blurred vision) is discarded. → R4-M7. |
| **M8** hedges give the wrong confidence | **IMPROVED** | "bilmem. yok herhalde" gave unknown. Still failing: "eh biraz, yaslilik" gets no reading (probe `[]`), and "alerji yok bilmiyorum, hiç olmadı" gives `('unknown', confident)` (unknown wins first, `understand.py:1125-1126`). → R4-M1, R4-m1. |
| **M9** department clinical gaps | **STILL PRESENT** | No pack has changed. `content/packs/pediatri.yaml` has no items of its own. Ortopedi has no fever, weight-loss, cancer or saddle item (`ortopedi.yaml` ids at 26-95). No pack has aura, photophobia or family history (grep). All are proposed in `clinical-signoff-r3-2026-12-11.md` B1-B7 and await sign-off. → R4-M6. |
| **m1** bleeding screen asked early of everyone | **IMPROVED** (as specified) | `order_last: [severe_bleeding]` works. Still felt irrelevant in 4 of 7 sessions ("ne alakası var"). The conditional skip is sign-off item A3. → R4-m11. |
| **m2** DM/HTN re-asked after "başka yok" | **IMPROVED, partly reverted on purpose** | P7 was not asked `chronic_illness` after `chronic_conditions`. But #58 (merged after the run) removed that dahiliye cover on purpose, because it dropped illnesses outside the four options (`content/decision/dahiliye.yaml:6-8, 129`). Expect the general question back in round 5. Hypertension is still asked after a list that offered it (P7 "bu sordun zaten"; P1 `heart_history`). → R4-m2. |
| **m3** metformin dropped | **FIXED** | P4 handoff `medicine_list`: "ağrı kesici, aspirin, metformin". |
| **m4** complaint greetings; fear routing | **IMPROVED** | Probe: `complaint_from_narrative` strips "merhaba ya", and `concerns_from_narrative` finds "bu tümör mü ya cok korkuyorum". But when the fear is mid-turn it stays inside the complaint (probe span 11-75 keeps it), and a fear repeated in an answer turn is not captured. → R4-m9. |
| **m5** normaliser coverage | **IMPROVED** | "simdi agrim yok" → "şimdi ağrım yok"; "bogrum" was normalised in the complaint. Still raw: "senedur", "gosterem", "geldum", "çıkıyo", "yemiyo", and infinitive speech ("içmek", "olmak"). → R4-m13. |
| **m6** fear never acknowledged | **STILL PRESENT** | P2: "bu tümör mü ya cok korkuyorum" got the next question. The acknowledgement line is sign-off item C4. |
| **m7** AI cold start | **STILL PRESENT** | `eta_s` 511 in P1 and P2. The deterministic lane carried the story. → R4-m12. |
| **R2-C1** "şu an yok" is not a no | **FIXED** | P1 "dedim ya, merdivende sikisiyi. simdi yok" gave a checked yes (probe agrees). |
| **R2-C2** staff handoff | **IMPROVED** | Same as C2. |
| **R2-C3** why_asked keeps the answer | **FIXED** | Same as M2. |
| **R2-M1** edit_results, per-fact union | **IMPROVED** | `edit_results` is now visible: P1 `applied` ("Sol kol, Göğüs"), P2 `unmatched` kept as a note, P1 `needs_clarification`. The P5 onset no-op remains (R4-m6). |
| **R2-M2** no invented unknown | **FIXED** | Same as M1. The P2 "Karıncalanma: Hayır" is discussed under downgrades below. |
| **R2-M3** severity now vs peak | **STILL PRESENT** | Same as M4 (peak). Sign-off A1a/A1b. |
| **R2-M4** cue fill from the story | **IMPROVED** | Filled: `cp_character`, `cp_trigger`, `cp_radiation`, `smoking`, `hypertension`, `leg_weakness`, `urination_change`, `weight_loss`. Not filled: medicines (P2), fatigue (P7), child fever severity/maximum (P5), chest site (P1). |
| **R2-M6** TIA "hayır şimdi yok" abstains | **FIXED (probe)** | `sudden_one_side_weakness` "hayır şimdi yok" gives abstain `past_event`. Not said live. |
| **R2-M7** implied HT/DM; child's sex | **IMPROVED** | P5 sex came from "oğlum". P7's rejected implied diabetes exposed the source-answer bug (R4-C1). |
| **R2 m1/m2** dialect yes | **IMPROVED** | "mafi", "olmayi" and "bayilmadum" were read. "eh biraz, yaslilik" was not. |
| **R2 m8** pain questions before the end check | **FIXED** | Still holds. |
| **Known gap** "yok, sadece merdivende sıkışıyor" | **FIXED** | Same as C4. |

New probes this round:
- **Correction intent.** Not exercised in any transcript. The harness does not print `correction`.
  patient-web parses the field but ignores it (`schemas.ts:107-116`), so the patient gets a generic "not
  understood" and the same question again. → R4-m8.
- **Third-party and negated history.** "annemde tansiyon var" on `chronic_conditions` also gives
  `('hypertension', needs_check)`. R4-C1 is not limited to diabetes.

## (c) Findings, critical to minor

**R4-C1. A relative's diagnosis is recorded as the patient's own, and rejecting it does not clear the
source (P7).**
- Evidence: "Daha önce size bunlardan hangileri söylendi?" → "bana söylenmedi. babam şeker var, ben
  bilmiyorum" → `chronic_conditions` = [diabetes], which implied `diabetes` = Evet. The patient rejected
  the implied fact at the end check and was re-asked (answer Hayır). The final summary still shows
  "Diyabet: Hayır … Önceki sağlık durumları: Şeker hastalığı". `chronic_conditions` was never put into
  to_check.
- Root cause 1, verified: `_head_noun_match` (`understand.py:1617-1635`) takes any word that only one
  option has, unless it is negated right after (`_NEGATED_AFTER`, line 1614). It has no check for a
  relative (`_KIN` already exists at `narrative_fill.py:290`) and none for a negated "told" verb earlier
  in the clause ("söylenmedi"). Probe: "bana söylenmedi. babam şeker var…" gives `('diabetes',
  needs_check)`, and "annemde tansiyon var" gives `('hypertension', needs_check)`.
- Root cause 2, verified: `FactDecided` with `reject` only sets `fact.status = "rejected"`
  (`engine.py:469-470`). The implied fact's source answer is left as it is and is not shown for checking.
- Challenger: the harness auto-confirmed "Yani: Şeker hastalığı, doğru mu?". A real patient would have
  seen that check. It stays critical for two reasons. A patient with limited Turkish may well say "evet".
  And the rejection path is broken on its own: the summary contradicts itself after an explicit no.
- Work in progress: the medicine/condition lexicon branch already guards `_KIN` for the free-text
  `chronic_illness_list` (`medicines.py` `parse_conditions`), but not for the `chronic_conditions`
  multi-choice. PR #59's live panel would show "Şeker hastalığı" to the patient as soon as it is recorded,
  which helps them catch it but fixes nothing.

**R4-M1. Reader abstentions bring the same question back verbatim (P2, P3, P5, P1).**
- Evidence:
  - P3 `current_medicines`: "yok. agri kesici iciyom ara sira" → abstain `episodic` → same question → "duzenli yok" → Hayır. The occasional NSAID was lost.
  - P5: "düzenli yok, sadece ateş düşürücü şurup veriyorum" → `episodic` → same question.
  - P2: "dedim ya agri kesici iciyorum neredeyse hergun parol majezik" → `said_before` → same question, then `medicine_list` ("ucuncu kez soruyosunuz").
  - P2 `vision_change`: aura described → `episodic` → repeated, then recorded as Hayır.
  - P1 `exertional_dyspnea`: "eh biraz, yaslilik" → no reading → repeated.
  - All five are reproduced by probe.
- Root cause, verified:
  - `understand.py:1075-1077`: "sometimes" plus no gives abstain `episodic` for every item. On a *regular-use* question, "ara sıra … yok" is a no with detail.
  - `understand.py:1100-1101`: "dedim ya" plus content gives `said_before`, even when the content has a frequency word ("hergun") or a drug name.
  - patient-web: when there are no candidates, it dispatches a local `clarify` (`ChatScreen.tsx:282` → `model.ts:491-492` `guideReply(…, "unclear")`) and posts no `not_understood`. The engine uses the signed clarify text only when `not_understood` has been counted (`engine.py:559-560, 930-931`), so the signed `current_medicines` clarify ("Her gün veya sık sık içtiğiniz bir ilaç var mı?", `common.yaml:421-422`) never fires.
- Downgrade note: in the real UI, the second ask comes with patient-web's generic "unclear" guide line, not a bare repeat. The harness showed it as "asks again". The finding stands: no signed clarification, and the answer is lost.

**R4-M2. Medicines and fatigue told in the story are not captured (P2, P7).**
- Evidence: P2 turn 3, "neredeyse hergun agri kesici iciyorum parol majezik", covered nothing new. P7's
  "çok yorgun olmak" was followed by "Son zamanlarda … yorgun hissediyor musunuz?".
- Root cause, verified:
  - `_MEDICINE_CUE` (`narrative_fill.py:222`) is "kullan, ilac, hap, insulin, igne, surup, damla, krem, sprey, tablet". It has no "kesici", no "iç-" next to a medicine word, and no drug names.
  - `CUE_STEMS` (`item_vocab.py:125-147`) has no `current_medicines` and no `fatigue`.
  - With the model warming (eta 511 s), the deterministic lane is all there is.
- Work in progress: the medicine/condition lexicon branch (draft `content/lexicon/medicines_tr.yaml`, with
  parol, majezik, aspirin and metformin; `as_needed` frequency) parses `medicine_list` answers with confirm
  chips. That fixes the *answer* side. Wiring the same lexicon into the *story* cue fill is still needed.

**R4-M3. "simdi agrim yok" closes the pain module, so implied chest site and frequency are dropped (P1).
M5 is still present.**
- Evidence: P1 story turn 3 → `pain_present` = Hayır. to_check showed "Ağrının yeri: Sol kol". The edit
  "Simdi yok, merdiven cikarken oluyi" came back `needs_clarification`, and the same binary was offered
  again. The patient confirmed Hayır.
- Root cause, verified: see the M5 row. `pain_present` asks "Şu anda…" (`common.yaml:140-145`), and
  `t_pain` opens the module only on `pain_present = yes` (`common.yaml:392-394`). `decision_model.py:839`
  skips an implication whose target is inactive, so `pain_sites [gogus]` and `pain_frequency aralikli`
  (`content/decision/kardiyoloji.yaml:163-167`) never apply.

**R4-M4. RED handoffs lack what staff need in the first minute (P4, P6). C2 is improved, not fixed.**
- Evidence:
  - P4 `staff_handoff`: `age: null`, `sex: null`, `concerns: []`. The trigger is "Kusmukta veya dışkıda kan: Evet". "kömür gibi kapkaraydı, iki kere, geçen hafta" is not next to it, and nothing flags daily aspirin plus an NSAID in a 74-year-old.
  - P6: no event time or duration field, and no age.
- Root cause, verified: `staff_view.py:180-181` emits age and sex only when answered. RED ends the
  questioning by design (P10).
- Work in progress: the lexicon branch adds the parsed medicine list to the RED handoff ("hasta
  yazdı/düzeltti"). A bleeding-risk flag is not part of it.

**R4-M5. A double-barrelled red flag is answered for one half only (P1).**
- Evidence: "Göğüs ağrınızla birlikte soğuk ter ya da nefes darlığı oldu mu?" → "yok, ter olmayi" →
  `cp_sweat_breath` = Hayır. Later, `exertional_dyspnea` = Evet. Nothing flagged the conflict.
- Root cause, verified: one item covers two findings (`content/packs/kardiyoloji.yaml:41-48`). Probe:
  `('no', needs_check)`. The check card would read "Yani: Hayır", which still hides that breathlessness
  was never answered.
- Not in the r3 sign-off proposal.

**R4-M6. Clinical content gaps in the packs (P1, P2, P3, P5, P7). M9 is still present.**
- Ortopedi: no saddle anaesthesia, progressive weakness, fever, weight loss or cancer history.
  `leg_weakness` merges motor and sensory (`ortopedi.yaml:70-76`). Sign-off B1a-B1f.
- Pediatri: no ear, cough, rash, maximum temperature or antipyretic items (B2a-B2h). **Not yet proposed:**
  neck stiffness, a non-blanching rash red flag, and vaccination status.
- Nöroloji: no aura, photophobia, laterality or analgesic days. P2's aura was overwritten to
  `vision_change` = Hayır. Sign-off B3a-B3f, A6c.
- Kardiyoloji: no relief with rest; no episode duration (A5c `cp_duration`); smoking years (B4a). **Not yet
  proposed:** `cp_relief_rest` ("durunca birkaç dakikada geçiyor", said twice by P1).
- Dahiliye: polyuria, polydipsia and the hyperglycaemia follow-ups (B5b-B5e); family history (B5a, B7).

**R4-M7. Symptoms volunteered in an answer turn are thrown away (P7, P5, P3).**
- Evidence: "karın ağrı yok. ama ağız kuru olmak hep" → `abdominal_pain` = no, and dry mouth was dropped.
  "hiçbiri. ama gözüm biraz bulanık" → Hiçbiri, and blurred vision was dropped. P5's antipyretic and P3's
  "oturunca artiyo" were also dropped.
- Root cause: the clause split (#54, M7) picks the polarity clause and discards the rest.
  `_other_content` (`understand.py:1186`) only lowers confidence. No note is kept.

**Minor**
- **R4-m1.** "yok … bilmiyorum" is read as unknown, with confidence. P7 "alerji yok bilmiyorum, hiç
  olmadı" gives `('unknown', confident)`; P1 "yok bilmeyrum alerji" gives `('unknown', needs_check)`. The
  unknown phrase wins first (`understand.py:1125-1126`).
- **R4-m2.** Repeats that the dedupe table does not cover:
  - Ortopedi `pain_location` asked after the story gave Bel. "Bel" appears twice in the summary.
  - Hypertension asked after `chronic_conditions` or `heart_history` offered it.
  - Ortopedi asks `diabetes`, `chronic_illness` and `hypertension` in a row.
  - Correction to the panel: its proposed `covers: pain_location by pain_sites` is **unsafe**. `t_back_pain` opens the back-pain module, with its `bladder_bowel_change` red flag, on `pain_location eq back` (`content/packs/ortopedi.yaml:112-114`), so covering it would skip that module. Use an `implies` instead. Today that cannot be written, because implications accept only `eq` (`decision_model.py:406-418`), and the source is a multi-choice list.
- **R4-m3.** Peak severity is lost (R2-M3, M4). `severity` asks "Şu anda…" (`common.yaml:44-49`). For P7
  (no pain) and P5 (a parent) the 0-10 has no subject. Sign-off A1a/A1b.
- **R4-m4.** `chronic_illness_list` asks "Bu sağlık sorunlarının…" with nothing before it to refer to
  (`common.yaml:212-218`). P1's confused "hangi sorunlar? tansiyon var o kadar" was stored verbatim. The
  lexicon branch's `parse_conditions` would read "tansiyon" from it. Wording needs sign-off.
- **R4-m5.** `daily_limits` has no sitting/driving option and no "other" option (`ortopedi.yaml:95-107`).
  "oturmak. direksiyon basinda duramiyom" got no reading (probe `[]`). Sign-off A6e/A6f.
- **R4-m6.** The onset bucket is coarse. P2 "2 senedir" and P7 "iki ay" were both offered as "Birkaç ay önce
  ya da daha da önce". `edit_results` reports the bucket even when the summary shows "2 yıl önce". The P5
  edit is a no-op, because `common_cocuk.yaml` has no `onset_amount`/`onset_unit`. Sign-off A4a/A4b.
- **R4-m7.** The story is cut on a red flag with no bridge (P4, P6). In noroloji the RED screen text
  (`s_red_neuro`, `noroloji.yaml:141-143`, "Birisi hemen yanınıza gelecek…") differs from the summary's
  triage text (`noroloji.yaml:19`, "Size hemen yardımcı olacağız"). Both are signed. Sign-off C2 covers
  the lead-in.
- **R4-m8.** The correction intent is surfaced by the API but ignored by patient-web
  (`schemas.ts:107-116`). Not exercised live. Sign-off F2 decides what it does to the record.
- **R4-m9.** A fear clause in mid-turn stays in the complaint, and a fear repeated in an answer turn is
  lost (probe; `narrative_fill.py:148`). There is no acknowledgement either (C4).
- **R4-m10.** The patient summary shows "Sorulmadı" for told items. This is by design: the staff view shows
  "Hasta anlattı (doğrulanmadı)" (`summary.py:193-221`, `booth_service.py:2475`). In the staff view, the
  told medicines sit under `medicine_list`, while `current_medicines` reads "Sorulmadı". Labelling only.
- **R4-m11.** `severe_bleeding` still feels irrelevant to non-trauma complaints. Sign-off A3.
- **R4-m12.** AI warm-up eta 511 s (ops).
- **R4-m13.** Normaliser gaps: "senedur", "gosterem", "geldum", "çıkıyo", "yemiyo", infinitive speech.

**Simulator artefacts and downgraded claims (challenger):**
- "dedim ya" on chest pain (P1), weakness (P6) and black stool (P4): these may be met in the real UI by the
  `question.told` prefix, which the harness does not print. They are not counted as M6 failures. Red-flag
  and module-opening items are asked directly by design.
- The auto-confirmed "Yani …, doğru mu?" in P1, P3, P5 and P7 is the harness. R4-C1 stays critical anyway,
  for the reasons given there.
- "Karıncalanma: Hayır inferred from the aura sentence" (P2): no deterministic source was found. `_denied`
  clauses never write "no" in the cue fill. This is probably the model lane. One eval case, not a finding.
- "Summary shows Sorulmadı for told items" (P4, P6): downgraded to minor (R4-m10). The staff summary and
  handoff carry the told facts.
- "Tumour fear never recorded" (P2): overstated. In the story it reaches staff `concerns` (probe). Only
  the mid-turn copy and the answer-turn copy are lost (R4-m9).
- `sudden_speech_difficulty` "Sorulmadı" (P6): the speech alert is in `narrative_alert` in the handoff.
  Red flags are never filled from the story by design. Minor.
- YELLOW for months of stable exertional angina and GREEN for probable new diabetes are acceptable. RED
  would be over-triage.

## (d) Top 5 next changes

1. **R4-C1**: no option from a relative's or a negated "told" clause in `_head_noun_match`/`_option_match`.
   A rejected implied fact clears or re-checks its source answer.
2. **R4-M1 + R4-M2**: regular-use reading for `current_medicines` ("ara sıra" gives a checked no with a
   note; "her gün" gives a checked yes). `said_before` with a drug name or a frequency gives a checked yes.
   Post `not_understood` on an abstention so the signed clarify fires. Medicine lexicon in the story cue
   fill; a fatigue cue stem.
3. **R4-M3 + R4-M7**: add sıkış/baskı/ağırlık to `_PAIN`. Keep the second clause of an answer as a
   staff-visible note. Sign-off: open the pain module on any presence item.
4. **R4-M4 + R4-M5**: handoff shows "Yaş: sorulmadı", a bleeding-risk medicine line and the alert span.
   Staff conflict flag for `cp_sweat_breath` vs `exertional_dyspnea`. Sign-off: split the item.
5. **R4-M6**: send ortopedi, pediatri, nöroloji, kardiyoloji and dahiliye content (B1-B7, plus the new
   items named above) through clinical sign-off. **R4-H1**: fix the harness before round 5.

## Orchestrator verification (origin/main dfddb0e, probes on worktree sources)

The panel's checkout (00102a5) matched the deployed code this round, and its file:line references held at
dfddb0e: the only drift is `_PAIN`, which moved from line 298 to 300 after #58. One harness trap is new:
the shared `.venv` imports an **older** `onvizit_protocols` from another checkout (its `ItemTerms` has no
`question` field). A probe run with `python -I` and `PYTHONPATH` therefore reads old code, so the
worktree sources must go first on `sys.path`. With that done, my probes reproduce the panel's.

| Item | Panel verdict | Verified |
|---|---|---|
| C1 "ateş mafi" | FIXED | **Confirmed**: `('no', confident)`. |
| C3 "evet bu sabah oldu ama geçti" | FIXED | **Confirmed**: `('yes', needs_check)`. |
| C4 "yok, sadece merdivende sıkışıyor" | FIXED | **Confirmed**: `('yes', needs_check)`. |
| R2-M6 "hayır şimdi yok" (TIA) | not tested | **FIXED by probe**: abstain `past_event`. |
| F1 / R4-C1 kin and negation | critical | **Confirmed**: diabetes and hypertension from "babam…" and "annemde…". `engine.py:469-470` rejects only the fact. |
| F2 / R4-M1 abstentions | major | **Confirmed**: `episodic` ×2, `said_before`, `episodic` (aura), `[]` ("eh biraz"). The clarify path never fires (`engine.py:930`, `ChatScreen.tsx:282`). Real UI adds a generic guide line, so "verbatim" is a harness simplification. |
| F3 / R4-M2 medicine cue | major | **Confirmed** at `narrative_fill.py:222` and `item_vocab.py:125-147`. |
| F4 / R4-M3 pain gating | major | **Confirmed** at `common.yaml:392-394`, `decision_model.py:839` and `narrative_fill.py:300`. |
| F7 / R4-M5 double-barrelled red flag | major | **Confirmed**: `('no', needs_check)` for "yok, ter olmayi". |
| F8 / R4-M4 handoff age/sex | major | **Confirmed** at `staff_view.py:180-181`. |
| F10 / R4-m1 "yok bilmiyorum" | minor | **Confirmed**: `('unknown', confident)`. |
| F11 ortopedi `pain_location` cover | minor fix | **Corrected**: a cover would disable `t_back_pain`. Use an implication, which needs a `contains` predicate. |
| Karıncalanma inferred | dropped | **Agree**: no deterministic source. |
| M6 told prefix | not verifiable | **Agree**: `booth_service.py:732` sends `told`, and `sim_cli.py` drops it. |

**Work not yet deployed** (none of it was live in round 4):
- **#58, merged after the run into dfddb0e.** It restores `chronic_illness` in dahiliye (illness history
  is no longer dropped by the dedupe rule), and a foot is no longer recorded as a leg in the story
  `pain_sites` fill. It affects m2: expect the general illness question back in dahiliye. It does **not**
  change P3's "sağ ayak uyuşuyor" → `leg_weakness`, which comes from the separate `CUE_STEMS` entry
  `("ayak", "uyus")` (`item_vocab.py:128-130`).
- **Open PR #59, live collected-info panel.** The patient sees what was written down as the interview
  runs. This helps with R4-C1 (the wrong "Şeker hastalığı" is visible early), R4-M3 (the missing chest site
  is visible) and the "nobody is reading" experience in P2 and P5. It is display only and fixes no data
  path.
- **In progress, medicine/condition lexicon capture.** Confirm chips plus STT word confidence. It addresses
  `medicine_list` and `chronic_illness_list` answers, as-needed frequency, `_KIN` in condition lists, and
  medicines in the RED handoff. Partly covers R4-M2 (answer side), R4-M4 (medicines) and R4-m4. It does
  not cover R4-C1 (multi-choice), story cue fill, or R4-M1's `current_medicines` yes/no.

## Prioritised fix list

Sign-off key:
- **Yes**: changes `content/packs/**`, which is signed. Nothing changes there without clinical sign-off.
- **Draft**: changes `content/decision/*.yaml`, which are drafts that await review and may change now.
- **No**: code, tests or evals only.

Item ids in brackets refer to `docs/review/clinical-signoff-r3-2026-12-11.md`.

| ID | Sev. | Fix | Files | Sign-off |
|---|---|---|---|---|
| **R4-C1** | Critical | Drop a multi-choice hit whose clause has a relative (`_KIN`) or a negated "told" verb (söylenmedi, denmedi) and abstain instead. When an implied fact is rejected, remove the code from its source answer with an edit note, or show the source in to_check as a conflict. Evals: "babam şeker var", "annemde tansiyon var", "bana söylenmedi"; after rejecting implied diabetes, no "Şeker hastalığı" in the summary. | `packages/protocols/src/onvizit_protocols/understand.py` (`_head_noun_match`, `_option_match`), `narrative_fill.py` (share `_KIN`), `engine.py:469-470`, `packages/protocols/tests/test_understand.py`, `test_engine.py`, `evals/datasets/` | No |
| **R4-M1** | Major | Regular-use reading for `current_medicines`: "ara sıra/sadece … yok" gives a checked no with the clause as a note, and "her gün/neredeyse her gün/sürekli" gives a checked yes. Under `said_before`, a drug name or frequency word gives a checked yes. Read "biraz" (+ reason) as a checked yes. Post `not_understood` on every abstention so the signed clarify text is used. Metric: same question asked twice in a row, target 0. | `understand.py:1075-1077, 1100-1101`; `apps/patient-web/src/chat/ChatScreen.tsx:282`, `model.ts:491`; `engine.py:930`; tests, evals | No (uses the existing signed `clarify_templates`) |
| **R4-M2** | Major | Story cue fill for medicines: add "kesici", "iç-" next to a medicine word, and the draft drug lexicon to `_MEDICINE_CUE`. Fill `current_medicines` (yes) and `medicine_list` from `medicine_clauses`. Add a `fatigue` cue stem ("yorgun"). Reuse the lexicon from the in-progress branch. | `narrative_fill.py:222`, `item_vocab.py:125-147`, `content/lexicon/medicines_tr.yaml` (in-progress, draft), tests | No (lexicon is draft) |
| **R4-M3** | Major | Add "sikis", "baski", "agirl" to `_PAIN` so "boğrum sıkışıyor" names the chest. Open `t_pain` on any presence item (`pain_present`, `chest_pain_present`, `headache_present`) so draft implications are not skipped. At the end check, map "şu an yok ama ara ara oluyor" on a `needs_clarification` yes/no to yes plus a note. Eval: P1's story ends with `pain_sites ⊇ {gogus, sol_kol}` and `pain_frequency = aralikli`. | `narrative_fill.py:300`; `content/packs/common.yaml:392-394` (`t_pain`); `engine.py` edit path; tests | **Yes** for `t_pain` (with A7); No for the code |
| **R4-M4** | Major | RED handoff: show "Yaş: sorulmadı — lütfen sorun" when age or sex is missing. Add a deterministic bleeding-risk medicine line (aspirin, clopidogrel, warfarin, NOAC names, NSAIDs, "ağrı kesici"). Put the alert's verbatim story span next to the trigger, and the event time ("bu sabah, 15 dk, geçti") for neuro alerts. Optional patient item or staff prompt for orthostatic symptoms. | `services/api/src/onvizit_api/staff_view.py:175-187`, lexicon (draft), `services/api/tests/` | **Yes** for the new staff-only labels (section D) and B6; No for the code |
| **R4-M5** | Major | Split `cp_sweat_breath` into sweating and breathlessness. Until then, treat a reply that names and denies only one half as partial and clarify the other half. Flag `cp_sweat_breath = no` against `exertional_dyspnea = yes` as a conflict in the staff view. | `content/packs/kardiyoloji.yaml:41-48` (+ i18n); `understand.py`; `staff_view.py` conflicts | **Yes** (split, new conflict label); No for the interim code |
| **R4-M6** | Major | Pack content: ortopedi red flags (B1a-B1f); pediatri ear/cough/rash/max temperature/antipyretic (B2a-B2h) **plus new** neck stiffness, non-blanching rash and vaccination status; nöroloji aura, photophobia, laterality, analgesic days (B3a-B3f, A6c); kardiyoloji `cp_duration` (A5c), smoking years (B4a) **plus new** `cp_relief_rest`; dahiliye polyuria/polydipsia/hyperglycaemia (B5b-B5f); family history (B7). | `content/packs/{ortopedi,pediatri,common_cocuk,noroloji,kardiyoloji,dahiliye,common}.yaml` + `content/packs/i18n/**` | **Yes** |
| **R4-M7** | Major | Keep the non-answer clause of a reply as an evidence note on the recorded answer, shown to staff as the patient's extra words. Optionally run the cue fill over answer turns (never for red flags). | `understand.py` (`_clause_reading`, `_other_content:1186`), `services/api/src/onvizit_api/booth_service.py` (answer recording), `staff_view.py:55-63` | **Yes** for the staff label; No for the code |
| **R4-H1** | Major (process) | Harness: print `question.told`, `correction` and `abstain` with the clarify text. Stop auto-confirming needs_check candidates for at least one persona per run. Probe with worktree sources first on `sys.path` (the shared venv is stale). | `/tmp/.../sim/sim_cli.py` (`view()`, lines 55-86), `simctl` (not in the repo) | No |
| **R4-m1** | Minor | Unknown plus an explicit no or "hiç olmadı" gives a checked no ("Bilinen alerji yok"), never a confident unknown. | `understand.py:1125-1126`, tests | No |
| **R4-m2** | Minor | Draft dedupe: hypertension implied or covered by a `chronic_conditions`/`heart_history` answer, and ortopedi `pain_location = back` implied by `pain_sites ∋ bel` (an implication, **not** a cover, so `t_back_pain` still fires). Both need a `contains` predicate in the table loader. | `content/decision/{dahiliye,kardiyoloji,ortopedi}.yaml`, `packages/protocols/src/onvizit_protocols/decision_model.py:406-418` | Draft |
| **R4-m3** | Minor | Keep the second number of "şimdi X … olunca Y" as the peak. Add a peak severity item and reword `severity` for parents and complaints without pain. | `understand.py:1537` (`_now_first`), `content/packs/common.yaml:44-49`, `common_cocuk.yaml` | **Yes** (A1a, A1b); No for the code |
| **R4-m4** | Minor | Reword `chronic_illness_list` so it does not depend on an earlier question. Strip a leading question clause from free-text answers. | `content/packs/common.yaml:212-218`; free-text capture (lexicon branch `list_capture.py`) | **Yes** for the wording |
| **R4-m5** | Minor | `daily_limits`: add "Oturmak / araç kullanmak" and "Diğer". Store unmatched content as a note instead of asking again. | `content/packs/ortopedi.yaml:95-107`; `understand.py` | **Yes** (A6e, A6f) |
| **R4-m6** | Minor | Onset: add a longer bucket, plus `onset_amount`/`onset_unit` in `common_cocuk`. `edit_results` should report the detail value it stored. | `content/packs/common.yaml`, `common_cocuk.yaml`; `engine.py` edit results | **Yes** (A4a, A4b); No for `edit_results` |
| **R4-m7** | Minor | A bridge line when the story is closed on a red flag. Align the RED screen script with the RED triage text per pack. | `content/packs/noroloji.yaml:19, 141-143` (and the same pattern in other packs) | **Yes** (C2) |
| **R4-m8** | Minor | patient-web acts on `correction` (offers the end-check edit for that item). | `apps/patient-web/src/lib/schemas.ts:107-116`, `ChatScreen.tsx` | **Yes** for the behaviour (F2); No for the plumbing |
| **R4-m9** | Minor | Take a mid-turn fear clause out of the complaint and capture fear in answer turns into staff `concerns`. Add a signed acknowledgement. | `narrative_fill.py:148, 190`; `booth_service.py` | **Yes** for the acknowledgement (C4); No for the code |
| **R4-m10** | Minor | Staff view: show the told medicine list under `current_medicines` too, or label `current_medicines` "Hasta anlattı: ilaç listesi" when only the list was told. | `staff_view.py`, `summary.py:193-221` | **Yes** for the label (D); No for the code |
| **R4-m11** | Minor | Conditional `severe_bleeding` after `blood_vomit_stool = no` for non-trauma complaints. | `content/packs/common.yaml`, `content/decision/*.yaml` | **Yes** (A3) |
| **R4-m12** | Minor | Pre-warm the GPU before opening hours. Alert on `eta_s` > 120. | `infra/` | No |
| **R4-m13** | Minor | Normaliser entries for the r4 dialect quotes, with a round-trip eval. | `packages/protocols/src/onvizit_protocols/normalise_tr.py`, `evals/datasets/` | No |
