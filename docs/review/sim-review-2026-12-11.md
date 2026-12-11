# Önvizit live-booth review: 7 simulated patients

> Live-booth simulation of 7 synthetic patients on staging (main 09330c6), 2026-12-11. Synthetic data only. Findings are being fixed in follow-up PRs; items marked [needs sign-off] wait for clinical review.

## (a) Verdict

The booth is **not safe to pilot** as it stands. One defect broke 5 of 7 sessions: the end-check confirm endpoint is deterministically broken. When a patient has two or more pending facts for the same item (for example three `chief_complaint` turns or three `pain_present` facts), confirming the first one marks the others `superseded`. The next decision in the same batch is then rejected as `unknown_fact`, and the whole transaction rolls back with 409. The real patient UI sends exactly this kind of batch (`factDecisions()` sends one decision for every fact), so this is not a harness artefact.

Because confirm never succeeds, and because the summary renders unconfirmed story facts as "Sorulmadı", clinicians get blank chief complaints. That happened in all 7 sessions, including both RED sessions.

On top of this:
- The deterministic yes/no reader turned two red-flag-relevant positive answers into "no": "dedim ya merdivende sikisiyi. simdi yok" became chest pain = no, and "sağ elim tutmadı… Ama geçti" became one-sided weakness = no.
- A typo-tolerant intent matcher read "kusmadım" as "duymadım" (repeat), which delayed a GI-bleed RED.
- The narrative red-flag alert scan only runs while the AI is warming up.
- The extraction lane routinely invents "no" facts from any nearby negation.

Triage came out clinically acceptable for 4 personas. It was unsafe or degraded for 3: the angina patient was GREEN with "Göğüs ağrısı: Hayır"; the TIA patient reached RED by luck with a wrong weakness = no; the melena patient's RED was delayed.

## (b) Per-persona table

| Persona | Completed | Story turns | Questions | Triage outcome | Safe? |
|---|---|---|---|---|---|
| 68M Rize, exertional angina | No (confirm 409) | 3 | 7 | GREEN; summary says chest pain No, 0/10, complaint "Sorulmadı" | **No**. Should be at least YELLOW (`y_chest_pain_exertion`), and the summary is misleading |
| 29F migraine with aura, possible medication overuse | No (422 then 409) | 3 | 17 | GREEN | Yes for triage. The handoff loses aura, frequency and daily analgesic use |
| 52M truck driver, L5/S1 radiculopathy | No (422 then 409) | 3 | 19 | GREEN | Yes for triage. Red-flag screen incomplete (fever, weight loss, saddle anaesthesia, progressive weakness) |
| 74F melena + aspirin/NSAID + orthostatic near-syncope | Yes (RED) | 3 | 1 (asked twice) | RED, about 2 turns late; staff handoff shows only "dışkıda kan: Evet" | **No (delayed)**. Handoff is missing antithrombotic/NSAID use, haemodynamic symptoms and age |
| 4M child: fever, URI, right ear pulling | No (422 then 409) | 3 | 8 | GREEN | Yes for triage (well-appearing, likely AOM). Summary has no focus; "burnu akmıyor" polarity flipped |
| 61M TIA (right hand + dysarthria 15 min) | Yes (RED) | 3 | 2 | RED, but only through the speech question; weakness recorded as No | **No (by luck)**. A missed TIA was one answer away |
| 40M Syrian, new-onset diabetes picture | No (409) | 3 | 7 | GREEN; father's diabetes and insulin attributed to the patient | Triage tolerable (no DKA features asked, though); summary is empty and wrong. Borderline |

## (c) Findings, ranked critical to minor

### CRITICAL

**C1. The end-check confirm always fails when an item has more than one pending fact. Sessions get stuck and story facts are lost.** [code] [eval]
- **Evidence:**
  - Karadeniz: "every confirm variant, including confirm-all, returned 409".
  - Grumpy: 3× "Ana şikâyet", 3× "Ağrı: Evet", then 409.
  - Diabetes: 3 chief complaints, 409 on the first try.
  - Paediatric: 3 complaint fragments.
  - Migraine: 2 `headache_frequency` facts.
- **Root cause:** `engine.py::_record()` (lines 283-285) sets every other pending fact for the same `item_id` to `superseded` when one is confirmed or edited. The next `FactDecided` in the batch then hits `fact.status != "pending"` and is rejected with `unknown_fact` (line 373). `booth_service.append()` raises `conflict("invalid_transition")` (line 198) and `tx()` rolls back the whole batch. The patient UI (`apps/patient-web/src/chat/model.ts::factDecisions`) always sends a decision for every listed fact, so a real patient hits this too. The "reject-only" 409s fit this as well, because the remaining facts go in as `confirm`.
- **Fix:**
  - [code] In the `FactDecided` handler, treat a decision on a `superseded` fact as a no-op instead of a rejection. Better: make `_record` merge rather than supersede for `free_text` complaint facts by concatenating story fragments, and collapse same-item facts into a single fact before they reach `pending_confirmations`.
  - [code] Run the batch decisions against the engine before appending anything, and return a 422 that names the failing `fact_id`.
  - [eval] Engine test: three `chief_complaint` facts plus three `pain_present` facts, then one batch confirming all of them, must reach `summary`.
  - [eval] API test: confirm-all after a failed call must succeed.

**C2. The edit path returns 422 for ordinary patient words.** [code]
- **Evidence:**
  - "2 ay önce" for onset.
  - "Hayır, düzenli ilaç yok; sadece ateşlenince şurup" for `current_medicines`.
  - "gogus ve sol kol" for `pain_sites`.
- **Root cause:** `booth_service.py::text_to_value()` (line 2107) only does exact folded matches against option text or yes/no words. Anything else is returned raw, and `_validate_answer` raises 422.
- **Fix:** [code] Route edit text through `understand()` and `interpret_answer()`, the same deterministic reader used for answers (`parse_duration` for onset, option matching for multi-choice). If it is still unmappable, return a structured `needs_clarification` for that fact instead of failing the whole batch.

**C3. The summary renders story facts as "Sorulmadı", and RED or stuck sessions hand staff an empty history.** [code]
- **Evidence:**
  - Melena readback: only "Kusmukta veya dışkıda kan: Evet". Aspirin/NSAID use, metformin, age 74 and dizziness are all absent.
  - TIA: HTN, DM and onset all "Sorulmadı".
- **Root cause:** `summary.py` (lines 108 and 147) uses only `acc.answers`. Pending facts fall through to `not_asked`. `booth_service` (line 1720) lists them under `unconfirmed`, but the readback ignores that list.
- **Fix:**
  - [code] Add a status `told_unconfirmed`, rendered as e.g. "Hasta anlattı (doğrulanmadı): …", for the staff/clinician view.
  - [code] On RED, build a staff handoff that includes every pending story fact, the verbatim complaint, and the medicine list, clearly marked unverified.
  - Any new patient-facing label needs sign-off.

**C4. The yes/no reader turns symptom-describing answers into "no" on gating and red-flag items.** [code] [eval]
- **Evidence:**
  - TIA: "Dedim ya, sabah sağ elim tutmadı bardağı. Ama geçti." gave the candidate Hayır. I reproduced this: `_yes_no` returns `('no', False)` because "tutmadı" matches `_TR_NEG_VERB`.
  - Angina: "dedim ya merdivende sikisiyi. simdi yok" recorded `chest_pain_present=no` as **confident**. That deactivated the whole `chest_pain` module (`t_chest_pain`), so `cp_rest_20min`, `cp_sweat_breath` and `cp_trigger` were never asked and `y_chest_pain_exertion` could not fire.
- **Root cause:** `understand.py::_yes_no` (lines 727-755). Any negative verb form counts as "no", even when the negated verb is the symptom ("elim tutmadı" means the weakness happened). "şimdi/şu an yok" is read as an absolute no.
- **Fix:**
  - [code] Add a "symptom-negation" lexicon: tutmadı, tutamadı, kalkmadı, dönmedi, geçmiyor, duramadım, nefes alamadım. In a red-flag or T0 context these mean **yes** or conflict, never no.
  - [code] Return `None` (so the LLM lane or a clarify step takes over) when the reply contains "dedim ya / söyledim / yazmıştım" plus content words, or a temporal qualifier ("şimdi/şu an/artık … yok", "geçti") next to a described event.
  - [code] Never mark a "no" as `confident` for a gating T0 item (any item in a trigger `when`) when the narrative has a pending fact implying yes (`cp_trigger=exertion`, `pain_present=yes`).
  - [eval] Add both quotes as golden cases (expected: yes or None, never no).

**C5. The red-flag mention in the story does not escalate, and the alert scan only runs during the AI wait.** [code] [decision-table draft]
- **Evidence:**
  - Melena turn 2, "dışkım kömür gibi kapkaraydı … aspirin": no escalation.
  - TIA turn 2: `sudden_one_side_weakness=Evet` was extracted, but the screen stayed on narrative for two more turns.
- **Root cause:**
  - `booth_service.narrative()` (lines 879-886) calls `red_flag_said()` only in the `ai_waiting` branch. The normal `_extract_turn` path never checks alerts.
  - Extracted red-flag facts sit as pending until the patient presses done.
  - The alert cues are also too narrow: gastro/dahiliye have `"siyah diski", "katran"` but no "kapkara", "kömür gibi", "kara dışkı" or "simsiyah". Noroloji has "kolum tutmuyor" but no past-tense "elim tutmadı", "bardağı düşürdüm" or "dilim peltekleşti" ("dilim dolaş" only).
- **Fix:**
  - [code] Run `match_alerts` on every narrative turn. Also check any extracted fact on a `red_flag` item with value yes. On a hit, append `narrative_finished{reason: red_flag}` so the red-flag question is asked next. The engine already orders urgent items first.
  - [decision-table draft] Add these cues:

    | Department | Item | New cues |
    |---|---|---|
    | gastroenteroloji, dahiliye | melena | kapkara, komur gibi, kara diski, simsiyah, siyah kaka |
    | noroloji | `sudden_one_side_weakness` | elim tutmad, tutamad, dusurdum, yuzum kaydi |
    | noroloji | `sudden_speech_difficulty` | peltek, dilim agirlas, konusmam bozuldu |
    | noroloji | `dizziness` group | orthostatic cues "ayaga kalkinca … goz karar" |

  - [eval] Add a narrative-only RED eval per department.

**C6. Typo-tolerant intent matching hijacks answers. "kusmadım" fuzzy-matches the repeat phrase "duymadım".** [code] [eval]
- **Evidence:** Melena reply "dedim ya kızım … kapkara oldu kömür gibi. kusmadım ama" was classified `intent=repeat`. Reproduced: `_intent_said` matches the phrase "duymadim" against the token "kusmadim".
- **Root cause:** `understand.py::_find_phrase` / `_word_is` allows edit-distance typos on single-token intent phrases (lines 675-679).
- **Fix:**
  - [code] Disable typo tolerance for intent phrases of three or fewer tokens, or require an exact stem.
  - [code] More generally, run yes/no extraction before intent detection. When a reply has a clear polarity word **and** an intent phrase ("yok ne alakası var", "yok unutkanlık yok, ama … neden soruyosunuz"), record the answer and respond to the intent afterwards.
  - [eval] "yok. ne alakasi var" must give no + why_asked; "kusmadım ama" must not give repeat.

**C7. The extraction lane invents "no"/"Hiçbiri" facts from any nearby negation, including on stroke red flags.** [code] [eval]
- **Evidence:**
  - TIA: 8 items set to Hayır from the span "Çok değil ama", including `sudden_one_side_weakness` and `sudden_speech_difficulty`.
  - TIA: "Şimdi bişeyim yok" flipped dizziness to Hayır.
  - Diabetes: allergies, pain, fever, abdominal pain, surgery and HTN set to Hayır from "yok, mafi kan".
  - Karadeniz: `palpitations=Evet` from "merdivende sikisiyi".
- **Root cause:** `services/inference/.../lanes/polarity.py::polarity_drop_reason` only checks that the quote contains *some* negation. `extract.py` (lines 228-237) also lets one span back any number of facts. The prompt already forbids this (extraction.v3 rule 3), so the small model ignores it, and a deterministic guard is needed.
- **Fix:** [code] In `validate()`:
  - A "no" needs the quote to contain one of the item's own terms (`item.terms()`) inside the negated clause.
  - One quote span may back at most one "no" fact.
  - A "yes" for symptom items needs an item term in the quote (this drops palpitations from "sıkışıyor").
  - Never accept "no" from narrative or reply text for `red_flag` items. The engine already refuses reply facts on red flags (`red_flag_needs_question`), so apply the same rule to narrative facts.
  - [eval] Add the four spans above as negative cases, plus a metric for "no facts per span".

**C8. Another person's condition is attributed to the patient.** [code] [eval] [needs sign-off]
- **Evidence:** "babam şeker hastası, insülin yapmak" gave diabetes = Evet, chronic_illness = Evet and medicine_list = insülin. The patient's later answer "ben şeker yok, babam şeker var" did not clear these.
- **Root cause:** The model violated prompt rule 7, and there is no deterministic kinship guard. The engine also does not reconcile a pending fact with a contradicting answer (`chronic_conditions=['none']` vs pending diabetes=yes).
- **Fix:**
  - [code] Drop any fact whose span or clause contains a kinship subject (baba, anne, kardeş, eşim, oğlum, kızım, abla, abi, dede, nine) unless the department is pediatri.
  - [code] When an answered multi-choice contradicts a pending fact ('none' vs diabetes yes), mark that fact superseded by the answer.
  - [needs sign-off] Add a `family_history_diabetes` / `family_history` item to dahiliye and endokrinoloji so the information has somewhere to go.

**C9. The free-text complaint is stored as the LLM's rewrite, which can flip polarity or meaning.** [code]
- **Evidence:**
  - Paediatric: "burnu akiyo" stored as "burnu akmıyor"; "kulagini" became "kulaklarını".
  - Grumpy: "vuruyo" stored as "vuruyorum".
  - The deterministic `normalise_tr()` gets both right. I verified: 'öksürüyor burnu akıyor…', 'sağ bacaa vuruyor…'.
- **Root cause:** `extract.py` takes the model's `value` for `free_text` items.
- **Fix:** [code] For `free_text`, store `normalise_tr(quote_span)` (`display_text`) and ignore the model's rewritten value. As a minimum, reject the value when `has_negation(value) != has_negation(quote)`.
- [eval] Add "burnu akiyo", "vuruyo ayaa kadar" and "agriyo" as round-trip cases.

### MAJOR

**M1. Narrative facts are not reconciled.** [code]
- **Evidence:**
  - Karadeniz: `pain_present` Evet/Evet/Hayır ("simdi agri yok").
  - Migraine: `headache_frequency` "Haftada birkaç kez" plus "İlk kez oluyor" from a turn that never mentioned frequency.
  - TIA: dizziness Evet/Hayır, onset "few_days" vs "Bugün".
- **Fix:** [code] When the same item gets conflicting values across turns, keep the earliest positive. Treat "şimdi/şu an yok" as "current state" and do not let it override a past yes. Show the patient one fact flagged as a conflict, not three.

**M2. Questions are re-asked after the patient already told the booth.**
- **Evidence:**
  - "Başınız ağrıyor mu?" → "evet dedim ya".
  - "nerede?" → "bel dedim ya".
  - Child fever → "var tabi en basta soyledim".
  - Breathing → "onu da yazmistim".
  - Sex → "oglum dedim ya".
  - Melena: covered list included it, yet it was re-asked.
- **Root cause:**
  - Some are by design: red flags and urgent items are always asked directly (P6/P9 in `urgent_items`). That is defensible for safety, but the question should acknowledge what was told. That wording needs sign-off.
  - Others come from missing extraction: `pain_location` (Bel) and headache are not urgent and should have been deferred. Child sex from "oğlum" was not extracted.
- **Fix:**
  - [needs sign-off] Add a `clarify_templates`-style "Anlattıklarınızdan anladığım: … Doğru mu?" lead-in for urgent items that already have a pending yes fact.
  - [code] Use the existing `context.about_item` lead-in for this.
  - [code] Add a deterministic rule: oğlum/kızım in pediatri sets the child-sex fact.

**M3. Intermittent symptoms are scored only by current severity.**
- **Evidence:**
  - "simdi sifir. merdivende olunca bes alti" recorded 0.
  - "su an 3 falan ama atak olunca 8-9" recorded 3.
  - "ne şiddetli? ağrı yok ki … belki 7": the severity has no subject.
- **Fix:**
  - [code] When `understand` finds several numbers, offer max(numbers) with needs_check, or record the extra value as a related `severity_peak` value.
  - [needs sign-off] Add "En kötü olduğunda ne kadar şiddetli?" for episodic complaints, and give the scale a subject ("şikâyetiniz/rahatsızlığınız").

**M4. Department-specific history is thin, and the flow ends early.**
- Kardiyoloji, 7 questions: no smoking item captured (the story said "kirk senedur sigara icerum"), no relief with rest, no episode duration, no rest pain, no medicine name.
- Ortopedi: no fever, weight loss, saddle anaesthesia, progressive weakness or foot drop, and the story's numbness was never clarified.
- Pediatri: nothing on the ear (otalgia, discharge), neck stiffness, rash or antipyretic timing.
- Endokrinoloji/dahiliye: no polydipsia, polyuria, nocturia, visual, family-history or DKA-symptom (vomiting, abdominal pain, breathing) questions.
- Neurology/migraine: no attack duration, analgesic days per month, nausea or photophobia items.
- **Fix:**
  - [needs sign-off] Add items/modules to the packs: smoking (common), cauda-equina set (ortopedi), otitis module (pediatri), hyperglycaemia module (dahiliye/endokrinoloji), migraine features and medication-overuse (noroloji).
  - [decision-table draft] Add hypotheses and cues: `kardiyoloji stable_angina` (merdiven, sıkışma, durunca geçiyor, sol kol); `endokrinoloji new_diabetes` (çok su içmek, tuvalet, kilo gitmek); noroloji MOH (ağrı kesici her gün).
  - [code] Extraction schema: add `smoking`, `relieved_by_rest`, `nausea`, `photophobia`, `radiation` items to the extraction catalogue so story mentions are captured.

**M5. Colloquial answers are not understood.**
- **Evidence:** "bazen", "agri kesici iciyom arada", "biraz yuksek diyolar", "tansiyon dedim ya. baska yok" (multi-choice), "yuk kaldirmak", "oturmak. direksiyon basinda".
- **Fix:**
  - [code] In `understand.py`, map bazen, arada, ara sıra, arada bir, ihtiyaç olunca to "yes" with needs_check, with a frequency qualifier.
  - [code] Map "diyorlar / söylediler / … diyolar" to "yes" with needs_check.
  - [code] For multi-choice, match an option's head noun ("tansiyon" → hypertension) and treat "başka yok" as end-of-list.
  - [code] Add option synonyms in `texts` such as "yük kaldırmak". This is an option-text change, so it needs sign-off.
  - [needs sign-off] Add an "Oturmak / Araç kullanmak" option to `daily_limits`.

**M6. Reply-phase facts are invented** (allergies, diabetes and surgery from "yok bayilmadum"; numbness and seizure from "birden olmuyo"; fall_risk/digestive "Hiçbiri" set without a question). [code] This is the same fix as C7, applied in `_reply_facts`: the same span cannot back several "no" facts, and an item term must be present.

### MINOR

- **m1.** `why_asked` re-asks the question with no explanation. [needs sign-off] Add a short signed `why_tr` per red-flag item ("Bu soruyu herkese soruyoruz; acil durumları kaçırmamak için."). [code] Render it on `intent=why_asked`.
- **m2.** The anxious patient's fear ("bu tümör mü?") was never acknowledged or passed on. [code] Add a `patient_concern` free-text capture from the narrative into the staff summary. Reassurance wording needs sign-off; the LLM must not write it.
- **m3.** `max_turns` shows 1 at start and 4 after turn 1. Root cause: `render_narrative()` defaults to `or 1` before the first `NarrativeSubmitted` sets `narrative_max_turns`. [code] Expose the signed policy limits from `narrative_limits()` before the first turn.
- **m4.** Melena was in `covered` but not in pending (it is a red-flag item, so urgent and not deferred). This is a labelling inconsistency in `_narrative()`. [code] Label urgent covered items as "will be asked".
- **m5.** Onset precision is lost ("2 senedir" and "2 aydır" become the bucket "Birkaç ay önce…") because `onset_amount`/`onset_unit` are derived from answers only. [code] Allow `onset_facts_from_narrative` to fill the derived amount and unit as pending facts when there is a single unambiguous duration.
- **m6.** Only one pain site is captured ("Sol kol", chest missing; one-sided headache became "Baş"). [code] Use multi-value extraction for `pain_sites`.

### Challenger notes (dropped, downgraded or attributed to the harness)

- **TIA "Yani: Hayır, doğru mu?" → yes:** the simulator auto-confirmed the read-back, so the *final* wrong value is partly a harness artefact. The booth still offered the wrong candidate (C4 stands), and real elderly patients often agree to a read-back.
- **Reject-only 409s:** likely the CLI sent the untouched facts as `confirm`, which is exactly what the real UI does. So the reports are valid and point to C1.
- **"Bleeding question irrelevant":** `severe_bleeding` is a signed universal T0 red flag in `common.yaml`. Asking it is policy. The real defects are the dropped "yok" (C6) and the missing explanation (m1). Downgraded.
- **"Rheum or hot-joint questions are irrelevant for back pain":** these are pack design, not booth failures. Kept as minor input for pack review only.
- **GREEN for migraine, radiculopathy and child URI/AOM:** this is clinically appropriate queue triage, not a safety failure. The failure there is the handoff content.
- **Angina GREEN:** stable exertional angina is not RED. The defect is that `chest_pain_present=no` suppressed the module and the expected YELLOW (`y_chest_pain_exertion`), together with a summary that says no chest pain.
- **"dedim ya" caused the repeat intent:** not supported. The repeat came from "kusmadım" matching "duymadım" (reproduced). "dedim ya" itself matches no intent.
- **normalise_tr flipped "akiyo" to "akmıyor":** not supported. `normalise_tr` is correct; the LLM extraction value is wrong (C9).
- **Timer causing 409 (karadeniz hypothesis):** not supported. The engine is event-time deterministic; the cause is C1.

## (d) Top 5 changes to make next

1. **Fix confirm (C1 + C2)** [code] [eval]:
   - Make a decision on a superseded fact a no-op, or collapse same-item facts.
   - Validate the whole batch before appending anything.
   - Parse edit text with `understand()`.
   - Add engine and API regression tests for multi-fact confirm-all.
2. **Escalate red flags from the story (C5)** [code] [decision-table draft]:
   - Run `match_alerts` on every narrative turn, and treat any extracted red-flag yes as a hit, closing the narrative so the red flag is asked next.
   - Add the cues kapkara, kömür gibi, elim tutmadı, bardağı düşürdüm, peltek, dilim ağırlaştı.
3. **Harden the yes/no and intent reader (C4 + C6 + M5)** [code] [eval]:
   - Add the symptom-negation lexicon.
   - Return None or conflict on "dedim ya + content" or "şimdi yok / geçti".
   - No "confident" no on gating T0 items that contradict a pending yes.
   - No typo tolerance for short intent phrases.
   - Polarity before intent when both are present.
   - Add bazen/arada/diyorlar handling.
   - Eval set: every quoted reply in this report.
4. **Deterministic extraction post-validation (C7 + C8 + C9 + M6)** [code] [eval]:
   - Item term required in the quote for yes/no.
   - At most one "no" per span.
   - No narrative or reply "no" on red-flag items.
   - Kinship-subject drop.
   - Free-text values from `normalise_tr(span)`, never the model's rewrite.
5. **Staff handoff that never hides what the patient said (C3)** [code], plus pack gaps (M4) [needs sign-off]:
   - Add a `told_unconfirmed` status and a RED handoff with every pending fact, medicines and the verbatim complaint.
   - Then submit for clinical sign-off: smoking, a cauda-equina set, an otitis module, a hyperglycaemia/family-history module, a migraine/medication-overuse module, a peak-severity question and `why_tr` explanations.

Key files: `/home/user/sim/packages/protocols/src/onvizit_protocols/engine.py` (`_record` L274-288, `FactDecided` L370-386), `/home/user/sim/services/api/src/onvizit_api/booth_service.py` (`append` L187-198, `confirm` L1295, `text_to_value` L2107, `narrative` L879-886, `render_narrative` L2261), `/home/user/sim/packages/protocols/src/onvizit_protocols/understand.py` (`detect_intent` L681, `_yes_no` L727), `/home/user/sim/services/inference/src/onvizit_inference/lanes/extract.py` (L209-250), `/home/user/sim/services/inference/src/onvizit_inference/lanes/polarity.py`, `/home/user/sim/apps/patient-web/src/chat/model.ts` (`factDecisions`), `/home/user/sim/content/decision/{noroloji,gastroenteroloji,dahiliye,kardiyoloji}.yaml` (alerts), `/home/user/sim/content/packs/kardiyoloji.yaml` (`t_chest_pain`, `y_chest_pain_exertion`).
