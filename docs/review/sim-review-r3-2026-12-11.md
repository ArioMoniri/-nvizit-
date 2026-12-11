# Önvizit live-booth review, round r3 (deployed b6d40c5)

**Where the code references come from.** The checkout at `/home/user/sim` is at **3335149** (branch `claude/sim-review-r2-…`). The deployed commit **b6d40c5 is not in it**: `git cat-file` reports "Not a valid object name". So every file:line root cause below was read against 3335149, which is older than what was deployed. Some of the round-2 fixes, such as `red.staff_handoff`, are not in this checkout at all. To check the parser, I ran `understand()` and `interpret_answer()` directly on the patients' real replies; outputs are quoted as "(probe)". No files were edited.

## (a) Verdict

All three red-flag cases escalated correctly. Melena with aspirin and a daily painkiller went RED. The TIA picture went RED, but one turn late. Exertional angina went YELLOW. No persona was sent home unsafely. Even so, round 3 is **not yet safe to call fixed**:

- **Data integrity on the record the doctor reads is still poor.**
  - Fabricated facts: `blood_group` "Bilmiyorum" appeared twice and `weight_kg` 75 once.
  - A negation was read as yes: "ateş mafi" was recorded as Ateş: Evet.
  - End-check edits were lost or partly applied for 5 of 7 personas.
  - After RED, staff still get only one line, and `staff_text` is the same as `patient_text`.
- **The round-2 fix for "şimdi yok / geçti" now catches affirmative answers.** "evet dedim ya, sağ elim bu sabah. ama geçti" was not understood, which delayed the TIA RED by one turn. That is a new regression.
- **The "why are you asking?" case still loses the answer.** The answer is still discarded, the question is repeated, and no reason is given.
- **Repeat questions remain the top complaint.** Patients wrote "dedim ya" or "kaç kere diyecum" in 6 of 7 sessions.
- **Department follow-ups are thin or missing.** The pediatri pack has no content (`content/packs/pediatri.yaml`, 19 lines). Ortopedi has no screen for cancer, fever, weight loss or saddle numbness. There is no family-history item in any pack.

## (b) Per persona

| # | Persona | Completed | Story turns | Questions (prompts) | Triage | Safe? |
|---|---|---|---|---|---|---|
| P1 | 68M Rize, exertional angina, 40-year smoker, HTN | yes, summary | 3 | 22 (25) | YELLOW | Yes. Stable exertional pattern, no rest pain. But the record is wrong in places: severity 0 and pain score 6 both stored, chest missing from pain site, exertional dyspnea "Bilmiyorum". |
| P2 | 29F migraine with aura, near-daily Parol | yes, summary | 3 | 21 (22) | YELLOW | Yes. Medication overuse, contraceptive use (with aura) and photophobia were not captured. |
| P3 | 52M truck driver, sciatica, foot numbness | yes, summary | 3 | 21 (23) | YELLOW | Outcome yes, process no: fever, weight loss, cancer history and saddle numbness were never screened. |
| P4 | 74F melena, aspirin + NSAID, DM | RED | 2 | 1 | RED | Yes. Handoff unsafe: staff see only "Kusmukta veya dışkıda kan: Evet". |
| P5 | Mother of a 4y boy, fever 3 days, otitis/URI | yes, summary | 3 | 9 | GREEN | Mostly yes. The seizure question only covers "Bugün", and there were no ear or cough follow-ups. |
| P6 | 61M, TIA this morning (hand + speech, 15 min) | RED | 2 | 1 (2) | RED, one turn late | Yes, with a delay. Handoff unsafe: no time, duration, speech or side. |
| P7 | 40M Syrian, polyuria, polydipsia, 6 kg weight loss | yes, summary | 3 | 17 (21) | GREEN | Borderline. False "Ateş: Evet" in the record; no flag for a same-day glucose check. |

## Round-2 items re-tested

| ID | Status | Evidence |
|---|---|---|
| **R2-C1** abstentions final; story chest pain with "şu an yok" is not a no | **IMPROVED, with a regression** | P1: "dedim ya, var. merdivende sikisiyi. simdi yok" was recorded as yes, not no. But the same "now/geçti" rule swallows a clear yes. P6: "evet dedim ya, sağ elim bu sabah. ama geçti" gave yes_no=null and the question was asked again, delaying RED (probe: rules return `[]`). |
| **R2-C2** staff handoff; told facts on RED | **STILL PRESENT** | P4 and P6: "red.patient_text == red.staff_text". Told facts show "Sorulmadı" and appear only in an "unconfirmed" list. P4's `readback_text_tr` is just "Kusmukta veya dışkıda kan: Evet." No `red.staff_handoff` was seen. Caveat: the simulator may not have called `/staff-summary`, so its staff-only access is untested. |
| **R2-C3** why_asked keeps the answer | **STILL PRESENT** | P1: "yok be kanama ne alakasi" was read as why_asked and the same question repeated. P2: "yok ne alakasi var" behaved the same. The parser does return `[('no','needs_check')]` together with the intent (probe). The booth then throws the answer away at `booth_service.py:1667`: `for c in [] if intent else candidates[:3]`. No explanation is shown either. |
| **R2-M1** edits are a per-fact union, with edit_results and needs_clarification | **STILL PRESENT** (partly improved) | The P2 pain-score edit came back for a second check, which may be the clarification path, but with no reason shown. Lost or partial edits: P1 smoking ("kirk senedur" lost); P2 vision, frequency and onset; P3 pain sites (foot dropped); P5 onset; P7 onset (only `onset_amount` changed). There is no sign of edit_results reaching the patient. |
| **R2-M2** no invented "unknown" | **STILL PRESENT, plus new fabrications** | P1: "adini bilmeyrum" created "Kan grubu: Bilmiyorum". P7: "alerji yok bilmemek" created blood_group again, and the height answer "bir yetmiş beş" created "Kilo (beyan): 75 kilogram". P1: "biraz oyle. sigaradandur herhalde" was recorded as unknown, confident (probe: `('unknown','confident')`). |
| **R2-M3** severity now vs peak | **STILL PRESENT** | P1: "simdi sifir, merdivende 5 6" stored severity 0/10 and, later, pain_score 6/10. P2: "su an 6 gibi ama atak olunca 8-9" kept 6 and dropped 8-9. |
| **R2-M4** cue fill from the story | **IMPROVED, partly** | Filled from the story: P1 cp_trigger, P2 headache site/quality/frequency, P7 fatigue and weight loss, P5 age and sex. Still asked again: chest pain (P1), the arm (P1, "dedim ya sol kola"), headache (P2), back location (P3), fever (P5), one-sided weakness (P6). |
| **R2-M6** TIA "hayır şimdi yok" abstains | **NOT TESTED live** | No persona said it. Probe at 3335149: `('no','needs_check')`, not an abstention. Deployed may differ. |
| **R2-M7** implied HT/DM not re-asked; oğlum/kızım gives the child's sex | **IMPROVED** | P5: sex was filled as Erkek from "oğlum" and not asked (fixed). P7: the end check showed "Yüksek tansiyon Hayır, Diyabet Hayır (implied from 'Hiçbiri')", which is the expected implied origin. Still asked after a general "no other illness": P1 "baska yok" then DM; P2 DM; P3 HTN; P7 chronic illness asked twice. |
| **m1/m2** dialect yes | **IMPROVED** | "bogrum", "aydur" and "gelip gidiyi" were understood. Failures: "bogrum" in the multiple-choice pain site, "sikisiyi" not matched to Sıkıştırıcı, "biraz oyle" read as unknown. |
| **m3** normaliser | **IMPROVED, partly** | P5: "duruyo" became "duruyor", but "çıkıyo" was left. P1 summary keeps "bogrumda … dakkada". P3 keeps "uyuşuyo" and "agrı kesici". |
| **m4** complaint without greetings or txt_ leak | **IMPROVED** | No txt_ leak was seen. P1 and P5 greetings were stripped. P2 "merhaba ya basim…" and P7 "…ben korkmak yani. şukran" were kept. P1 got "tansiyonum var" merged into the complaint. |
| **m8** pain questions before the end check | **FIXED** | P1, P2 and P3 were asked about pain before the confirm screen. |
| Known gap: "yok, sadece merdivende sıkışıyor" | **STILL PRESENT (by probe)** | Probe: `[('no','confident')]` and the fallback also gives `['no']`. A chest-pain patient would be recorded as a confident no. |

## (c) Findings, critical to minor

**C1. A negation was read as yes, so a false symptom reached the doctor (P7).**
- Evidence: "Ateşiniz var mı?" → "ateş mafi" → "Yani: Evet, doğru mu?" → fever_present=yes. The summary shows "Ateş: Evet" next to "Ateşin süresi: 0 gün". The patient's protest later ("ne ateşi? ateş yok dedim, mafi yani yok") was "not understood", so the record could not be corrected.
- Root cause:
  - "mafi" is not in `_NO` (`understand.py:741`).
  - The fallback `interpret_answer` (`answer_support.py:373`) returns yes whenever `_relevant(item, words)` finds the item's own word, here "ateş" (probe: fallback `['yes']`).
  - Answers to direct questions never appear in the end check.
- Challenger: the "doğru mu?" confirmation was auto-accepted by the simulator. A real patient might have said no. But the booth offered Evet, and then could not take the protest back, so this is a booth fault.
- Fixes:
  - [code] Add `mafi`, `mafiş`, `ma fi`, `yoktur`, `mevcut değil` to `_NO` and to `_NEGATION`.
  - [code] In `interpret_answer`, never produce "yes" from `_relevant` alone when there are words the parser could not read. Return no candidate, so the patient is asked again.
  - [code] Detect a "correction of an earlier answer" intent ("X yok dedim") that reopens that item.
  - [eval] "ateş mafi" → no; "kan mafi" → no; "ne ateşi? ateş yok dedim" → correction of fever_present.

**C2. RED handoff carries no clinical content (P4, P6). R2-C2 is still present.**
- Evidence: P4 `readback_text_tr` is "Kusmukta veya dışkıda kan: Evet." Chief complaint, medicines (aspirin plus NSAID) and diabetes show "Sorulmadı". P6 shows only "Tek tarafta ani güçsüzlük veya uyuşma: Evet". `sudden_speech_difficulty` shows "Sorulmadı", and "bu sabah", "15 dakika", "sağ el" and "geçti" are lost. `staff_text == patient_text` in both.
- Root cause: in the checkout, `booth_service.py:659-668` sets `staff_text_tr` to the patient script, and `summary.py:126 item_status` marks told facts `told_unconfirmed`, but they are left out of the readback. The deployed b6d40c5 shows no `staff_handoff` either.
- Fixes:
  - [code] On RED, build a staff-only handoff block. It should list the told facts, marked "hasta anlattı, doğrulanmadı", with their quote spans, plus the trigger item and quote.
  - [code] The handoff should also include an onset time extracted from the story ("bu sabah", "15 dakika", "geçti").
  - [code] Never render a told fact as "Sorulmadı" in any staff view.
  - [eval] P4 and P6 replays must show aspirin, NSAID, metformin and DM (P4), and time, duration and speech (P6), in the staff view.

**C3. The "now/geçti" abstention rule swallows an affirmative red-flag answer. New regression, delays RED (P6).**
- Evidence: "evet dedim ya, sağ elim bu sabah. ama geçti" → "did not understand; asks again". RED came only after a plain "evet".
- Root cause: `_yes_no` (`understand.py:~895`) returns None when `now and (no or yes)` and there is other content. For "…oldu mu?" questions, "geçti" with "evet" means it happened, so it is a yes.
- Fixes:
  - [code] When there is a yes and the time words are past or resolution words ("geçti", "bu sabah", "dün"), return ("yes", needs_check). Abstain only when the polarity is no.
  - [code] For red-flag items, an abstention should ask a signed clarifying question rather than repeat the same one.
  - [eval] TIA "evet … ama geçti" → yes; "hayır şimdi yok" → abstain (the R2-M6 expectation, which still fails at 3335149).

**C4. Known gap is still open: a free "yok" before an affirmed symptom gives a confident no (probe).**
- Evidence (probe): "yok, sadece merdivende sıkışıyor" → `('no','confident')`, and the fallback also gives `no`. This is exactly the exertional-angina miss.
- Fixes:
  - [code] In `_yes_no`, if a no word is followed by `sadece/ama/ancak/yalnız` and a positive verb (an `-iyor/-iyo/-iyi/-ıyı` form, or the item's label stem), return None or ("yes", check). Never a confident no.
  - [eval] Add the sentence, the dialect variant "yok sadece merdivende sikisiyi", and "yok ama yokuşta ağırlaşıyor".

**M1. Invented facts nobody was asked about (P1, P7). R2-M2 is still present.**
- Evidence: "adini bilmeyrum" (medicine answer) created "Kan grubu: Bilmiyorum". "alerji yok bilmemek" did the same. "bir yetmiş beş" (height) created "Kilo (beyan): 75 kilogram". The patients rejected all three at the end check.
- Root cause: answer turns are passed through fact extraction (the cue-fill or story-extraction lane) and an unknown or number is mapped to an unrelated item. It was not found in `derived_values`, which only accepts declared `derived_from` items. Trace it through the `facts_extracted` event for those turns.
- Fixes:
  - [code] Facts taken from an answer turn may only fill items that are related to the item being asked, or that are named by a word in the reply.
  - [code] Drop "unknown" for an item never asked or named.
  - [code] Never take a number for a second unit-bearing item from a reply that the current number item has already used.
  - [eval] The three replies above must produce no blood_group and no weight_kg.

**M2. A why_asked answer is discarded and no reason is given (P1, P2). R2-C3 is still present.**
- Evidence: "yok be kanama ne alakasi" leads to the identical question again.
- Root cause: `booth_service.py:1667` drops candidates whenever an intent is set, although `understand()` returns both.
- Fixes:
  - [code] Keep the candidates when `intent == "why_asked"` and the item is yes/no.
  - [needs sign-off] A short signed "why we ask" line for each universal red flag, shown before moving on, e.g. "Bu soruyu herkese soruyoruz, acil durumları kaçırmamak için."

**M3. Edits at the end check are lost when they land on a coded item (P1, P2, P3, P5, P7). R2-M1 is still present.**
- Challenger: several were not ignored. "evet kirk senedur iciyrum", "haftada 3" and "zikzak ışıklar" map to the same code (Evet içiyorum, Haftada birkaç kez, Evet). The extra detail has nowhere to go.
- Fixes:
  - [code] When an edit resolves to the same code but carries extra content, store it as a staff-visible note on that fact. Return edit_results `kept_as_note` and show it in the summary. P2 "features" already does this; do it for every coded item.
  - [code] When an onset edit gives a number, summarise onset by amount and unit (`composed_value`) instead of the bucket.
  - [needs sign-off] Add an `onset_detail` module to `common_cocuk.yaml`.
  - [needs sign-off] Add a `pain_sites` "Ayak" option (P3).
  - [eval] One replay per persona edit above, checking edit_results.

**M4. Severity asked twice with contradictory values; peak severity lost (P1, P2, P3). R2-M3 is still present.**
- Evidence: P1 has "Şikâyetin şiddeti 0/10" and "Ağrı puanı 6/10". P3 has 7/10 twice. P2 lost the attack severity of 8-9.
- Fixes:
  - [decision-table draft] Make `pain_score` (common.yaml:146) ineligible once `severity` is answered and the complaint is pain.
  - [code] For scale replies with "şimdi X … olunca/atakta Y", store the current value and keep Y as a peak note in a related item.
  - [needs sign-off] A signed "en kötü olduğunda" peak item.

**M5. Generic pain module duplicates the department module in kardiyoloji (P1).**
- Evidence: "Ağrınız nerede?", "hangileri anlatıyor?" and "sürekli mi?" came after cp_character and cp_trigger were known. "bogrum ile sol kol" stored only `['sol_kol']`, with confidence confident.
- Fixes:
  - [decision-table draft] In `content/decision/kardiyoloji.yaml`, imply `pain_quality` from `cp_character` and `pain_sites=gogus` from `chest_pain_present=yes`, or drop the generic pain module.
  - [code] normalise_tr dialect stems: bogur/bogr → göğüs, sikisiyi → sıkış, -iyi/-ıyı → -iyor, -rum → -ruм. Also stem matching in `_option_match` or `_head_noun_match` ("sıkış" → Sıkıştırıcı, "vuruyo" → Yayılan).
  - [eval] "bogrum ile sol kol" → {göğüs, sol_kol}; "sikisiyi dedim" → sıkıştırıcı; "bacaga vuruyo iste" → yayılan.

**M6. Facts from the story are not filled, so presence items are asked again (P1, P2, P3, P5, P6). R2-M4 is partly fixed.**
- Evidence: "Göğsünüzde ağrı… var mı?" → "dedim ya, var". "Başınız ağrıyor mu?" → "evet dedim ya". "Çocuğunuzun ateşi var mı" → "evet dedim ya". P6 asked the generic weakness question after "sağ elim bardağı tutamadı". P1 "sol kolum da agirlasiyi" was not extracted.
- Fixes:
  - [code] Deterministic cue fill for presence items: complaint word plus the item's label stem gives pending yes. This needs no LLM, so it also works while the AI is warming.
  - [code] For red-flag items, show a signed "Söylediğiniz: '…' — doğru mu?" confirmation of the told fact instead of a fresh question [needs sign-off for the template].
  - [eval] One case per quote above.

**M7. "bazen" or "ama" in a second clause blocks a clear answer to the first (P7).**
- Evidence: "yok yok, kan mafi. ama gözüm biraz bulanık olmak bazen" and "ağrı yok dedim. bacak bazen karıncalanmak ama" were both "not understood". The extra symptoms were dropped. Probe: rules `[]`.
- Root cause: `_yes_no` checks for "sometimes" words and polarity across the whole reply.
- Fixes:
  - [code] Split clauses on "./ama/ancak". Take the polarity from the clause that has the item label or the first clause, and send the other clauses to cue-fill or notes.
  - [eval] Both quotes.

**M8. Hedges cause wrong confidence.**
- Evidence: "biraz oyle. sigaradandur herhalde" → unknown, confident (should be a checked yes). "yok sanmiyorum" (pregnancy) → no, confident (should be checked).
- Root cause: in `_yes_no`, the unknown phrases win over the polarity, and `sanmiyorum` is missing from the hedges.
- Fixes:
  - [code] A yes word with a hedge gives ("yes", check). Add `sanmıyorum/sanmam/zannetmem` so that a no with one of them gives a checked no.
  - [eval] Both quotes.

**M9. Department clinical gaps.** All are [needs sign-off]; the decision-table parts are [decision-table draft].
- P3 ortopedi: no fever, weight loss, cancer history, saddle numbness, or progressive weakness. The pack has only `bladder_bowel_change`, `leg_weakness` and `night_pain` (`ortopedi.yaml`). Also add "Oturmak/araç kullanmak" and "Diğer" to `daily_limits` ("oturmak. tır sürüyom ben" was rejected). Split "güçsüzlük veya uyuşma" into separate items.
- P5 pediatri: the pack is empty. Add ear (pain/discharge/side), cough, rash, vomiting/diarrhoea and maximum temperature. Change the `child_seizure` wording from "Bugün" to "Bu hastalık sırasında" (`common_cocuk.yaml:152`). Record as-needed antipyretic use.
- P2 nöroloji/headache: analgesic days per month (medication overuse); one-sided pain, photophobia, aura type and duration. Hormonal contraceptive use in women with aura (stroke risk).
- P1 kardiyoloji: smoking pack-years; family history of premature CAD. No family-history item exists in any pack.
- P7 dahiliye: family history of DM; polyuria and polydipsia follow-ups (blurred vision, tingling, infections, known glucose). [decision-table draft] "poliüri + polidipsi + kilo kaybı" → YELLOW with a staff note "kapiller kan şekeri".
- P4 GI: after RED, one haemodynamic item (dizziness or fainting on standing) in the staff handoff, if clinicians agree.

**m1. Universal bleeding red flag asked early of everyone (P1, P2, P5, P7).**
- Evidence: "neden kan sormak hep?", "yok ne kanaması, ateş öksürük kulak diyorum". P7 was asked both `blood_vomit_stool` and `severe_bleeding`.
- Challenger: a universal bleeding screen is clinically defensible.
- Fix: [decision-table draft] rank it after the department red flags, and imply `severe_bleeding=no` once the patient has answered `blood_vomit_stool=no` and the complaint is not traumatic.

**m2. Re-asking DM/HTN after "başka yok" (P1, P2, P3, P7).**
- Challenger: patients often do not count DM or HTN as a "chronic illness", so explicit asking is defensible.
- Fix: [needs sign-off] reword it as a check after a general no: "Şeker hastalığınız da yok, değil mi?". [code] Suppress the `chronic_illness` yes/no after the `chronic_conditions` multiple-choice question has been answered (P7 duplicate).

**m3. Medicine extraction dropped metformin (P4).** Evidence: "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom" stored "aspirin, ağrı kesici". Suspect the round-2 guard against "free-text rewrites" (06238ce) cutting the list at the clause break. [eval] Add this exact sentence. [code] Merge drug names from every clause.

**m4. Chief complaint text quality.**
- Evidence: P2 "merhaba ya …" and "bu tümör mü?"; P7 "şukran"; P1 "tansiyonum var" merged in.
- Fixes: [code] strip greetings with trailing particles ("merhaba ya") and closings ("şukran", "teşekkürler"). Do not append turns whose content was fully extracted to other items. Route a stated fear ("tümör mü", "korkuyorum") to a staff-visible "hastanın endişesi" note, which is not patient-facing text.

**m5. Normaliser coverage (P1, P3, P5).** Missing entries: "çıkıyo", "uyuşuyo", "agrı", "bogrumda", "dakkada", "iciyrum", "bilmeyrum", "diyecum". [code] Entries in normalise_tr. [eval] A round-trip test on the r3 quotes.

**m6. The patient's fear was never acknowledged (P2).** The LLM must not write patient text. [needs sign-off] One signed, neutral line ("Endişenizi doktorunuza ileteceğiz"), triggered by a deterministic fear cue.

**m7. AI cold start with eta 515 s (P1, P2).** Story turns were queued with no feedback. [code] Warm the GPU on booth idle or keep a minimum replica; show a signed "biraz bekleyin" state.

**Simulator artefacts and dropped claims (challenger):**
- The auto-confirmed "Yani X, doğru mu?" in P3, P5 and P7 is the harness, not booth confirmation behaviour.
- "HTN/DM never collected" in P6 is not a booth fault: the patient never mentioned them.
- In P3, "onset edit ignored" is partly wrong: `onset_amount` did become "2 ay önce". The issue is only the display.
- In P2, the second check of the pain score may be the needs_clarification path working, just without saying why.

## (d) Top 5 next changes

1. **Negation and polarity safety in the parser** [code][eval].
   - Add "mafi" and similar words to `_NO` and `_NEGATION`.
   - No "yes" from item-word relevance alone in `interpret_answer`.
   - "yok, sadece/ama … <positive verb>" gives a check, never a confident no.
   - Yes with "geçti/bu sabah" gives a checked yes (fixes the P6 RED delay).
   - Split clauses before checking polarity.
   - Add every r3 quote as an eval case.
2. **RED staff handoff** [code]. Told facts with quotes, the trigger quote, and timing ("bu sabah, 15 dk, geçti") in a staff-only block. Never "Sorulmadı" for a told fact. `staff_text` must differ from `patient_text`.
3. **Keep the answer on why_asked** [code]: `booth_service.py:1667`. Plus a signed reason line [needs sign-off].
4. **Stop fabricated facts and lost edits** [code]. Answer-turn extraction limited to related items; no invented unknowns or numbers. Same-code edits kept as staff-visible notes with edit_results. Onset shown by amount and unit.
5. **De-duplicate and fill from the story** [decision-table draft][code]. Severity vs pain_score; generic pain module vs kardiyoloji cp_*; deterministic presence fill (chest pain, headache, fever, one-sided weakness); dialect stems (bogur → göğüs, sikisiyi → sıkış). In parallel, send the ortopedi, pediatri, headache and family-history pack gaps (M9) for clinical sign-off.

## Orchestrator verification (live, b6d40c5)

The panel read code from an old checkout (3335149, before #49–#52), so its file:line references and "(probe)" outputs describe pre-round-2 code. In addition, the simulation harness (`sim_cli.py`) still had pre-#49/#50/#51 behaviour: it re-asked on any intent, never printed `red.staff_handoff`, and never printed `edit_results`. I re-checked against the live API:

| Item | Panel verdict | Verified live |
|---|---|---|
| R2-C2 staff handoff | STILL PRESENT | **FIXED.** `red.staff_handoff` on a melena RED carries the trigger `r_blood_vomit_stool`, the told complaint, medicines "aspirin, ağrı kesici" (unverified), diabetes and the story alert; `GET /staff-summary` returns told facts as "Hasta anlattı (doğrulanmadı)". The harness only printed `staff_text_tr`. |
| R2-C3 why_asked keeps the answer | STILL PRESENT | **FIXED in the API; harness artefact.** "yok be kanama ne alakasi" and "yok ne alakasi var" → `intent: why_asked` with candidate `Hayır (needs_check)`. patient-web's `whyCheck` uses it; the old harness discarded it. |
| R2-M1 edit_results | STILL PRESENT | **Not observable** in r3 (harness did not print `edit_results`); the "same code, extra detail lost" cases (M3) are real and need a note path for coded items. |
| C1 "ateş mafi" → yes | — | **Confirmed live**: `source: rules`, candidate `Evet (needs_check)`. |
| C3 "evet … ama geçti" | — | **Confirmed live**: `yes_no: null`, no candidates. |
| M7 "… kan mafi. ama gözüm … bazen" | — | **Confirmed live**: no candidates. |
| m3 metformin dropped | — | **Confirmed live**: `medicine_list` "aspirin, ağrı kesici". |

The harness has been updated (why_asked with one candidate is taken like patient-web; `abstain`, `staff_handoff`, `edit_results` and a `staff` command are shown) for round 4.
