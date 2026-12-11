# Önvizit live-booth review, round r6 (deployed f1f3b5f)

Code reference: /home/user/sim at f1f3b5f. Each claim below rests on the transcript, a probe or a file:line. I ran probes of `understand()`, `parse_medicines` and `parse_conditions` against the real packs and decision tables, the same way `packages/protocols/tests/test_understand_r5.py` does. `test_understand_r5.py` and `test_medicines.py` pass.

**Harness limits (R5-H1):**
- The harness did not print `collected` for any session. I make no claim about it and do not call the panel broken.
- The harness repeats a question word for word after an abstention. Patient-web sends `not_understood` and shows the signed clarify text, so the repeated wording is an artefact of the harness. The extra turn it costs is real.
- The harness does not show the told prefix. So re-asks of presence items the patient already told (child_fever, chest_pain_present, headache_present) cannot be judged here. Patient-web shows them as checks (signed C2 is still open).
- The harness cannot tap entry chips. List values such as 'tansiyon dedim ya. başka yok' and 'parol bir de apranax' may not be what patient-web would store.
- Every "Yani X, doğru mu?" was auto-confirmed by the harness.

## (a) Verdict

No session was unsafe.
- **Both REDs fired on the first question:** melena on aspirin plus an NSAID, and a TIA told as an aside.
- **R5-C1 is fixed live.** "kapkaraydı … Kan kusmadım ama" was read as a checked yes.
- **R5-C2, R5-M2, R5-M3, R5-M4 and R5-m12 are fixed**, by probe and in code.
- **The worst defect this round is infrastructure.** The AI warm-up took about 15 minutes and ended `unavailable`, so story turns 2-3 were never extracted for the first two sessions (cardiology and neurology). That one fault explains most of their "dedim ya" re-asks.
- **New conservative abstentions cost turns.** The no-cue red-flag abstention from #67 fired on a plain exertional-angina "yok, durunca geçiyor" and on an aura description. A related abstention (`said_before`) fired on "dedim ya tansiyon hapı içiyorum" to the regular-medicine question. Each cost a turn.
- **New data-quality defects:** a neighbour's hearsay "demir hapı" (which the patient denied) kept as her medicine; "yok bilmiyorum öyle bir şey" read as unknown; implied "Diyabet: Hayır" for a man who has never seen a doctor; an occasional painkiller lost entirely.
- **Most clinical gaps are open sign-off rows, not bugs:** back-pain red flags, ear/rash/vaccines, aura, analgesic days, peak severity, diabetes pattern, haemodynamic line after RED. `content/packs/SIGNOFF.md:128` lists A1a, A2, A3, A5b/c, A6a-d, B1a-B7, C2-C5, F1, F2 as open.

## (b) Per persona

| # | Persona | Completed | Story turns | Questions | Triage | Safe |
|---|---|---|---|---|---|---|
| P1 | 68M, Karadeniz dialect, exertional chest tightness | yes, summary | 3 (turns 2-3 queued, AI unavailable) | 27 | YELLOW | **Yes.** Stable exertional pattern, no rest pain over 20 min, no syncope. The record understates it: severity 0/10 (peak 6-7 lost), laterality lost. |
| P2 | 29F, migraine with aura, near-daily analgesics | yes, summary | 3 (turns 2-3 not extracted) | 25 | GREEN | **Yes for triage**, but the record is misleading: "Görme değişikliği: Hayır" while the aura is described; daily NSAID use is not structured. |
| P3 | 52M truck driver, radicular low back pain | yes, summary | 3 | 22 | YELLOW | **Yes, with a gap.** Night pain at 52 with no fever, weight-loss or cancer question (B1a-c, open). Numbness merged with weakness (B1f, open). |
| P4 | 74F melena, aspirin + painkiller, metformin | RED | 2 of 4 (closed on red flag) | 1 | RED `r_blood_vomit_stool` | **Yes.** R5-C1 fixed live. The handoff lacks age, sex and a haemodynamic line (B6), and carries a hearsay "demir hapı". |
| P5 | Parent of a 4-year-old, fever 3 days, URI, ear pulling | yes, summary | 3 | 9 | GREEN | **Probably yes.** No ear, rash, neck or vaccine item (B2a-h open; neck and vaccines need sign-off). |
| P6 | 61M, resolved right-hand weakness and slurred speech this morning (TIA) | RED | 2 | 1 | RED `r_sudden_weakness` | **Yes, escalated quickly.** The handoff's only onset is the dizziness onset "Birkaç hafta önce", which is misleading for a TIA. |
| P7 | 40M Syrian, limited Turkish, polyuria/polydipsia/6 kg loss | yes, summary | 3 | 14 | GREEN | **Not dangerous, under-triaged by design** (B5f, open). Misleading implied "Diyabet: Hayır". |

## Round-5 findings re-tested

| Item | Status r6 | Evidence |
|---|---|---|
| R5-C1 melena read as no | **FIXED** | P4 live: "kapkaraydı … Kan kusmadım ama" → ('yes', needs_check). Cue path at `understand.py:1829-1830`. Side effect: see R6-M2. |
| R5-C2 relative's list entry | **FIXED** | Probe: `parse_conditions("şeker babam var")` → []. "babam gibi bende de şeker var" → Diyabet, check, reason `relative` (`medicines.py:945-987`). P7's father's diabetes is now dropped, which is correct for his own record. It still has no home (B5a/B7, needs sign-off). |
| R5-M1 sweat/breath split | **Open, needs sign-off** | Better: "ter yok ama nefesim daralıyor" → yes by cue. The split item still needs owner sign-off. |
| R5-M2 latent correction | **FIXED** | P5 lethargy reply with child_fever already answered → ('no', needs_check), corrects_item None. |
| R5-M3 "bende de" over-block | **FIXED** | Probe: diabetes → ('yes', needs_check); chronic_conditions → diabetes, checked. |
| R5-M4 weight lost as body weight | **FIXED in code** (`services/inference/.../lanes/guards.py:154`), not exercised live | P7's weight was not asked. |
| R5-M5 new-diabetes GREEN | **Open, needs sign-off (B5f)** | P7 GREEN again. The misleading implied "Diyabet: Hayır" is still there (R6-M5). |
| R5-M6 chest site / pain module | **Partly fixed** | The kardiyoloji `implies` rule chest_pain_present=yes → pain_sites gogus exists. P1 was still asked "Şu anda … ağrı var mı?" after "simdi agri yok", because turn 3 was not extracted (AI down). Not verifiable live. |
| R5-M7 medicine frequency / occasional use | **Partly fixed** | "arada" → no now (fixed). "neredeyse hergun" → frequency None because "hergun" is missing from the normaliser (`normalise_tr.py:327-344`). "her gün" parses. New: the occasional painkiller is lost entirely (R6-M4). |
| R5-M8 told / volunteered facts lost | **Still open** | P3 "oturunca beter" and job; P5 cough and ear; P7 blurred vision, dry mouth, father's diabetes; P2 aura. |
| R5-M9 RED handoff content | **Still open** (B6 open) | P4 and P6: age and sex null. P6 has no event time. |
| R5-M10 pack gaps | **Open, needs sign-off** | B1-B7. |
| R5-m1 peak severity | **Open, needs sign-off (A1a)** | P1 0 vs 6-7; P2 3 vs 8-9. |
| R5-m2 dedupe gaps | **Still open** | pain_location after Bel (P3); HTN after chronic_illness=no (P3, C5 open); diabetes after heart_history (P1). chronic_illness after chronic_conditions (P7) is **intended** (E8 not adopted). |
| R5-m3 sitting/driving option | **FIXED** (A6e) | P3 → "Oturmak ya da araç kullanmak". |
| R5-m4 onset buckets / edit no-op | **Partly fixed** | The summary now shows "3 gün önce" after the edit. `edit_results` still echoes `few_days` / "Birkaç gün önce". "3 gündür" is still shown on the end check as the vague bucket. |
| R5-m5 chronic_illness_list wording | **Still open (harness-limited)** | P1 'tansiyon dedim ya. başka yok'. `parse_conditions` gives Hipertansiyon, but the harness may not send entries. |
| R5-m6 story cut on RED / staff text | **Still open** | P4 cut at turn 2. P6 staff_text is the same as patient_text. |
| R5-m7 fear not acknowledged | **Open, needs sign-off (C4)** | P2: "tümör mü?" asked twice. |
| R5-m8 told items "Sorulmadı" | **Still open** | P4, P6. |
| R5-m9 bleeding screen irrelevant | **Improved** (`why_tr`, C1) | All 7 patients still asked it or objected ("ne alakası var"). A3 is open. |
| R5-m10 AI warm-up | **WORSE → major** (R6-M1) | |
| R5-m11 normaliser | **Partly fixed** | "biraz. yasluk da var" → yes now. Still missing: "hergun", "aydur", "oyle bisey" (see R6-M6). |
| R5-m12 dizziness as head site | **FIXED** | P6: no "Baş" pain site (`narrative_fill.py:349,368`). |
| R5-m13 raw chief-complaint blob | **Still open** | P3, P4, P5, P7. |

## (c) Findings, critical to minor

No critical findings this round. Both REDs were correct and fast.

**R6-M1. AI warm-up blocked the story for about 15 minutes, then went `unavailable`; story turns 2-3 were never extracted (P1, P2).**
- Evidence: P1 "eta 577s … stuck at 30s … unavailable". P2 covered stayed [Ana şikâyet, Başlangıç, Ağrının yeri, Baş ağrısı] after "zikzak gibi isiklar… midem bulaniyo isiga bakamiyorum".
- Consequence: P1's "tansiyon hapi da kullaniyrum … simdi agri yok" and P2's aura, nausea, photophobia and frequency were all re-asked. Patients answered "dedim ya", "ucuncu kere soyleyrum", "kac kere soyliycem".
- Root cause: `ai_max_wait_s` defaults to 900 (`services/api/src/onvizit_api/config.py:68`). Once the wait ends, the session reads `unavailable` even after the GPU becomes ready (`booth_service.py:1074-1077`), and the queued turns are not re-extracted later.
- Fix [code]:
  - Cap the narrative wait at about 60-90 s.
  - Run the rules cue fill on every queued turn right away.
  - When the GPU becomes ready while the session is still before the end check, re-extract the queued narrative turns and mark the new facts told_unconfirmed.
  - Warm on session start or on a schedule.
- [eval]: a session-level test where the AI becomes ready after the narrative closes, and story facts from turns 2-3 must still be covered before questions.

**R6-M2. #67's no-cue red-flag abstention fires on clear denials that describe the episodic pattern (P1, P2).**
- Evidence:
  - P1 cp_rest_20min: "yok. merdivende geliyi, durunca geciyi bes dakkada" → abstain `episodic` (probe confirms). A second turn was needed.
  - P2 vision_change: "cift gorme yok ama … zikzak isiklar simsekler oluyo" → abstain. The next reply "yeni degil ki 2 senedir … kalici bulaniklik yok" → no. The aura is gone from the record.
- Root cause: `_red_flag_mixed` (`understand.py:1894-1899`, called at `1832-1833`) treats any non-negated other-content clause as possibly the flag. kardiyoloji `cp_rest_20min` has no alert cues.
- Safety: the behaviour is safe (never a wrong no), so keep the principle.
- Fixes:
  - (a) [decision-table draft], needs clinical review: optional `deny_cues` per red flag (cp_rest_20min: "durunca geç", "dinlenince geç", "merdivende"). A matching clause supports the no and does not trigger the abstention. The cue words are clinical content, so the owner must review them.
  - (b) [code]: when a red-flag item ends with a reply that abstained earlier, attach the abstained reply verbatim to the item as a staff-only note. Then "zikzak ışıklar 20 dk" reaches the doctor, no patient-facing text changes, and the "Görme değişikliği: Hayır" line no longer stands alone.
  - (c) [needs sign-off] B3e/B3f aura items.
- [eval]: the two quoted replies, expecting `no` (with deny_cues) and the note kept.

**R6-M3. "dedim ya tansiyon hapı içiyorum" to "Her gün ya da düzenli kullandığınız bir ilaç var mı?" → abstain `said_before` (P1).**
- Probe confirms.
- Root cause: the final branch `understand.py:1166-1167`. There is no yes word, "hap/içiyorum" is not an item term of `current_medicines`, and `_regular_use` (`understand.py:1961-1980`) returns None with no regular-use word.
- Fix [code]: for `_REGULAR_USE_ITEMS`, a non-negated, non-kin clause with a medicine cue (`narrative_fill._MEDICINE_CUE`, or a `parse_medicines` entry) plus a use verb → ('yes', needs_check).
- [eval]: "dedim ya tansiyon hapi iciyrum", "şeker ilacı kullanıyorum dedim ya" → yes, checked.

**R6-M4. Medicines: a neighbour's hearsay kept as the patient's drug; an occasional painkiller lost (P4, P3, P2).**
- P4: medicine_list = 'aspirin, ağrı kesici, metformin, o da demir hapı mı içiyon dedi' from "komşu … o da demir hapı mı içiyon dedi, içmiyorum ki". Probe: `parse_medicines` returns `demir`, status `ok`. Iron is a competing explanation for black stool, so this misleads staff.
  - Root cause: `KIN` (`understand.py:857-862`) has "komsum\w*" but not "komşu/komşuya/komşum hanım". `medicine_clauses` (`narrative_fill.py:244-254`) checks `_DENY` (`296`) only in the same clause, and "içmiyorum ki" is the next clause. Reported speech ("… mı içiyon dedi", second person plus "dedi") is not treated as someone else's words.
  - Fix [code]: add `komsu\w*` to KIN. Treat a clause with "dedi/diyor/demiş" and a 2nd-person verb or "mı" question as hearsay. Drop or mark `check` (reason `denied`) an entry whose drug or verb is negated in the next clause ("içmiyorum ki").
  - [eval]: P4's sentence → no `demir` entry.
- P3: "yok. agrikesici iciyom arada" → current_medicines no (correct for "regular"). The painkiller then has no home and medicine_list is never asked. Fix [code]: when the reply names a medicine, keep it as a told medicine_list entry with as_needed=true and status check.
- P2: "neredeyse hergun" frequency dropped. Fix [code]: normaliser entry "hergun" → "her gün". B3a analgesic days per month needs sign-off.

**R6-M5. Implied negatives from a "none" said with not-knowing (P7), and a pain-free state inferred from a site-specific denial (P7).**
- Evidence:
  - "babam seker var. ben bilmiyorum, hic doktor yok. hicbiri yani" → chronic_conditions none → implied diabetes=Hayır and hypertension=Hayır on the end check. For a man never tested with a classic new-diabetes picture, "Diyabet: Hayır" is misleading (R5-M5 continues).
  - "karin agri yok" → pain_present=Hayır.
- Root cause: `engine._implied_facts` (`engine.py:597`) implies from `none` whatever else the reply says. The pain_present inference comes through the reply-mention path (`item_mentions.py`), which reads a denial that names a specific site as a general no.
- Fix [code]:
  - Do not imply negatives when the reply contains an `_UNKNOWN_PHRASES` hit or "hiç doktor(a gitmedim)". Record "tanı konmamış / bilinmiyor" instead.
  - Do not derive pain_present=no from a denial that names a body site.
- [eval]: both quotes.

**R6-M6. Reader and normaliser misses.**
- "yok bilmeyrum oyle bisey" (allergy) → unknown (probe). "öyle bir şey" is not glue, so the rest is not read as a plain "yok" (`understand.py:1190-1198`).
  - Fix [code]: treat "öyle bir şey / öyle bişey" as glue, so the result is ('no', needs_check).
  - [eval]: add this reply.
- Normaliser gaps: "hergun", "aydur", "oyle bisey", "iniyo" (`normalise_tr.py:327-344`).

**R6-M7. Story body sites lost when the radiating clause has no pain word (P3).**
- Evidence: "2 aydir. sag bacaga iniyo ayaga kadar" → pain_sites Bel only.
- Root cause: `_sites` (`narrative_fill.py:363-365`) requires a `_PAIN` stem (`309`) in the same clause.
- Fix [code]: radiation verbs (in-, vur-, yayıl-) count as pain words when an earlier clause of the story names pain.
- The foot is unmatchable because there is no option: A6d, needs sign-off.
- Similarly, the `cp_radiation` options are arm/jaw only (`_radiation`, `narrative_fill.py:395-402`), so "sol kol" cannot be stored. Left/right options need sign-off. The edit correctly kept "Sol" as a note.

**R6-M8. TIA handoff has no event time (P6).**
- Evidence: the handoff onset is "Birkaç hafta önce" (the dizziness). The patient said "bu sabah … 15 dakka … geçti". The red flag is a cue red flag (`CUE_RED_FLAGS`, `narrative_fill.py:288`), so asking a confirming question is by design, and it was read correctly as yes.
- Fix:
  - [code]: attach the narrative_alert clause, with its time and duration words, verbatim to the handoff alert row.
  - [needs sign-off]: a staff label for it (D-series), and B6-style first-minute content. Age and sex were null in both RED handoffs (R5-M9).
- Staff text equal to patient text: R5-m6, still open.

**R6-M9. Dedupe gaps in the draft tables.**
- noroloji has no cover for `pain_qualities` after `headache_features` = throbbing (P2: "zonklayici yaa kac kere soyliycem"). [decision-table draft]: `- {item: pain_qualities, by: [headache_features], when: zonklayarak}`.
- ortopedi: `pain_location` after story pain_sites=Bel (P3: "bel dedim ya"). [decision-table draft]: cover `pain_location` by told `pain_sites`.
- P1 diabetes after heart_history without it, and P3 HTN after chronic_illness=no: these belong to C5. **Needs sign-off**, not a cover. Patients often do not count HTN as an illness.

**Minor**
- m1. P5 onset "3 gündür" shown as "Birkaç gün önce". After the edit, `edit_results` echoes the old value while the summary has "3 gün önce" (R5-m4). [code]: return the post-edit value; show the onset_amount on the end check per A4a.
- m2. P1 severity 0 vs 6-7, P2 3 vs 8-9. **Needs sign-off** (A1a `severity_peak`). In patient-web the candidates are offered as choices; the harness took the first.
- m3. Fear not acknowledged (P2, twice). **Needs sign-off** (C4). [code] now: pass `concerns_from_narrative` (`narrative_fill.py:201`) to the staff summary as a staff-only "hasta endişesi" line, if one does not already exist.
- m4. The bleeding screen still feels irrelevant in every non-trauma persona, even with `why_tr`. **Needs sign-off** (A3).
- m5. Told items "Sorulmadı" in the RED summaries (P4, P6). [code]: label them "Anlattı (doğrulanmadı)" as the handoff already does.
- m6. Duplicate "Ağrının yeri" labels and a triple onset in the readback (P3, P5). [code]: hide derived onset_unit/onset_amount from the readback when onset has the amount.
- m7. P3 "Yayılan" picked as a pain quality from "yayiliyo iste bacaga". This is acceptable, but it shows the gap that no aggravating/relieving item exists (needs sign-off).

**Challenger notes (dropped or downgraded)**
- "Triage has no department" (P3, P5): the department comes from the booking, and nothing shows the patient needs it. Not a bug.
- "Asked the same question verbatim" after abstentions: an artefact of the harness wording. The extra turn is real (R6-M2, R6-M3).
- "Re-asked chest pain / headache / fever after the story": the told prefix is not visible (R5-H1). For P1 and P2 the true cause is R6-M1. For P5, `child_fever` was told and set to will_ask, which is the intended confirm-a-told-red-flag flow (C2 is open).
- "chronic_illness after chronic_conditions" (P7): intended (E8 not adopted).
- P6 "oldu mu might be answered hayır, geçti": the reader handles "geçti" as a past event → yes (`understand.py:1131-1136`, probe confirms). Dropped.
- P4 re-ask of black stool before RED: intended explicit confirmation. Minor UX only.
- Auto-confirmed readbacks (P3 "Hayır" for meds, P1 allergy unknown): in patient-web a needs_check is shown. The readings themselves are still wrong (R6-M4, R6-M6).

**Needs sign-off (not new bugs):**
- R5-M1 sweat/breath split
- cp_relief_rest; neck stiffness; non-blanching rash; vaccines; DKA screen
- A1a peak severity; A3 bleeding skip; A5b/c; A6d foot; cp_radiation laterality (new proposal)
- B1a-f back-pain red flags and the weakness/numbness split; B2a-h pediatric ear/cough/rash/max temperature/antipyretic; B3a/B3e/B3f analgesic days and aura; B4a/B4b pack-years and family CAD; B5a-f diabetes pattern and YELLOW capillary glucose; B6 haemodynamic line after GI RED; B7 family history
- C2 told lead-in; C4 fear acknowledgement; C5 history check; F2 corrections
- `deny_cues` for red flags (R6-M2a)

## (d) Top 5 next changes

1. **AI cold start (R6-M1)** [code]: cap the narrative wait at about 60-90 s (`config.py:68`). Run the rules cue fill immediately. Re-extract queued story turns when the GPU becomes ready before the end check. Add pre-warming.
2. **Reader fixes with eval cases (R6-M3, R6-M6)** [code][eval]: a medicine mention means yes for `current_medicines`; "yok bilmiyorum öyle bir şey" means a checked no; normaliser entries "hergun", "aydur", "oyle bisey", "iniyo".
3. **Medicine-list hygiene (R6-M4)** [code][eval]: add `komsu\w*` to KIN; treat reported speech as hearsay; drop or mark an entry denied in the next clause; keep an occasional medicine as a told as_needed entry instead of losing it.
4. **Keep what the patient said even when no item exists (R6-M2b, R6-M8, R5-M8)** [code]: staff-only verbatim notes for abstained red-flag replies (aura), volunteered symptoms (blurred vision, dry mouth, "oturunca artıyor") and the narrative_alert clause with its time words. Do not imply negatives from a "none" said with not-knowing (R6-M5). Read radiating verbs for story pain sites (R6-M7). Add the noroloji/ortopedi covers as decision-table drafts (R6-M9).
5. **Clinical sign-off batch**: A1a, B1a-c, B2a-h, B3a/B3e, B5a-f with B7, B6, C2, C4, A6d, plus R5-M1, cp_relief_rest, neck stiffness, non-blanching rash, vaccines, DKA screen, cp_radiation laterality and red-flag `deny_cues`. These close the remaining clinical gaps seen in P2, P3, P5 and P7.