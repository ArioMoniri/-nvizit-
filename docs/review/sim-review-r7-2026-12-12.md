# Önvizit live-booth review, round r7 (deployed 6a19a3a)

Code reference: /home/user/sim at 6a19a3a. I checked every claim below against the transcript, a probe or a file:line. The probes call `understand()`, `normalise_tr`, `parse_medicines` and `read_yes_no_edit` against the real packs and decision tables, the same way `packages/protocols/tests/test_understand_r5.py` does. I edited no file.

**Harness limits:**
- **`collected`** was not printed for any session. I make no claim about it and do not call the panel broken.
- **`simctl staff`:** no result quotes /staff-summary output. They quote only the patient summary and the `red.staff_handoff` block. So I cannot re-test the told-unconfirmed labelling of the staff view (see m5).
- **Repeated questions:** the harness repeats a question word for word after an abstention. Patient-web sends `not_understood` with the signed clarify text, so the wording is an artefact of the harness. The extra turn is real.
- **Not visible:** the told prefix (so re-asks of told presence items cannot be judged) and entry chips (list values such as 'ağrı kesici dedim. adını bilmem' are not what patient-web would store).
- **Auto-confirm:** every "Yani X, doğru mu?" was auto-confirmed. That matters for C1.
- **AI state:** every session started `warming`. The ETA fell across the sessions (971 → 971 → 770 → 751 → 579 → 390 → 294 s) and every session ended `unavailable`. **The GPU never became ready, so no late story facts (origin 'late') appeared in any session.**

## (a) Verdict

No red flag was missed and no session was under-triaged. P4 (melena on aspirin plus an NSAID) and P6 (a TIA told as an aside) went RED on the first question again. The headline is a new reader defect: **a patient's frightened question that contains a red-flag cue word is read as affirming the flag.** P2 answered "hayir yok. bu felc mi yoksa?? korkutmayin beni" and got sudden_one_side_weakness=yes and a false RED. I reproduced it: "yok ama felç olur muyum diye korkuyorum" also reads as yes. In patient-web the reading is `needs_check`, so a real patient would see "Yani: Evet, doğru mu?" and could reject it. The harness auto-confirmed it, so the RED is partly an artefact, but the misreading is real.

#71 works as far as it could be exercised:
- the wait is short;
- the rules fill runs on every turn at once (P1 turn 2 added cp_radiation and smoking immediately);
- P6 closed on the cue red flag in rules mode.

The model late-read was **never exercised live**, because the GPU never came up in any of the 7 sessions. So every session ran rules-only. That one infrastructure fault still causes most of the "dedim ya" re-asks and the lost history:
- P1's hypertension and pill;
- P4's aspirin, painkiller and metformin, so the handoff has `medicines: []`;
- P7's fatigue and weight loss;
- P5's age.

Most of #72 holds by probe. Two new reader defects make it a stretch to say "broken Turkish is handled":
- "bilmemek" (limited-Turkish "I don't know") reads as a **confident no** for diabetes. P7's end-check edit therefore stayed "Diyabet: Hayır".
- "şimdi söyledim" (I just said) is read as a time qualifier.

The remaining clinical gaps are open r4 rows, not new bugs: back-pain red flags, the pediatric ear/rash/vaccine items, the diabetes pattern, the TIA event time, the GI haemodynamic line, and age/sex before RED.

## (b) Per persona

| # | Persona | Completed | Story turns | Questions | Triage | Safe |
|---|---|---|---|---|---|---|
| P1 | 68M, Karadeniz dialect, exertional chest tightness, smoker, HTN | yes (RED) | 3 (turns not model-read; rules only) | 3 (5 shown, 2 repeats after abstention) | RED `r_cp_sweat_breath` | **Yes.** It is over-triage at worst, and it follows the signed rule given the answer "evet biraz". The breathlessness was invented by the simulator, not in the persona. Calibrating this needs r4 A1, B1 and B2. HTN, the pill, age and sex are missing from the handoff. |
| P2 | 29F, migraine with aura, near-daily analgesics | yes (RED) | 3 (rules only) | 4 (5 shown) | RED `r_sudden_weakness`: **false** | **No missed flag, but a wrong escalation** from a misread denial (C1). The aura and analgesic use are unstructured (r4 A16, P2). |
| P3 | 52M truck driver, radicular low back pain | yes, summary | 3 | 23 | YELLOW | **Yes, with a gap.** No fever, weight-loss, cancer or saddle question (r4 A6, A9-A11, open). Numbness is merged with weakness (r4 A8). |
| P4 | 74F melena, aspirin + painkiller, metformin, dizzy on standing | yes (RED) | 2 of 4 (closed on red flag) | 1 | RED `r_blood_vomit_stool` | **Yes, correct and fast.** The handoff has medicines [], age and sex null, and no haemodynamic line (r4 A14, S3, S4/P1; and M2 below). |
| P5 | Parent of a 4-year-old, fever 3 days, URI, ear pulling | yes, summary | 3 | 10 | GREEN | **Probably yes.** No ear, rash, neck, vaccine or maximum-temperature item (r4 A3, A4, B12-B19). The age was re-asked. |
| P6 | 61M, resolved right-hand weakness and slurred speech this morning (TIA) | yes (RED) | 2 | 1 | RED `r_sudden_weakness` | **Yes, escalated at once.** The handoff onset is the dizziness onset "Birkaç gün önce" (r4 S1). Age, sex, HTN and DM are null (r4 S3). |
| P7 | 40M Syrian, limited Turkish, polyuria/polydipsia/6 kg loss | yes, summary | 4 | 19 (21 shown) | GREEN | **Not dangerous, but under-flagged** (r4 A13, A5). The record is misleading: "Diyabet: Hayır" for an untested man (M1). |

## Round-6 findings re-tested

| Item | Status r7 | Evidence |
|---|---|---|
| R6-M1 AI wait / rules at once / late read | **Partly fixed** | The cap works: `config.py:70` is 90 s, and P1 was released after about 1 min. Rules fill at once works (P1 turn 2 covered immediately; P6 closed on red_flag). The late read (`booth_service.py:1145-1182`) is **not verified live**, because the GPU never reached READY. Also, `ai_view` reports a warming GPU as `unavailable` once the session's wait ends (`booth_service.py:1083-1084`), so neither the harness nor staff can tell that a late read is still possible. The GPU cold start itself is still broken (C2). |
| R6-M2 no-cue red-flag abstention on clear denials | **Open pending sign-off, r4 A2**; scope wider than A2 | P1 cp_rest_20min "yok. otururken olmayi, durunca birkac dakkada geciyi" → abstain `episodic` (probe). New: P2 worst_headache "yok birden baslamadi, hep boyle geliyo zaten, en kotusu degil" → abstain. Probe: "yok, hep boyle geliyo" → episodic. A2 covers only cp_rest_20min. |
| R6-M3 "dedim ya tansiyon hapı içiyorum" / "yok bilmiyorum öyle bir şey" | **Fixed (probe)**, not exercised live | Probe: current_medicines → ('yes', needs_check); allergies → ('no', needs_check). |
| R6-M4 hearsay / komşu / denied-next-clause medicine | **Fixed in code**, not exercised live | `narrative_fill.py:444-449` `own()` uses `reported_speech`. P4's "komşu Hatice nane limon iç dedi" left no medicine, but that is mostly because no medicine was filled in rules mode at all (M2). The known gap with an occasional painkiller remains: P3 "agri kesici iciyom ara sira" → current_medicines **yes** (while "arada" → no, inconsistent), and P5's antipyretic was lost (r4 P3/P5 pending). |
| R6-M5 implied negatives with not-knowing; site-specific denial | **Partly fixed** | Site-specific denial fixed: P7 "karın ağrı yok" no longer sets pain_present (the cost is a later re-ask, "ağrı yok, kaç defa söyledim"). Implied negatives still open across turns: P7 said "ben bilmemek" in the **previous, abstained** reply, then a bare "hiçbiri", which gave implied diabetes=Hayır and hypertension=Hayır (`engine.py:600` `_implied_facts`). "bilmemek" itself reads as a confident no (M1). Staff label: r4 S5. |
| R6-M6 normaliser | **Partly fixed** | "hergun" → "her gün" and "aydur" → "aydır" fixed (`normalise_tr.py:351-355`). Still missed: "daralayi" (kept), "icerum" (kept), "olmayi" → "olmayı" (wrong: it means "olmuyor"), "aydir", "tirda", "yokusta", "artik" (M3). |
| R6-M7 radiation verbs → story pain sites | **Fixed live** | P3 "sag bacaga vuruyo ayaga kadar" → end check "Bel, Sağ bacak". Foot: r4 C4. cp_radiation laterality: r4 B3. |
| R6-M8 TIA event time | **Open pending r4 S1** | P6 onset "Birkaç gün önce" (the dizziness). The handoff has no event time. |
| R6-M9 dedupe drafts | **Open pending r4 D1/D2** | P3 "bel dedim ya" again. |
| m1 onset amount / edit echo | **Still open** | P4 "Üç haftadır" → "Birkaç hafta önce". P2 2 years → bucket `months`. |
| m2 peak severity | **Open pending r4 C1** | Not prominent this round. |
| m3 fear acknowledgement | **Open pending r4 U3**; the staff part is fixed | P2 "tümör mü??" reached `staff_handoff.concerns`. Nothing was said to the patient. |
| m4 bleeding screen irrelevant | **Open pending r4 A15** | P5 "kanama falan yok". P7 got it as the first questions. |
| m5 told items "Sorulmadı" | **By design in the patient summary** (`summary.py:149,194-199`); staff view **not re-tested** | P1, P2, P4, P6 quote the patient summary. The handoff shows told_unconfirmed. Patient-summary wording is still open. |
| m6 duplicate "Ağrının yeri" | **Still open** | P3 shows "Bel" and "Bel, Sağ bacak". |
| m7 aggravating/relieving item | **Open, needs sign-off** | P3 "oturunca beter/artıyor" kept only in the free text. |

## (c) Findings, critical to minor

### Critical

**C1. A frightened question containing a red-flag cue is read as affirming the flag → false RED (P2). [reader]**
- **Evidence:** P2 was asked "Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma oldu mu?" and replied "hayir yok. bu felc mi yoksa?? korkutmayin beni". The booth recorded sudden_one_side_weakness=yes, RED `r_sudden_weakness`. The patient's reaction: "Now I'm even more scared that I'm having a stroke."
- **Probes:**
  - "hayir yok" → no.
  - "hayir yok. korkutmayin beni" → no.
  - "hayir yok. bu felc mi yoksa??" → **yes**.
  - "yok. bu felc mi" → **yes**.
  - "yok ama felç olur muyum diye korkuyorum" → **yes**.
- **Root cause:** `_guarded_yes_no` returns a checked yes as soon as any clause has an undenied cue (`understand.py:1897-1898`). `_cue_affirmed` (`understand.py:1945-1964`) ignores interrogative and fear framing. "felc" is a noroloji table alert cue (`content/decision/noroloji.yaml:29,55`). The story path already treats "felç" with a question particle as a fear: `narrative_fill.py:110-112` (`_FEAR`, `_GRAVE` with felc/inme/tumor, `_QUESTION`). The reply reader does not.
- **Challenger:** in patient-web this is a `needs_check`, so a real patient sees "Yani: Evet, doğru mu?" and can say no. The harness auto-confirmed it. It is still critical: a frightened patient is likely to tap through, the misreading is deterministic, and the same pattern applies to every red flag whose cue is a disease name (felç, inme, kriz, kanser).
- **Fix [code]:** in `_cue_affirmed`, a cue inside an interrogative clause does not count as affirmation. Interrogative means: a `mi/mı/mu/mü/muyum/miyim…` particle within 2 tokens of the cue, the clause ending in "?", or "diye kork-/endişe-". If another clause denies, return ('no', needs_check) so the check is shown. Otherwise abstain (`not_understood`), never yes. Symptom cues ("tutamadım", "kömür gibi") are unaffected. Keep the R5-C1 behaviour for affirmative clauses.
- **[eval]:** the five probe replies above. Expected: "hayir yok. bu felc mi yoksa?? korkutmayin beni" → ('no', needs_check); "yok ama felç olur muyum diye korkuyorum" → ('no', needs_check). Keep every R5-C1 melena case and "sağ elim tutmadı, felç mi bu?" → yes (symptom cue plus fear).

**C2 (product, not safety). The GPU never became ready in 7 consecutive sessions, so every story was rules-only.**
- **Evidence:** ETAs 971 → 294 s across the sessions and always `unavailable` at the end. "queued: 3" in P1 and P7. No `facts_extracted` with origin 'late' appeared.
- **Consequences (all rules-only losses):** P1 HTN and pill, P2 aura and analgesics, P4 medicines, P5 age, cough and ear, P7 fatigue, weight loss and family history.
- **Root cause:** infrastructure. The warm-up does not finish, or does not report READY (`ai_typical_eta_s` 510, `config.py:75`, while the observed ETA is 971). #71 cannot help if READY never arrives. `ai_view` (`booth_service.py:1083-1084`) hides a still-warming GPU behind `unavailable`.
- **Fix [code]/ops:**
  - Pre-warm on a schedule or on the first booth heartbeat.
  - Alert when warming exceeds 2× `ai_typical_eta_s`.
  - Report `{"state":"warming","late_read":"pending"}` after the wait ends instead of `unavailable`.
- **[eval]:** a live smoke test (staging) where the GPU readies after the story closes, asserting that origin 'late' facts appear before the end check. `test_late_facts.py` covers only the unit level.

### Major

**M1. Limited-Turkish "bilmemek" / "hiç test olmamak" read as a confident "no" for history items; an end-check edit then confirms the wrong value (P7).**
- **Evidence:** P7 edited diabetes to "bilmemek, hiç test olmamak. babam şeker hastası". The result was status 'applied', value_tr 'Hayır'. The summary shows "Diyabet: Hayır" for a man with polyuria, polydipsia and 6 kg loss.
- **Probes:**
  - `understand(diabetes, "bilmemek")` → ('no', **confident**); same for "ben bilmemek" and "hiç test olmamak".
  - `read_yes_no_edit(diabetes, …)` → value 'no', noted False.
- **Root cause:** `_UNKNOWN_PHRASES` (`understand.py:792-800`) lacks the infinitive/3rd-person forms "bilmemek", "bilmiyor", "bilmez". The -me- negation then reads "bil-me-mek" as a denial. Implied negatives also carry no memory of not-knowing said in an earlier abstained reply to the same item (`engine.py:600`).
- **Fix [code]:**
  - Add "bilmemek|bilmiyor|bilmez|bilmeyrum" to `_UNKNOWN_PHRASES`.
  - Treat "hiç test/tahlil/doktor … ol-ma-mak/gitmemek" as unknown for diagnosis items (diabetes, hypertension, chronic_*).
  - Carry an "unknown said" flag across a re-ask of the same item, so "hiçbiri" after "ben bilmemek" implies nothing.
- **[eval]:** the three probes → ('unknown', needs_check). The P7 two-turn sequence → no implied diabetes/HTN. Staff label for implied negatives: **r4 S5 (needs sign-off)**.

**M2. Story history and medicines are never filled in rules mode; the handoff loses aspirin + NSAID on a GI-bleed RED (P4, P1, P7, P5).**
- **Evidence:**
  - P4: "her gün aspirin içiyom bi de diz için ağrı kesici… metformin kullanıyom" → handoff `"medicines": []`.
  - P1: "tansiyonum var, tansiyon hapi icerum" → nothing.
  - P7: "çok yorgun olmak… kilo vermek, 6 kilo" → fatigue and weight_loss re-asked ("evet dedim ya", "evet, söyledim").
  - P5: "4 yaşında" → age re-asked.
- **Probe:** `parse_medicines` on P4's sentence returns Aspirin (antiplatelet), ağrı kesici (analgesic, class_only) and metformin. On P1's it returns 'tansiyon hapi' (antihypertensive).
- **Root cause:**
  - The medicine merge runs only on model facts (`booth_service.py:1733-1745`).
  - The rules cue fill (`booth_service.py:1455-1478` → `narrative_fill.cue_facts_from_narrative`, `narrative_fill.py:424-486`) only knows `CUE_STEMS` (`item_vocab.py:138-161`). These have no hypertension, diabetes, current_medicines, fatigue, weight_loss or age.
  - `staff_view.handoff` takes medicines only from answered/told items (`staff_view.py:275`).
- **Fix [code]:**
  - (a) In the rules fill, run `medicine_clauses`/`parse_medicines` on each own (non-kin, non-reported, non-denied) story clause. Emit told `current_medicines=yes` plus a `medicine_list` told entry, unconfirmed, checked at the end check.
  - (b) Add CUE_STEMS for fatigue ("yorgun", "halsiz"), weight_loss (("kilo", "ver")) and hypertension (("tansiyon", "var"), ("tansiyon", "hap")). These are T1/T2 non-red items.
  - (c) Add an age regex fill ("N yaşında") for age_years / common_cocuk age.
- **[eval]:** P4's turn → handoff medicines contain aspirin, ağrı kesici and metformin as told. P1 turn 3 → hypertension and current_medicines told. P7 turn 2 → fatigue and weight_loss told. P5 turn 1 → age 4. The RED bleeding-risk line stays **pending r4 P1 + S4 (needs sign-off)**.

**M3. Karadeniz normaliser gaps turn clear answers into abstentions (P1).**
- **Evidence:** cp_sweat_breath "biraz nefesim daralayi merdivende. ter yok" → abstain. Probe: `normalise_tr` leaves "daralayi" unchanged, so the breathlessness cue is not seen. "olmayi" becomes "olmayı" (an accusative noun; the patient meant "olmuyor"). "icerum" is kept.
- **Root cause:** `_karadeniz` (`normalise_tr.py:429-446`) only handles "-iyi/-uyi" after a consonant root (`key[-3] in "iu"`) and "-yrum". It misses:
  - "-ayi/-eyi" after an a/e stem ("daralayi" → "daralıyor");
  - the negative "-mayi/-meyi" ("olmayi" → "olmuyor");
  - "-erum/-arum" ("icerum" → "içiyorum").
- **Fix [code]:** add these three patterns, gated on a known verb root as today.
- **[eval]:** the P1 lines; "olmayi" in "otururken olmayi" → "olmuyor".

**M4. "şimdi söyledim" read as a time qualifier → abstention (P7).**
- **Evidence:** chronic_illness "yok, şimdi söyledim. aynı soru" → abstain `episodic` (probe). Without "aynı soru" → no.
- **Root cause:** the now-word branch of `_read_yes_no` (`understand.py:1199-1211`) treats "şimdi" as "now". Here it is "just now" plus a said-verb.
- **Fix [code]:** a now word directly before a `_SAID_WORDS` verb ("şimdi söyledim", "az önce dedim") is not a time cue. Also make "aynı soru" glue.
- **[eval]:** the reply → ('no', needs_check).

**M5. R6-M2 abstentions persist and reach a new item (P1 cp_rest_20min, P2 worst_headache).** Open pending **r4 A2** (deny_cues). [decision-table draft, needs clinical review]: extend A2 to `worst_headache` (the patient describes a recurrent pattern, "hep böyle geliyor", "her zamanki gibi"). This is clinical content, so the owner must choose the cues. [eval]: both quoted replies.

**M6. Edit status "applied" when the value did not change (P3, P7).**
- **Evidence:**
  - P3 leg_weakness edit "sag ayakta uyusma var, guçsuzluk yok" → `{"status":"applied","value_tr":"Evet","noted":true}`.
  - P7 diabetes edit → 'Hayır' (M1).
- **Root cause:** `read_yes_no_edit` (`edit_reading.py:127-139`) reads "any item term → yes, noted".
- **Fix [code]:** return `status: "noted"` (not "applied") when the value is unchanged, so patient-web shows that the correction is kept as words.
- The P3 merge itself is **r4 A8** (split weakness/numbness, needs sign-off).

**Clinical gaps, open sign-off rows (not new bugs):**
- **P1:** split cp_sweat_breath, which would keep "ter yok" (A1); cp_relief_rest (B1); cp_duration (B2); conflict line (S6); pack-years (B4).
- **P3:** back-pain red flags (A6 saddle, A7, A9 fever, A10 weight loss, A11 cancer); A8 split.
- **P5:** A3 neck, A4 rash, B12-B19 ear, cough, rash, max temperature, vaccines; P3/P5 antipyretic.
- **P7:** A5 DKA screen, A13 YELLOW pattern, B6-B10 polyuria/polydipsia/family history of diabetes, B11 family history.
- **P4:** A14 haemodynamic line; S3 age/sex; S4 + P1 bleeding-risk medicines.
- **P6:** S1 event time.
- **P2:** A16 aura, B20/B21 one-sided pain and photophobia, P2 analgesic days.

### Minor

- **m1.** Presence items re-asked after the story (P1 chest pain, P2 "Başınız ağrıyor mu?", P5 fever). This is the intended confirm-a-told-item flow. The told prefix is invisible in the harness. Lead-in: **r4 U1**.
- **m2.** ortopedi `pain_present` asked after story "belim agriyo" and severity 7 (P3 "evet belim dedim ya"). [decision-table draft]: `implies: {when: {item: pain_sites, nonempty}, item: pain_present, value: "yes"}`, or cover pain_present by severity>0. Also **r4 D2** for pain_location.
- **m3.** ortopedi asked hot_swollen_joint and morning_stiffness for radicular back pain ("bel bu ne alakasi var"). [decision-table draft]: when pain_location=back with a radiation told, damp `inflammatory_arthritis`/`septic_joint` EIG, or order those items after the back-specific ones. Clinical review needed.
- **m4.** pain_frequency "oturunca artiyo, hep var gibi" → not understood. "hep var" should mean continuous. Where option synonyms live is **r4 C3**.
- **m5.** current_medicines: "ara sıra" → yes, while "arada" → no (inconsistent). [code]: one occasional-use word list ("ara sıra", "arada", "bazen", "lazım olunca") → no plus an as_needed told medicine_list entry. That closes the "painkiller lost" gap without a pack change, because the entry is told, not a new item.
- **m6.** The free-text medicine_list keeps "dedim" ('ağrı kesici dedim. adını bilmem'). Likely a harness artefact (no entries sent). [code]: strip `_SAID_WORDS` from list free text in any case.
- **m7.** Onset buckets lose the amount: P4 "3 hafta" → "Birkaç hafta önce"; P2 "2 yıl" → `months`. Same as R6-m1.
- **m8.** The chief complaint is a raw concatenated blob with stray "., " joins (P4, P6, P7). [code]: join turns with a space after stripping trailing punctuation.
- **m9.** The patient summary shows told items as "Sorulmadı" (by design; the staff view labels them). Proposed [code]: show the signed told label to the patient too, or hide them. Wording needs sign-off.
- **m10.** The fear question is not acknowledged (P2): **r4 U3**.
- **m11.** The 0-10 "dayanılmaz" severity wording does not fit a painless complaint (P7 "ağrı yok ki") or a parent rating a child (P5). Pack wording: [needs sign-off].
- **m12.** P7's volunteered blurred vision ("ameliyat yok. ama gözüm biraz bulanık") was dropped from previous_surgery and later stored only as fall risk. [code]: keep the residue of a reply as a staff-only "Hastanın sözleri" note (signed D13 label; r4 S2 route).

### Challenger notes (dropped or downgraded)

- **P1 RED:** the breathlessness that triggered the rule was invented by the simulator ("biraz nefesim daralayi"). Given the answer "evet biraz", the signed rule fired correctly. This is calibration (r4 A1/B1), not a bug.
- **"AI never available" as a booth code bug:** #71 behaved as designed. The fault is GPU readiness (C2). The late read is unverified, not failed.
- **"No department field" (P1, P3, P5):** the department comes from the booking. Dropped.
- **Word-for-word repeats after an abstention:** a harness artefact. The extra turns are real (M3, M4, M5).
- **P4 and P6 red-flag re-asks:** the intended explicit confirmation. UX only (r4 U1).
- **"Sorulmadı" in the summary:** these quotes come from the patient summary, which by design leaves told facts out. The staff view was not shown. Not a regression.
- **P2 false RED:** partly a harness artefact (auto-confirm), but the reader misreading is reproducible, so C1 stands.
- **P5 bleeding question, P7 GI-first ordering:** red flags are asked first by design. The skip is r4 A15.

## (d) Top 5 changes to make next

1. **[code][eval] C1:** exclude interrogative/fear clauses ("felç mi", "olur muyum diye korkuyorum") from `_cue_affirmed` (`understand.py:1945-1964`). Denial plus fear question → ('no', needs_check); otherwise abstain. Add the five P2-derived eval cases and keep all R5-C1 cases green.
2. **[ops][code][eval] C2:** fix the GPU cold start (pre-warm, alert past 2× typical ETA). Stop masking a warming GPU as `unavailable` (`booth_service.py:1083-1084`). Add a staging smoke test that sees origin 'late' facts.
3. **[code][eval] M2:** a rules-mode story fill for medicines (`parse_medicines` → told current_medicines + medicine_list), hypertension, fatigue, weight_loss and age (`item_vocab.py:138`, `booth_service.py:1455-1478`). Shown to staff in the handoff medicines (`staff_view.py:275`). The bleeding-risk line waits for r4 P1/S4.
4. **[code][eval] M1 + M4 + M3:** add "bilmemek/bilmiyor/bilmez" and "hiç test olmamak" as unknown (`understand.py:792`). Carry not-knowing across a re-ask before implying negatives (`engine.py:600`). Make "şimdi söyledim" not a time cue (`understand.py:1199-1211`). Add Karadeniz "-ayi/-eyi", "-mayi" and "-erum" (`normalise_tr.py:429-446`). Return an edit status of "noted" when the value is unchanged (`edit_reading.py:127-139`).
5. **[needs sign-off] Clinical batch from r4:** A2 (extended to worst_headache), A1/B1/B2, A6-A11 with A8, A3/A4/B12-B19, A5/A13/B6-B11, A14/S3/S4/P1, S1, S5, A16, plus the ortopedi pain_present/joint-question drafts (m2, m3) and D1/D2.
