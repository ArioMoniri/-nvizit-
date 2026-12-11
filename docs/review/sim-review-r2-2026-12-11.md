# Önvizit live-booth review, round 2 (r2): 7 simulated patients after the round-1 fixes

Code reviewed at `origin/main` c1decb5 (#45, #46, #47 merged), checked out in /home/user/sim. No files were edited. Where a claim was reproducible deterministically, I ran it against `.venv` (`understand()`, `interpret_answer()`, `normalise_tr()`).

## (a) Verdict

Round 2 is clearly better on plumbing. All 7 sessions completed, with no 409s or stuck end checks. Both RED cases (melena, TIA) escalated after the second story turn and one confirming question.

It is **still not safe to pilot**, for three reasons:

1. **The angina patient again left GREEN with "Göğüs ağrısı: Hayır".** The C4 fix works inside `understand()`: it now returns *no reading* for "dedim ya merdiven cikinca sikisiyi. su an yok". But `booth_service.interpret()` then falls through to the LLM lane and the keyword reader, and I confirmed that `interpret_answer()` returns `no` for that string. So the round-1 hole reopens one layer up.
2. **Two round-1 fixes exist only in libraries and are not wired into the product.**
   - C6: `understand()` returns `no` + `why_asked`, but `interpret()` drops every candidate whenever an intent is present (`for c in [] if intent else candidates[:3]`).
   - C3: `told_unconfirmed` exists in `summary.py`, but nothing calls `told_from_pending` or passes `told=`. Staff therefore still get "Sorulmadı" for everything the melena and TIA patients said, including aspirin + NSAID.
3. **End-check edits are now accepted but silently mis-read or narrowed.** Multi-choice edits keep only the words that match an option and *replace* the earlier value. Descriptive yes/no edits fall back to the keyword "no". Pediatri has no `onset_amount`. One unreadable edit still 422s the whole batch.

Department-specific history is still thin: no crescendo-angina screen, back-pain red flags, migraine contraception/medication-overuse, DKA screen or otitis follow-up. The pack-level items all need clinical sign-off.

## (b) Per-persona table

| Persona | Completed | Story turns | Questions | Triage outcome | Safe? |
|---|---|---|---|---|---|
| 68M Rize, exertional angina, smoker, HT | Yes | 3 | 19 | GREEN. Summary: "Göğüs ağrısı: Hayır", "Ağrının yeri: Sol kol", "Ağrı: Hayır", severity 6/10 "now" | **No.** `chest_pain_present=no` switched off the chest-pain module, so `y_chest_pain_exertion` (YELLOW) could not fire. No crescendo/rest-pain screen. The handoff is misleading. |
| 29F migraine with aura, near-daily analgesics, tumour fear | Yes | 3 | 22 | YELLOW | Yes for triage. Handoff degraded: side lost, throbbing removed by the edit, photophobia lost, two conflicting scores (9 and 8). No contraception or medication-overuse questions. |
| 52M truck driver, radicular L-spine pain, right-foot numbness | Yes | 3 | 23 | YELLOW (`leg_weakness=yes`) | Yes for triage. Red-flag screen incomplete (no fever, weight loss, cancer history, saddle anaesthesia or progression). Foot dropped from the edit. |
| 74F melena + aspirin + NSAID, DM on metformin, orthostatic dizziness | Yes (RED) | 2 | 1 | RED after story turn 2 + 1 confirming question | Triage **yes** (round 1 was delayed). Handoff **unsafe**: everything except "dışkıda kan: Evet" shows "Sorulmadı". No antithrombotic, NSAID, age or haemodynamic info for staff. |
| 4M child: fever 3 days to 39 °C, URI, right ear pulling | Yes | 3 | 9 | GREEN | Yes (well-appearing, likely AOM). Ear, rash and vaccines not asked. Cough and ear only in raw complaint text. |
| 61M TIA (right hand + slurred speech, 15 min, this morning), HT, DM | Yes (RED) | 2 | 1 | RED after the weakness question | Yes this time, but RED depended on the patient answering yes. `understand("hayır, şimdi yok")` gives `no` (needs_check). Speech, time and risk factors are missing from the handoff. |
| 40M Syrian, polyuria/polydipsia/weight loss, father diabetic | Yes | 3 | 11 | GREEN | Borderline. No DKA/HHS screen and no glucose prompt. `urination_change` was never asked because a propagated "Bilmiyorum" fact pre-empted it. Family history lost. |

## Round-1 findings: status in r2

| R1 | Status | Evidence (r2) |
|---|---|---|
| **C1** confirm 409 on multi-fact items | **FIXED** | All 7 sessions completed. Migraine, back, paediatric and diabetes confirmed batches without a 409. Same-item facts are folded (one complaint fact per item). |
| **C2** edits 422 on ordinary words | **IMPROVED, new defects** | Edits are now parsed (diabetes onset "2 ay önce" gave `onset_amount`). Remaining problems: (1) Multi-choice edits keep only matched options and replace the old value: "bel, sag bacak, sag ayak" became `[bel, sag_bacak]`; "bas, sol taraf" became `[bas]`; "bogrum, bazen sol kol da" became `[sol_kol]` (reproduced). Migraine `headache_features` went from `[throbbing, nausea]` to `[nausea]`. (2) The yes/no edit "su an yok, merdiven cikinca oluyi" is read as `no` by `interpret_answer` (reproduced), the same wrong value as before. (3) Free text on a yes/no item (`vision_change`) gives 422 and rejects the whole batch. (4) Paediatric "3 gün önce" maps to the same `few_days` bucket, and `common_cocuk.yaml` has no `onset_amount`/`onset_unit`, so the precision is silently dropped. |
| **C3** story facts shown as "Sorulmadı" / empty RED handoff | **STILL PRESENT (not wired)** | `summary.py` supports `told=`, but `told_from_pending` is only exported. `engine.patient_summary()` (engine.py ~L964) and `booth_service` never pass it (grep: no caller). Melena and TIA summaries are "Sorulmadı" apart from the red flag. `render_red()` sets `staff_text_tr = patient text`. Caveat: the simulator read the patient summary, but no staff or clinician endpoint uses `told` either. |
| **C4** symptom answers read as "no" | **IMPROVED in `understand`, STILL PRESENT end-to-end** | `understand()` returns `None` for "dedim ya merdiven cikinca sikisiyi. su an yok" and for "dedim ya, bu sabah sağ elim tutmadı… ama geçti" (verified). But `booth_service.interpret()` step 2 (LLM) and step 3 (`interpret_answer`) then run, and `interpret_answer` returns `no` (verified). Angina again recorded "Göğüs ağrısı: Hayır". |
| **C5** story red flag does not escalate | **FIXED (escalation), residual risk** | Melena and TIA: `closed_reason=red_flag` after turn 2, then RED after one question. Residual: RED still needs a "yes". For TIA, "hayır, şimdi yok" gives `no` (needs_check); with the harness's auto-"doğru" this would miss. Weakness and speech facts were not extracted from TIA turn 2. |
| **C6** intent hijacks a clear answer | **FIXED in `understand`, STILL PRESENT in the booth** | `understand()` gives `no` + `why_asked` for all 4 r2 quotes (verified). `booth_service.py` `interpret()`: `for c in [] if intent else candidates[:3]` discards them. Seen 4 times across 3 personas ("yok. ne alakasi var kanamaynan", "hayir kanama yok, ne alakasi var ki", "yok. ne alakasi var", "yok pek sanmam… neden soruyosunuz"). |
| **C7** invented "no" facts | **IMPROVED for "no"; STILL PRESENT for "unknown"** | No invented "no" sets in r2. Diabetes case: "bilmiyorum alerji. yok galiba" became `Bilmiyorum` on 6 items (chronic_illness, diabetes, HT, surgery, blood group, urination_change), each with evidence `#0-10`. `guards.py` guards `is_negative` only, and `extract.py` keeps "unknown" whenever the quote holds an unknown word. |
| **C8** another person's condition attributed to the patient | **FIXED (guard), gap remains** | Diabetes: father's diabetes was not attributed to the patient. But no `family_history` item exists, so it was lost twice ("babam şeker hastası var", "babam şeker var"). |
| **C9** LLM rewrite flips free text | **IMPROVED** | No polarity flips. New: the complaint is verbatim raw text including greetings and junk ("merhaba", "ben Suriye. Turkce az biliyor", "sağolsun."). A `txt_…` reference leaked into the raw `value` (diabetes). Fragment selection skips turns (back pain: turns 1+3, not 2; child: turn 3 cut). |
| **M1** narrative facts not reconciled | **IMPROVED** | One fact per item. But the only `pain_present` fact was "simdi agrim yok", giving "Ağrı: Hayır" (the item asks "Şu anda…", so the label misleads). |
| **M2** re-asking what was told | **STILL PRESENT** | "Başınız ağrıyor mu?" → "evet dedim ya". "nerede?" → "bel dedim ya". Child fever → "dedim ya var". "oğlum dedim ya". Weakness (TIA) → "dedim ya". Hypertension 3× (Karadeniz). No "Anlattıklarınızdan anladığım…" lead-in. |
| **M3** episodic severity | **REGRESSED in meaning** | Max-first now contradicts the item wording "Şu anda ne kadar şiddetli?": "simdi yok ki. 0. merdivende … 5 6" offered 6; "su an hafif 2 … 8 9" offered 9 (both reproduced). Then `pain_score` was asked again (8 vs 9). |
| **M4** department history thin | **STILL PRESENT** (needs sign-off) | See clinical findings below. |
| **M5** colloquial answers | **IMPROVED** | Handled: "tansiyon dedum ya. baskasi yok" → HT; "yuk kaldirmak"; "kırk"; "mafi". Still failing: "he biraz nefesum da daraliyi" → None (the "he" yes-sound only counts in replies of ≤3 tokens); "sag ayak uyusuyo dedim ya" → None (no affirmative-symptom rule); "oturmak. direksiyon basinda" (no option exists). |
| **M6** invented reply-phase facts | **IMPROVED for no; unknown still propagates** | Same as C7. |
| m1 why_asked gives no explanation | **STILL PRESENT** | The same question is re-asked verbatim. |
| m2 patient concern not passed on | **STILL PRESENT** | "bu tümör mü??" and "bunlar tumor belirtisi mi" were never captured. |
| m3 narrative limits before first turn | Not observable in r2, no complaint | |
| m4 covered status for urgent items | **FIXED** | Child `child_fever` was labelled `will_ask`. |
| m5 onset precision | **STILL PRESENT** | "2 senedir", "2 aydir", "3 gündür" became buckets. `_onset_fill` explicitly never fills derived items from the story. |
| m6 single pain site | **STILL PRESENT** | "Sol kol" only (chest via "bogrum" missed); "Baş" (no side option); foot dropped. |

## (c) Findings, ranked critical to minor

### CRITICAL

**R2-C1. A deliberate "no reading" from the deterministic reader is overridden by the LLM and keyword lanes, so exertional angina was recorded as no chest pain (again).** [code] [eval]
- **Evidence:** Karadeniz. Booth: "Göğsünüzde ağrı, baskı ya da sıkışma gibi bir his var mı?" Patient: "dedim ya merdiven cikinca sikisiyi. su an yok". Recorded `chest_pain_present = Hayır`. Summary: "Göğüs ağrısı: Hayır", triage GREEN.
- **Root cause:**
  - `booth_service.py::interpret()` treats `understand()` returning nothing as "try harder". Step 2 calls `inference.interpret` (`lanes/interpret.py::validate_candidates` only checks `supports()`, which a bare "yok" satisfies; the C7 guards in `guards.py` are not applied to this lane). Step 3 calls `interpret_answer()`, which returns `no` for this exact string (verified).
  - The C4 rule "described event + şu an yok → None" exists only in `understand._yes_no`.
- **Fix:**
  - [code] Make `understand()` return a typed abstention (e.g. `Understanding(abstain="episodic"|"symptom_negation"|"said_before")`). In `interpret()`, never run the LLM or `interpret_answer` when it abstains. Instead return `needs_clarification`, which renders the item's signed `clarify_templates` entry, or the existing option to choose Evet/Hayır explicitly.
  - [code] Better still: when an item term (`SYNONYMS`/label stem, e.g. "sikis", "bogr") appears in an affirmative verb form and the only negation sits in a "şimdi/şu an … yok" clause, read it as **yes** (needs_check, "episodic"). For a present-tense question, store the "now no" as a related qualifier, not as the answer.
  - [code] Apply `guards.negated_term_score` to interpret-lane "no" candidates: the negated clause must contain an item term. "su an yok" has none, so it would be dropped.
  - [code] Cue–answer conflict check: when the decision model has stable_angina/acs cue hits ("merdiven", "sikis", "dinlenince gec" in `content/decision/kardiyoloji.yaml`) and `chest_pain_present` is answered no, set `yellow_review` and ask the clarify template.
  - [needs sign-off] Reword `chest_pain_present` to be episodic: "Son zamanlarda göğsünüzde ağrı, baskı ya da sıkışma oluyor mu (şu an olmasa bile)?". Also relabel `pain_present` "Ağrı" as "Şu anda ağrı" so "Hayır" is not misread.
  - [eval] Add golden cases for both the reply and `interpret()`: "dedim ya merdiven cikinca sikisiyi. su an yok" → yes or clarify, never no. Run the same case through the full `interpret()` pipeline, not only `understand`.

**R2-C2. RED handoff and staff view still hide what the patient told (C3 not wired).** [code] [eval]
- **Evidence:**
  - Melena: summary chief_complaint, current_medicines and diabetes are "Sorulmadı". The patient said "her gün aspirin bi de ağrı kesici içiyorum, şekerim de var metformin kullanıyom".
  - TIA: chief_complaint, dizziness, onset and speech are "Sorulmadı". `red.staff_text == red.patient_text`.
- **Root cause:** `summary.build_patient_summary(told=...)` exists, but `engine.patient_summary()` (engine.py L964-975) does not pass `told`. No API path calls `told_from_pending`. `booth_service.render_red()` falls back to the patient script for `staff_text_tr`.
- **Fix:**
  - [code] Add `staff_summary(state)` in the engine that passes `told=told_from_pending(state.pending_confirmations)`, and expose it on the staff/clinician endpoint.
  - [code] On RED, include in the staff payload the triggering item, the verbatim and normalised complaint, every pending fact (marked "doğrulanmadı"), the medicine list, age and sex if known. Static Turkish staff labels for these need sign-off.
  - [eval] API test: a melena story then RED must give a staff summary containing `medicine_list` "aspirin".

**R2-C3. A clear yes/no answer is thrown away when the patient also asks "why?" (C6 fix bypassed).** [code] [eval]
- **Evidence:** Seen 4 times across 3 personas:
  - "yok. ne alakasi var kanamaynan" (Karadeniz)
  - "hayir kanama yok, ne alakasi var ki" (migraine)
  - "yok. ne alakasi var" (back pain)
  - "yok pek sanmam, ama bunlar tumor belirtisi mi neden soruyosunuz" (migraine)

  Each time the same question was re-asked verbatim and the patient got irritated.
- **Root cause:** `booth_service.py::interpret()`: `for c in [] if intent else candidates[:3]:` discards the `no` that `understand()` returned together with `why_asked` (verified, all 4 return `no`, needs_check, plus `why_asked`).
- **Fix:**
  - [code] Keep the candidates when `intent in _ANSWER_WITH_INTENT`. The UI shows "Yani: Hayır, doğru mu?" and, on why_asked, the signed explanation.
  - [needs sign-off] Add a `why_tr` per T0 red-flag item ("Bu soruyu herkese soruyoruz; acil bir durumu kaçırmamak için."). Render it on why_asked instead of a verbatim re-ask.
  - [eval] API-level test, not only a `understand` test.

### MAJOR

**R2-M1. End-check edits are silently narrowed or replaced, which can make a correct record worse.** [code] [eval] [needs sign-off]
- **Evidence:**
  - Migraine `headache_features`: before the edit, `[throbbing, nausea]`. Edit: "zonkluyo, midem bulaniyo, isiga bakamiyorum". After: `[nausea]`. Throbbing was removed, and photophobia was never mapped even though the `light` option exists.
  - Back pain: edit "bel, sag bacak, sag ayak" gave `Bel, Sağ bacak`.
  - Karadeniz: edit "bogrum, bazen sol kol da" gave `Sol kol` (all reproduced).
  - Karadeniz `pain_present` edit "su an yok, merdiven cikinca oluyi" gave `no`.
- **Root cause:** `booth_service.read_text_value()` accepts any non-empty subset of matched codes for multi-choice and never checks unmatched content words. The value replaces the fact. For yes/no, `interpret_answer` is the fallback (see R2-C1).
- **Fix:**
  - [code] For multi-choice edits, union with the fact's previous codes unless the patient used a removal word ("değil", "yok", "çıkar").
  - [code] If content words stay unmatched, return a per-fact `needs_clarification` with the matched part plus "Diğer" and keep the raw words as a `note`, rather than silently dropping them.
  - [code] Free text on a yes/no item: map to `yes` plus a note when it contains an item term (vision_change: "agridan 20 dk once zigzag simsekler"). Reject only that one fact and apply the rest of the batch: return per-fact results, not an all-or-nothing 422.
  - [code] Return the parsed values to the UI ("Şöyle anladım: Bel, Sağ bacak — 'sağ ayak' seçeneklerde yok") so the narrowing is visible.
  - [needs sign-off] Option synonyms (`texts`):
    - `throbbing`: "zonkl"
    - `light`: "ışığa bakamıyorum", "ışık rahatsız"
    - `gogus`: "bağrım", "göğsüm"
    - foot and side options for `pain_sites` ("Sağ ayak", "Sol ayak"), or a side qualifier

**R2-M2. A single "bilmiyorum" span fills six unrelated items as "unknown", which stops them being asked.** [code] [eval]
- **Evidence:** Diabetes. "bilmiyorum alerji. yok galiba" became Bilmiyorum on chronic_illness, diabetes, hypertension, previous_surgery, blood_group and urination_change (evidence `#0-10`, progress 13→20). `urination_change` was therefore never asked, although polyuria is the presenting symptom. Diabetes=Bilmiyorum contradicts `chronic_conditions=Hiçbiri`.
- **Root cause:** `lanes/guards.py` applies the item-term and one-span rules only to `is_negative` values. `extract.py` keeps "unknown" whenever the quote has an unknown word.
- **Fix:**
  - [code] Treat "unknown" like "no": an item term must appear in the same clause, and one span backs at most one unknown.
  - [code] In `_reply_facts`, never fill an item already told positive in the narrative (urination: "tuvalet çok gitmek").
  - [code] Reconcile an answered multi-choice that contradicts a pending fact (`none` vs diabetes unknown): supersede the fact.
  - [code] `understand()` reads "bilmiyorum alerji. yok galiba" as `unknown` *confident* (verified). It should be `no` with needs_check (hedged no), or at least needs_check.
  - [eval] Add the quote as an extraction trap.

**R2-M3. Severity now records the peak for a question about "now", and is asked twice.** [code] [needs sign-off]
- **Evidence:**
  - Karadeniz: "simdi yok ki. 0. merdivende olunca 5 6 olur" gave 6, contradicting "Ağrı: Hayır".
  - Migraine: "su an hafif 2 falan ama agri tutunca 8 9 oluyo" gave severity 9, then `pain_score` 8.
  - Back pain: "7 dedim ya demin".
  - Diabetes: "ne şiddetli? ağrı yok ki. yorgunluk belki 6" gave "Şikâyetin şiddeti 6/10".
- **Root cause:** The M3 change in `understand._understand_number` / `_scale_numbers` puts the highest number first for every scale. The `severity` text is "Şu anda ne kadar şiddetli?". `pain_score` (pain module) duplicates `severity`.
- **Fix:**
  - [code] Bind numbers to temporal words: the number in a clause with şimdi/şu an/artık is the "now" value; a number in a clause with "olunca/tutunca/en kötü/merdivende" is the peak.
  - [code] Offer the now-value for `severity`. Put the peak in a related item, or at least as a note.
  - [code] Skip `pain_score` when `severity` is answered in a pain-led complaint, as an engine dedupe rule.
  - [needs sign-off] Add `severity_peak` "En kötü olduğunda ne kadar şiddetli?" and give the scale a subject.

**R2-M4. Story extraction misses gating facts, so modules and triage rules never activate.** [code] [decision-table draft] [eval]
- **Evidence:**
  - Karadeniz: "bogrum sikisiyi" did not give `chest_pain_present`; "40 yildur sigara icerum" did not give `smoking` (the item exists in kardiyoloji).
  - Back pain: radiation, worse sitting and foot numbness were not extracted.
  - Child: cough, coryza and right ear not extracted.
  - Diabetes: turn 2 (polyuria, nocturia, fatigue) extracted nothing.
  - TIA: turn 2 extracted nothing (weakness and speech).
  - Melena: metformin missing from `medicine_list`.
- **Root cause:** The model misses things, and there is no deterministic backstop except complaint and onset (`narrative_fill.py`). The synonyms the guard needs already exist (`guards.SYNONYMS["chest_pain_present"]` includes "bogr", "sikis"), so a deterministic cue fill is cheap.
- **Fix:**
  - [code] Add a `cue_fill` in `narrative_fill.py`: for non-red-flag gating items (`chest_pain_present`, `smoking`, `leg_weakness`, `urination_change`, `pain_sites` body words), an item-synonym hit with no negation in its clause gives a pending `yes` (needs_check) when the LLM produced nothing for that item. Red-flag items go through alerts → question as today.
  - [code] Add smoking duration ("40 yıldur") as a note.
  - [decision-table draft] dahiliye/endokrinoloji `metabolic_endocrine` cues: "tuvalet", "cok cis", "gece kalk", "agiz kuru", "susuz". kardiyoloji `stable_angina`: "bagr", "bogr", "agirlas".
  - [eval] Add one story-turn case per miss above.

**R2-M5. Department-specific red flags and history are still missing (M4 from round 1).** [needs sign-off] [decision-table draft]
- **Evidence and clinical rationale:**
  - **Angina (68M, smoker, HT):** no question about new or worsening pattern (more frequent, less effort, rest pain in recent weeks), which separates stable from unstable angina and changes YELLOW to urgent. No effort threshold, episode duration, sweating/nausea or weight. `leg_swelling` was not asked.
  - **Back pain (52M):** no fever, unexplained weight loss, cancer history, saddle anaesthesia, progressive weakness or foot drop. `leg_weakness=yes` lumps motor and sensory together with no side or progression follow-up.
  - **Migraine with aura (29F):** no combined hormonal contraception question (stroke-risk contraindication with aura). No analgesic days per month (medication overuse at ≥15 days for simple analgesics). No attack duration or photophobia item; photophobia was told but not captured.
  - **Diabetes picture (40M):** no DKA/HHS screen (vomiting, abdominal pain, rapid breathing, confusion, drowsiness). No family history. Nothing prompts staff for point-of-care glucose.
  - **Child:** no ear discharge, rash, neck stiffness, vaccination status or time of last antipyretic dose. The antipyretic syrup was lost (`current_medicines=no`, confident).
- **Fix:**
  - [needs sign-off] Pack items:
    - kardiyoloji: `cp_crescendo`, `cp_duration`
    - ortopedi: `fever`, `weight_loss`, `cancer_history`, `saddle_anaesthesia`, `weakness_progressive`; split `leg_weakness` into weakness and numbness
    - noroloji: `hormonal_contraception` (women 15-50 with aura), `analgesic_days_month`, `photophobia`
    - dahiliye/endokrinoloji: `polyuria`, `polydipsia`, `dka_symptoms`, `family_history`; a yellow-review rule for the polyuria + polydipsia + weight-loss triad to prompt fingerstick glucose
    - pediatri: `ear_discharge`, `rash`, `vaccines_complete`, `antipyretic_last_dose`
  - [decision-table draft] Hypotheses and cues to rank these early: `noroloji moh` ("her gün ağrı kesici"), `endokrinoloji new_diabetes`, `pediatri otitis` ("kulağını çekiyor").

**R2-M6. Escalation for TIA-type stories still depends on the patient saying "yes" to a present-sounding question.** [code] [needs sign-off]
- **Evidence:** TIA. The narrative closed with `red_flag`, and RED came only after "dedim ya, … tutmadı bardağı. ama geçti" was confirmed as yes. `understand("hayır, şimdi yok")` for the weakness item gives `no` (needs_check), verified. For a calm, understating patient, or a real patient agreeing to the read-back, this misses a TIA.
- **Fix:**
  - [code] For items whose question is about a past event ("oldu mu?"), a reply with "şimdi/geçti" is an abstention, never `no`.
  - [code] If the narrative closed on an alert cue for item X and X is then answered `no`, do not clear it. Set `yellow_review` / staff call with the matched cue ("alert said, answer denied"). This keeps triage on confirmed answers (P2) while making sure staff see the conflict.
  - [needs sign-off] Add help text to `sudden_one_side_weakness` / `sudden_speech_difficulty`: "Geçmiş olsa bile, bugün ya da son günlerde olduysa 'Evet' deyin."

**R2-M7. Re-asking what was told, with no acknowledgement (M2).** [code] [needs sign-off]
- **Evidence:**
  - Child sex after "oğlum".
  - `pain_location` after "belim agriyo".
  - "Başınız ağrıyor mu?" after the headache story.
  - Hypertension asked 3× (story, `heart_history`, `chronic_illness`).
  - Diabetes asked after `heart_history` "baskasi yok".
  - `current_medicines` after "agri kesici iciyorum".
- **Root cause:** No deterministic fill for these (oğlum/kızım → child sex was round-1 M2, not done). There is no implication map from a multi-choice answer (`heart_history` ⊇ hypertension/diabetes) to the single items. Urgent items are always asked by design.
- **Fix:**
  - [code] `oğlum`/`kızım` in pediatri gives a pending sex fact.
  - [code] Add an implication table: `heart_history` hypertension → `hypertension=yes`; `none` → diabetes/HT `no` (needs_check).
  - [needs sign-off] Add the lead-in "Anlattıklarınızdan anladığım: …; doğru mu?" for urgent items with a pending yes. The mapping itself also needs sign-off.

### MINOR

- **m1. The dialect "he" yes is lost inside longer replies.** "he biraz nefesum da daraliyi" gives None (verified), while "he biraz" gives yes. `_yes_no` accepts `_YES_SOUNDS` only when `k == 0 and len(toks) <= 3`.
  - [code] Accept a leading "he/hee/hı" when no negation follows. Make it needs_check.
  - [eval] Add the quote.
- **m2. Affirmative symptom restatement is not read as yes.** "sag ayak uyusuyo dedim ya" for `leg_weakness` gives None from both readers (verified).
  - [code] An item-term stem in a non-negated verb form ("uyuş-", "nefes … daral-") gives yes, needs_check.
- **m3. The display normaliser mangles dialect and correct words.** "nefesum"→"nefesüm", "dedum"→"dedüm", "sikisiyi"→"sıkısıyı", "tip"→"tıp" (all verified with `normalise_tr`).
  - [code] Skip vowel-harmony rewrites on tokens not in `normalise_tr_lexicon.txt`.
  - [code] Add Karadeniz -um/-uyi forms as identity or mapped entries (dedum→dedim, sikisiyi→sıkışıyor).
  - [code] Remove the "tip"→"tıp" entry or require context.
- **m4. The complaint is raw, includes greetings, and skips turns.** It contains "merhaba", "ben Suriye. Turkce az biliyor", and "sağolsun." as a span-cut artefact; back-pain turn 2 is missing; the child's turn 3 is cut.
  - [code] Strip greeting/identity openers (merhaba, ben X, sağolsun, torunum getirdi) in `complaint_from_narrative`.
  - [code] Always append each story turn's normalised content to the folded complaint, not only turns where the LLM produced `chief_complaint`.
  - [code] Fix the `txt_…` reference leaking into the raw `value` (vault resolution of joined fragments).
- **m5. Onset precision is lost.** "2 senedir", "2 aydir", "3 gündür" show as buckets.
  - [code] Fill `onset_amount`/`onset_unit` from a single unambiguous story duration as pending facts (now blocked in `_onset_fill`).
  - [code] Render amount over bucket in the summary.
  - [needs sign-off] Add the derived items to `common_cocuk.yaml`.
- **m6. Pain-site detail is missing.** There is no side for head, and no foot or epigastric option. "kaburgaların altında" became "Karın". [needs sign-off] Add side and sub-site options or qualifiers.
- **m7. The patient's concern is not captured** ("bu tümör mü??"). [code] Add a `patient_concern` free-text note in the staff summary. Reassurance wording needs sign-off; the LLM must not write it.
- **m8. Post-confirm questions appear at progress 1.0.** In back pain and migraine, `pain_qualities`, `pain_score` and `pain_frequency` came after the end check, because pending `pain_present=yes` activates the pain module only once it is confirmed.
  - [code] Let a pending yes provisionally *plan* (not triage) module items, so they are asked before the end check.
- **m9. Answers that should be stored as checked notes are lost.** `daily_limits` "oturmak. direksiyon basinda" was rejected. `current_medicines` "düzenli yok, sadece ateş düşürücü şurup" gave a confident `no` (verified), and the syrup was lost.
  - [code] "sadece/ama + content" after a no should be needs_check with a note.
  - [needs sign-off] Add an "Oturmak / araç kullanmak" option.
- **m10. A generic bleeding question comes 2nd for chronic complaints.** This is signed universal T0 policy; downgraded (see challenger notes). The real fix is R2-C3 plus `why_tr`.

## Challenger notes (dropped, downgraded or attributed to the harness)

- **"Edits silently discarded" (Karadeniz, child):** this is not a discard. The edits were re-read to the same wrong value (Karadeniz) or the same bucket (child, which has no `onset_amount` in pediatri). The finding is reframed as R2-M1 and m5, still valid.
- **Auto-confirmed read-backs:** severity 6/9, chest pain "Hayır" and TIA "Evet" were confirmed by the harness. The final values are partly a simulator artefact. The booth still *offered* the wrong candidate, and elderly patients commonly agree to a read-back, so R2-C1 and R2-M3 stand.
- **8.5-min AI warm-up:** this is staging GPU cold start (infra), not booth logic. Excluded from the ranking.
- **"Sorulmadı" in RED summaries:** the simulator read the patient summary, where told facts are excluded by design. But no staff or clinician path passes `told` either (verified by grep), so R2-C2 stands.
- **Bleeding question irrelevant:** `severe_bleeding` is signed T0 policy. Downgraded to m10.
- **Melena re-ask of black stool:** this is the red-flag confirmation (P6/P9) and correct. Only the missing acknowledgement wording is an issue (R2-M7).
- **Migraine YELLOW and child/diabetes GREEN:** clinically acceptable queue triage. The defects are in handoff content and missing screens, not in triage level.
- **TIA RED:** it was correct this time. The risk in R2-M6 is reproducible deterministically ("hayır, şimdi yok" → no), not speculative.
- **Unverified:** why TIA turn 2 extracted nothing (model miss vs guard drop) cannot be confirmed from the transcript. Check `extraction_dropped_total` and MEDLOG for that run before blaming the guards.

## (d) Top 5 changes to make next

1. **Close the reply-reader loopholes in `booth_service.interpret()`** [code] [eval] (R2-C1, R2-C3, R2-M6, m1, m2):
   - Keep candidates when `why_asked` comes with a clear answer.
   - Make `understand()` abstentions final (no LLM or keyword "no" fallback). Return clarify instead.
   - Run `guards` term checks on interpret-lane candidates.
   - Read "şimdi yok/geçti" on past-event and red-flag items as an abstention.
   - Add an affirmative-symptom-term yes rule and a leading "he".
   - Add pipeline-level golden tests for every r2 quote.
2. **Wire the staff handoff** [code] (R2-C2):
   - `engine.staff_summary()` with `told=told_from_pending(...)`.
   - A RED staff payload with the trigger, complaint, all pending facts (incl. medicines) and age.
   - Add an alert-said/answer-denied conflict flag to staff.
3. **Make end-check edits safe** [code] [eval] (R2-M1, R2-M2):
   - Multi-choice edits union with the previous value.
   - Unmatched words become a per-fact `needs_clarification` with a note, not silent loss.
   - Per-fact results instead of an all-or-nothing 422.
   - Free text on yes/no becomes yes + note.
   - Guard "unknown" facts like "no" (term in clause, one per span).
4. **Severity and duplicates** [code] + [needs sign-off] (R2-M3, R2-M7):
   - Bind numbers to "now" vs "peak" clauses; store the peak separately.
   - Dedupe `pain_score` against `severity`.
   - Add the implication map `heart_history`/`chronic_conditions` → HT/DM items, and oğlum/kızım → sex.
   - Sign-off: a `severity_peak` item and a scale subject.
5. **Clinical sign-off batch for packs, with matching decision-table drafts** [needs sign-off] [decision-table draft] (R2-M5, R2-M4, R2-C1):
   - Episodic wording for `chest_pain_present` plus `cp_crescendo`.
   - Back-pain red flags (fever, weight loss, cancer, saddle, progression).
   - Migraine `hormonal_contraception` and `analgesic_days_month`.
   - Hyperglycaemia/DKA and `family_history`.
   - Otitis set.
   - `onset_amount` in `common_cocuk`.
   - `why_tr` per red flag.
   - Option synonyms ("bağrım", "zonkl", "ışığa bakamıyorum", feet).
   - Code side: a deterministic `cue_fill` in `narrative_fill.py` for gating non-red-flag items (chest pain, smoking, urination change, leg numbness).

**Key files:**
- `/home/user/sim/services/api/src/onvizit_api/booth_service.py`: `interpret()` (~L1601-1690, intent drop and fallback chain), `read_text_value()` and `fact_edit()` (~L1350-1400), `_extract_turn()` (~L1020-1048), `_onset_fill()`, `_complaint_fill()`, `render_red()` (~L657)
- `/home/user/sim/packages/protocols/src/onvizit_protocols/understand.py`: `_yes_no` (L830-907), `understand` (L1138)
- `/home/user/sim/packages/protocols/src/onvizit_protocols/summary.py` (L126, L158-200), `engine.py::patient_summary` (L964)
- `/home/user/sim/services/inference/src/onvizit_inference/lanes/guards.py`, `interpret.py::validate_candidates`, `extract.py`
- `/home/user/sim/packages/protocols/src/onvizit_protocols/normalise_tr.py` and `normalise_tr_lexicon.txt`
- `/home/user/sim/content/packs/{kardiyoloji,common,common_cocuk,noroloji,ortopedi,dahiliye}.yaml` (needs sign-off)
- `/home/user/sim/content/decision/{kardiyoloji,dahiliye,noroloji}.yaml` (drafts)