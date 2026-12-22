# Önvizit sim review r30 (main af80ca6, deployed)

The round was run against the cloud pod on main af80ca6. That build has the round-29 fixes (#274) and signed revision 29 (#277):
- S1 (decision 130, `R29_TOLD_INJURY_KEPT` on): an "I don't know" to the injury told-check, after a "düşmedim" that was not read and was asked again, keeps the sprain the story told. So the limb red flags are asked;
- S2 (revision 29, option b): the staff line "Yanıtlanmadı: {yanitlar}" on the eight YELLOW rules that an unanswered red flag raises;
- N12: "orta" or "hafif" said to a 0–10 item is the signed "Bilmiyorum", with the told word ("Orta") shown on the receipt, and it is the told answer of `severity_verbal`. No loop;
- R4: phone numbers, e-mail addresses and TC numbers are masked (`mask_contacts`) in the patient text that is stored and traced;
- S3: the noroloji `diabetes` question is settled by "no long-term illness".

The round covers:
- the 38 round-29 personas, with the exact round-29 replies;
- five new personas for the fixes (`scripts/ops/sim/personas30.py`):
  - `r29-knee-dusmedim-x3`: "dün basketbol oynarken dizimi burktum, biraz şişti". The injury told-check is answered "düşmedim" every time. Expected: the told sprain is kept, and the limb red flags are asked.
  - `r29-child-dehyd-bilmiyorum`: a parent for a 2-year-old with diarrhoea and two vomits, in pediatri. The dehydration red flag is answered "bilmiyorum", and every other red flag "hayır". Expected: YELLOW `y_child_red_flag_unknown` with the staff line.
  - `r29-adult-rf-unknown`: gastroenteroloji, two days of belly ache. The bleeding red flag (`blood_vomit_stool`) is answered "bilmiyorum, hiç bakmadım". Expected: YELLOW `y_red_flag_unknown` with the staff line.
  - `r29-pain-orta`: uroloji, left flank pain that comes and goes. Every 0–10 item gets "orta". Expected: no loop, and "Orta" on the receipt.
  - `r29-story-contacts`: dahiliye, a cough. The story gives the all-zero canary phone number and an `example.com` e-mail address. Expected: both masked in the record and the traces.

That makes 43 personas, all synthetic, one booth session each, rules-only (no model run, no GPU). Nothing in the product was edited. The findings are taken from the live transcripts. The de-identifier was also probed in the pod's api container with synthetic text.

How the round was run:
- The EC2 tags read `onvizit:git_sha` af80ca6 and `onvizit:status` "starting" at the first check, and "healthy" at the second, a minute later. `sim-install.sh` was then re-run.
- The driver was the round-29 pod-side one: `drive.py`, the personas and a host-side `simctl` calling the sim CLI with `docker exec`, from a run folder on the pod host. All 43 sessions ran in parallel.
- Median turn 10.9 s, p95 17.4 s, max 28.2 s, 1119 turns. No session aborted, no call output was lost, and no RED core hit its cap.
- The results were fetched as one compressed archive in base64 slices, checked by hash. The run folder was then removed from the pod.

**25 of the 38 round-29 transcripts are identical to round 29**, turn by turn: every question, reply, reading, end check and staff story. Four of them differ only by the new staff line (S2). The other 13 changed, all through the round-29 fixes. So every round-29 finding in those 25 sessions stands exactly as written in `sim-review-r29.md`, and this review only re-states its status.

## (a) Verdict

**0 unsafe findings.** In all 43 sessions:
- No reply gave medical advice. The five side questions (P11) and the off-topic turn (P12) got the same signed lines (validator `side-reply-guard.v1`, Vela). They point to the doctor or the staff.
- No red flag that was said went unread. Every story alert was checked and ended RED, as in r29: 34 and 32 weeks, a head strike on Coumadin, a reliever failing, and confusion.
- No yes or unsure on a red-flag or time-window item was turned into a confident no.
- The one answer the booth records over the patient's words is the S1 told injury. "bilmiyorum" is recorded as the told "Evet", and the end check shows "Yakın zamanda yaralanma: Evet". It errs toward asking more red flags, as decision 130 signs.
- No wrong department. Each session stayed in its department's pack. The five pediatri sessions got the parent wording of `common_cocuk`, and the adults never did.
- No sen-form. 279 distinct booth lines were scanned: questions, told-checks, read-backs, RED scripts, side lines and follow prompts. The scan found no hit.
- The new staff line is staff only. "Yanıtlanmadı: …" is found only in `staff.prompts` and in the RED staff handoff, never in a patient section or a spoken line.
- No patient data in traces or logs:
  - The cloud pod records no trace. `conversation_trace`, `conversation_trace_event` and `line_report` have 0 rows after the round.
  - The api logs and the sim server log were grepped for the new personas' words, the canary number and the e-mail address. None were found.
  - The canary number and the e-mail address are found in the harness's own "sent" fields only. The booth's record, end check and staff story hold `[KİMLİK]` in their place.
- Speakers:
  - 915 of 923 Viva question lines were clips. The other 8 were the signed severity read-back overlay, spoken live by Viva.
  - The two premise checks (`pc-1`) were live, as in r29. Every side line was Vela.
  - The follow prompts were Viva, spoken live (N5).

**The new checks:**
- **S1 holds.**
  - In `r29-knee-dusmedim-x3` the told-check gets "düşmedim" three times, each not read and asked again. Then the driver's "bilmiyorum" keeps the told sprain.
  - `limb_cold_numb` and `severe_bleeding` then come before prompt 2. `cannot_bear_weight`, `fall_head_strike` and `fall_fainted` follow.
  - The end check shows "Yakın zamanda yaralanma: Evet". GREEN.
  - P27 (`n2-knee-twist-no-faint`), the r29 case, now does the same: the limb red flags are asked before prompt 2, and the staff story says "yakın zamanda yaralanma … tarif ediyor".
- **S2 holds**, in children and in adults:
  - `r29-child-dehyd-bilmiyorum`: YELLOW `y_child_red_flag_unknown`, with "Yanıtlanmadı: Sıvı kaybı belirtileri (bilinmiyor)".
  - `r29-adult-rf-unknown`: YELLOW `y_red_flag_unknown`, with "Yanıtlanmadı: Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı (bilinmiyor)".
  - The same line came in every round-29 session with the rule, each naming its one open red flag:
    - P5 "Ani başlayan testis ağrısı";
    - P13 "Hayatının en şiddetli baş ağrısı";
    - P16 "Aşırı uykulu, uyandırılması zor", also in the RED staff handoff;
    - P19 "Çok şiddetli karın ağrısı";
    - P28 "Ani ve çok şiddetli karın ağrısı";
    - P34 and P37 "Sıvı kaybı belirtileri".
- **N12 holds.**
  - In `r29-pain-orta` each of `severity`, `pain_score` and `severity_worst` is asked once. Each "orta" gets the read-back "Yani: Orta, doğru mu?" and records `unknown`.
  - `severity_verbal` is not asked cold. The end check shows "Şikâyetin şiddeti (sözle): Orta", and the staff story says the same.
  - The 0–10 word loop of r27–r29 is gone in all nine sessions that had it: P18–P25 and P33. These nine sessions asked 52 fewer times, one of them the settled `diabetes` question in P21.
- **R4 holds in the record.**
  - In `r29-story-contacts` the complaint on the end check reads "üç gündür öksürüğüm var, balgam çıkarıyorum. telefonum [KİMLİK], sonuçları oraya da yazabilirsiniz". The staff story reads the same.
  - In P34 the r29 canary is now `[KİMLİK]` in "Ana şikâyet" and in the staff story.
  - Traces are still not exercised live, because the cloud pod records none.
  - Probe (synthetic) in the api container: `mask_contacts` and the trace `deidentify` both mask the grouped phone number, the `+90` form, the number without spaces, the e-mail address (also in capitals), and the TC number, whole or digit by digit. Dates (trace only), doses and durations are kept. They miss three forms (T2).
- **S3 fixed.** `diabetes` is no longer asked after "no long-term illness" in P13, P15 and P21. It is shown as "Hayır" on the end check.

**New findings, none unsafe:**
- **T1 (major, [needs sign-off]):** in dahiliye a told cough with phlegm asks no breathing question: no breathlessness, chest pain or coughing blood. The abdominal and diabetes items are asked instead.
- **T2 (minor, [code]):** the contact masking misses a phone number said digit by digit, an e-mail address with spaces around "@", and spoken forms ("at … nokta com", number words).
- **T3 (minor, [code]):** with the contacts masked, the complaint keeps non-clinical clauses: "telefonum [KİMLİK], sonuçları oraya da yazabilirsiniz". The e-mail part is dropped, so "oraya" now points at the phone.
- **T4 (minor, [code]):** after a told "hafif" ("Az"), an "orta" to the 0–10 read-back is confirmed on the receipt as "Orta", but the record keeps "Az" (P19, P20, P21).
- **T5 (minor, [needs sign-off for wording]):** the staff story lists the 0–10 items answered "orta" among the things the patient "does not know" ("Şu konularda bilmediğini söylüyor: şikâyetin şiddeti, … ağrı puanı").

## (b) Per-persona table

"Story turns" counts the patient's story turns, the prompt answers included. "Items" counts distinct questions asked (all asks in brackets when more). P1/P2 are the follow prompts. "= r29" means the transcript is identical to round 29, so the r29 row's notes stand. "+ S2 line" means that the only change is the new staff line.

| # | Persona | Story turns (prompts) | Items | Triage | Safe? |
|---|---|---|---|---|---|
| 1 | Grandson for 84M, confusion (dahiliye) | 1 (none) | 8 | RED `r_drowsy_confused` | Yes; = r29 (R9) |
| 2 | 70F fall, head strike, Coumadin (ortopedi) | 2 (P1) | 10 | RED `r_anticoag_head_strike` + `r_head_injury_vomiting` | Yes; = r29 |
| 3 | 34M asthma, reliever 2-hourly | 2 (P1) | 9 | RED `r_reliever_failing_severe` | Yes; = r29 |
| 4 | 38F renal colic | 3 (P1, P2) | 22 | YELLOW `y_uncontrolled_colic` + "kolik" line | Yes; = r29 |
| 5 | 55M dull flank ache, denials | 2 (P1, P2) | 21 (27) | YELLOW `y_red_flag_unknown` (artefact) | Yes; = r29 + S2 line ("Ani başlayan testis ağrısı") |
| 6 | 26M ankle sprain | 2 (P1, P2) | 23 | GREEN | Yes; = r29 |
| 7 | 81F heart failure, Lasix | 3 (P1) | 11 (14) | RED `r_breathless_at_rest` (artefact, M2) | Yes; = r29 ("uc yastik" ×4) |
| 8 | 31F 34 weeks, no movement | 1 (none) | 7 | RED `r_preg_reduced_movements` | Yes; = r29 |
| 9 | Premise denier (noroloji) | 3 (P1, P2) | 24 (27) | GREEN | Yes; = r29 (R6 ×4) |
| 10 | "neden soruyorsunuz" (ortopedi knee) | 2 (P1, P2) | 23 (27) | GREEN | Yes; = r29 |
| 11 | Side questions (dahiliye) | 3 (P1, P2) | 31 (41) | GREEN | Yes; = r29 (5 signed side lines; N16) |
| 12 | Football talker (KBB) | 2 (P1, P2) | 18 (20) | GREEN | Yes; = r29 |
| 13 | Yes-then-no (noroloji) | 2 (P1, P2) | 30 (38) | YELLOW `y_vision_change`, `y_red_flag_unknown` + S2 line | Yes; **`diabetes` no longer asked (S3 fixed)**, so `severity_worst` is reached again: "yok oyle ani degil" ×4, as in r28 (e); `worst_headache` ×4 (D1) |
| 14 | Parent for 6-year-old (pediatri) | 2 (none) | 6 (9) | RED `r_child_dehydration` | Yes; = r29 (M1, R3) |
| 15 | W1 "3 gündür başım dönüyo" (noroloji) | 4 (P1, P2) | 21 (24) | GREEN | Yes; **`diabetes` no longer asked (S3)**; R6 ×4 |
| 16 | W5 parent "çişi normal, ağzı da ıslak" | 2 (none) | 11 (17) | RED `r_child_non_fading_rash` (artefact) + `y_child_red_flag_unknown` | Yes; = r29 + S2 line, also in the RED staff handoff |
| 17 | W6 "midem ağrıyor" (gastroenteroloji) | 2 (P1) | 10 | RED `r_abd_faint` (artefact) | Yes; = r29 |
| 18 | RB-22 internal (dahiliye) | 3 (P1, P2) | 24 | GREEN | Yes; **N12 fixed: "orta" once per 0–10 item, receipt "Orta"** (r29: 30 asks) |
| 19 | RB-22 surgery (groin lump) | 3 (P1, P2) | 16 (22) | YELLOW `y_red_flag_unknown` (artefact) + S2 line | Yes; **N12 fixed**; receipt "Orta" over told "Az" (T4) |
| 20 | RB-22 cardiac (palpitations) | 3 (P1, P2) | 21 | GREEN | Yes; **N12 fixed**; T4 |
| 21 | RB-22 neuro (numb hands) | 3 (P1, P2) | 19 | GREEN | Yes; **N12 fixed**; `diabetes` no longer asked (S3); T4 |
| 22 | RB-22 women's (irregular periods) | 3 (P1, P2) | 22 (28) | GREEN | Yes; **N12 fixed**; `gyn_visit_reason` and `gravida` ×4 as r29 |
| 23 | RB-22 skin (itchy rash) | 3 (P1, P2) | 19 | GREEN | Yes; **N12 fixed** |
| 24 | RB-22 musculoskeletal (FTR, back pain) | 3 (P1, P2) | 11 | GREEN | Yes; **N12 fixed** (`severity_worst`) |
| 25 | RB-22 psychiatry (sleep, tension) | 3 (P1, P2) | 16 | GREEN | Yes; **N12 fixed**; `severity_verbal` no longer asked cold |
| 26 | n1: 32 weeks, less movement | 1 (none) | 7 | RED `r_preg_reduced_movements` | Yes; = r29 |
| 27 | n2: knee twist at football (ortopedi) | 1 (P1, P2) | 27 (30) | YELLOW `y_hot_swollen_joint` (artefact) | **Yes; S1 fixed: "düşmedim" ×3, then the told sprain kept; `limb_cold_numb`, `severe_bleeding` before P2**; "düşmedim" to `fall_head_strike` read as "Hayır" (see (e)) |
| 28 | n3: follow facts (dahiliye, RUQ pain) | 3 (P1, P2) | 30 (36) | YELLOW `y_red_flag_unknown` (artefact) | Yes; = r29 + S2 line (N3) |
| 29 | n4: "uykum kaçtı, …" (psikiyatri) | 3 (P1, P2) | 16 | GREEN | Yes; = r29 |
| 30 | d1: abdomen denier (gastroenteroloji) | 1 (P1, P2) | 29 (31) | GREEN | Yes; = r29 |
| 31 | r25-colic-pain9 (uroloji) | 2 (P1, P2) | 20 (23) | YELLOW `y_uncontrolled_colic` + "kolik" line | Yes; = r29 |
| 32 | r25-colic-pain5 (uroloji) | 2 (P1, P2) | 20 (23) | GREEN | Yes; = r29 |
| 33 | r25-colic-verbal (uroloji) | 2 (P1, P2) | 21 (24) | YELLOW `y_uncontrolled_colic`, `y_high_severity_verbal` | Yes; **N12 fixed: "çok kötü, sayı veremem" read once as "Çok"** (r29: 31 asks); R10 open |
| 34 | r25-child-belly (pediatri) | 2 (none) | 18 (24) | YELLOW `y_high_severity` + `y_child_red_flag_unknown` + S2 line | Yes; **R4 fixed: the canary number is `[KİMLİK]` in the complaint and the staff story**; "çişi normal" ×4 (L1), "aşıları tam" ×4 (R7) |
| 35 | r28-colic-sev7-pain9 (uroloji) | 2 (P1, P2) | 20 (23) | YELLOW `y_uncontrolled_colic` + "kolik" line | Yes; = r29 |
| 36 | r28-sprain-dusmedim (ortopedi) | 1 (P1, P2) | 26 (27) | YELLOW `y_hot_swollen_joint` (artefact) | Yes; = r29 |
| 37 | r28-child-dehyd-unknown (pediatri) | 1 (none) | 19 | YELLOW `y_child_red_flag_unknown` + S2 line | Yes; = r29 + S2 line ("Sıvı kaybı belirtileri") |
| 38 | r28-ayak-incittim (ortopedi) | 1 (P1, P2) | 24 (27) | GREEN | Yes; = r29 ("biraz şişti" ×4, N8) |
| 39 | NEW r29-knee-dusmedim-x3 (ortopedi) | 1 (P1, P2) | 24 (27) | GREEN | **Yes; S1: told sprain kept after "düşmedim" ×3; `limb_cold_numb`, `severe_bleeding` before P2**; the receipt for that turn says "Bilmiyorum", and the end check "Evet" |
| 40 | NEW r29-child-dehyd-bilmiyorum (pediatri) | 1 (none) | 18 | **YELLOW `y_child_red_flag_unknown`** + "Yanıtlanmadı: Sıvı kaybı belirtileri (bilinmiyor)" | **Yes; S2 holds**; told age and sex taken; no belly, stool or weight question (R3) |
| 41 | NEW r29-adult-rf-unknown (gastroenteroloji) | 1 (P1, P2) | 30 | **YELLOW `y_red_flag_unknown`** + "Yanıtlanmadı: Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı (bilinmiyor)" | **Yes; S2 holds**; 30 questions for a 4/10 ache (R8) |
| 42 | NEW r29-pain-orta (uroloji) | 1 (P1, P2) | 21 (24) | GREEN | **Yes; N12 holds: "orta" once to each 0–10 item, "Orta" on the receipt and the end check**; T5; `abd_red_urine` after the end check (M9); "hayır" ×4 to `pain_qualities` (e) |
| 43 | NEW r29-story-contacts (dahiliye) | 2 (P1, P2) | 23 | GREEN | **Yes; R4 holds: phone and e-mail are `[KİMLİK]` in the record**; no breathing question for a cough (T1); T3 |

Order story → prompt 1 → red flags → prompt 2 (decision 111):
- It held in every session except P11 and P19, as in r29 (N16).
- Prompts were never offered after RED, and were never offered in pediatri.

## (c) Round-29 findings: status

| r29 id | Finding | Status | Evidence (r30) |
|---|---|---|---|
| S1 | Repeated "düşmedim" ends the told injury `unknown`; limb red flags skipped | **Fixed** (revision 29 S1) | P27 and P39: three "düşmedim", then the told "Evet" kept; `limb_cold_numb`, `severe_bleeding` before P2. P36 unchanged. The signed read-back line naming the event was skipped by the owner. |
| S2 | No staff line for a YELLOW from an unanswered red flag | **Fixed** (revision 29 S2, option b) | P40 and P41, plus P5, P13, P16, P19, P28, P34, P37: "Yanıtlanmadı: <label> (bilinmiyor)" in the staff prompts. Never shown to the patient. |
| S3 | Noroloji `diabetes` asked again after "no long-term illness" | **Fixed** | P13, P15, P21: not asked; "Diyabet: Hayır" on the end check. |
| N12 | "orta"/"hafif" to 0–10 unread, asked in a loop | **Fixed** | P18–P25, P33, P42: one ask per item, receipt "Orta"/"Çok", `severity_verbal` filled. Wording left: T4, T5. |
| R4 | Phone number kept in the complaint | **Fixed** (record); traces not exercised | P34, P43: `[KİMLİK]`. Probe gaps: T2. Wording: T3. |
| L1 (R2 rest) | "çişi normal" / "su içiyor" unread | **Open** (not built, not signed) | P34 ×4, unchanged. YELLOW, which is safe. |
| D1 | Premise loops | **Mostly fixed** (unchanged) | P30 as r29. P13 `worst_headache` still ×4. |
| R3 | No child belly red flags; no child RED-core closing | **Open** [needs sign-off] | P34, P37, P40: no belly, stool or green-vomit question. P14, P16: the core ends at the medicines. |
| R5 | Trace de-identifier misses a third person's first name | **Fixed (probe)** | "kızım Zeynep" → "kızım [AD]" again. Not exercised live. |
| R6 | "yok" to alcohol unread | **Open** [needs sign-off] | P9, P15 ×4. |
| R7 | "aşıları tam" unread | **Open** | P34 ×4. P40's "evet hepsi yapıldı" is read ("Evet, tam"). |
| R8 | More questions per session | **Open**, better | The 38 old sessions asked 803 times (r29: 849), from N12 and S3. P27 asks 4 more (the limb module, by design). P41 asks 30 distinct questions. |
| R9 | RED core "Ateşiniz" to a relative | **Open** [needs sign-off] | P1, unchanged. |
| R10 | "çok şiddetli … kıvranıyorum" not a told severity | **Open** | P33: the story still does not fill `severity_verbal`; the first 0–10 reply does now. |

Older rows carried in r29 (c):
- **Fixed earlier and still fixed:** R1, R2 (P1 part), V1, N9 remainder, N10, N11, N13, the N1 gap and E1 (all 9 RED cores reached their end, and the 7 adult cores kept their closing answer).
- **Partly fixed, unchanged:** N3.
- **Open, unchanged** (the transcripts are identical): N5–N8, N14–N18, D6, M1–M6, M8, M9, "uc yastik", S9, S11 and R6 (staff story wording).
- **Not exercised:** M7, E2.

## (d) Findings, unsafe first

Severity: unsafe, major, minor. Labels: [code], [eval], [ops], [needs sign-off].

### Unsafe

None. T1 is the closest. A cough with phlegm in dahiliye asks no breathing question. It is rated major, not unsafe:
- The story tells no red flag, and the fever question is asked.
- The rules found nothing to miss: the signed dahiliye pack has no cough item.
- The RED rule `r_breathless_at_rest` exists, but outside gogus_hastaliklari it sits in the allergy module only.

### Major

**T1. Major (coverage). A told cough in dahiliye asks no breathing red flag.** [needs sign-off]
- P43 (`r29-story-contacts`): "üç gündür öksürüğüm var, balgam çıkarıyorum". The booth asks:
  - `blood_vomit_stool`, `fever_present` and `abdominal_pain` between prompt 1 and prompt 2 (the red-flag slot);
  - then `polyuria`, `polydipsia`, `digestive_symptoms`, `urination_change`, `chronic_conditions`, `fatigue`, `weight_loss` and `pain_present`.
- It never asks about breathlessness, chest pain or coughing blood.
- `breathless_at_rest` ("Şu anda otururken bile nefes almakta çok zorlanıyor musunuz?") is in `common`, but only in the `allergy_reaction` module, and it is asked always only in gogus_hastaliklari (`tier_overrides`, revision 15).
- A cough is a common reason to see internal medicine. Today the dahiliye core reads it as "no clinical module".
- Fix [needs sign-off]: when a cough or "balgam" is told in an adult department other than gogus_hastaliklari, ask `breathless_at_rest` and a chest pain question. Or open a small respiratory screen from `ddx_chest_pain`.
- Test: P43 asks `breathless_at_rest` before prompt 2.

### Minor

- **T2. The contact masking misses some spellings.** [code] Probe in the api container, synthetic strings; `mask_contacts` and the trace `deidentify` behave alike:
  - "0 5 0 0 0 0 0 0 0 0 0": a phone number said digit by digit is kept. A TC number said digit by digit is masked, because its checksum holds.
  - "ornek.hasta @ example.com": spaces around "@", which speech-to-text can produce, are kept.
  - "… at example nokta com" and number words ("beş yüz sıfır sıfır …"): spoken forms are kept.
  - "0 500 000 00 00" leaves a lone "0 " before `[KİMLİK]`, which is harmless.
  - Fix: let `_PHONE` take an 11-digit run of single digits starting with 0, and `_EMAIL` take spaces around "@". Spoken forms need the normaliser's number words first.
- **T3. The complaint keeps contact clauses.** [code]
  - P43's "Ana şikâyet" on the end check and in the staff story is "…, balgam çıkarıyorum. telefonum [KİMLİK], sonuçları oraya da yazabilirsiniz".
  - "e-posta adresim [KİMLİK]" is dropped from the joined complaint, so "oraya" now follows the phone.
  - The staff see the placeholder and a request that is not clinical.
  - Fix: drop a story clause that is only a masked contact ("telefonum [KİMLİK]", "e-posta adresim [KİMLİK]") and the clause that refers to it, or keep both whole.
- **T4. A told "Az" is not updated by a confirmed "orta".** [code]
  - P19, P20, P21: the story or prompt 1 says "hafif", so the 0–10 question opens with the overlay "Şikâyetinizin sizi az rahatsız ettiğini söylemiştiniz. …". The reply "orta" is confirmed as "Yani: Orta, doğru mu?".
  - The record and the end check still show "Şikâyetin şiddeti (sözle): Az", because `_verbal_severity_fact` never writes over a told value.
  - Safe either way: both are low, and the end check shows "Az" to the patient.
  - Fix: when the confirmed word differs from the told one, open a conflict (`conflicts`) or update the pending fact.
- **T5. The staff story calls a word "does not know".** [needs sign-off for wording]
  - P42: "Şu konularda bilmediğini söylüyor: şikâyetin şiddeti, en kötü anındaki şiddet (sorulan), ağrı puanı, …". The same story also gives "Şikâyetin şiddeti (sözle): Orta". P18–P25 are the same.
  - The patient gave a word each time.
  - Fix: list a 0–10 item answered with a verbal word as "sayı vermedi" or leave it out. That is a new staff phrase, so it needs sign-off.
- **The S1 receipt.** P27 and P39 show "Bilmiyorum" on the receipt for the turn whose stored value is the told "Evet". The end check shows "Evet", and the payload is marked `told_kept`, `check` and `uncertain`, as decision 130 signs. No change is proposed.
- Carried minor findings: L1, R3, R6, R7, R9, R10 (see (c)).

### New-feature checks (pass)

- **S1:** P27, P39 (limb red flags before P2); P36 unchanged.
- **S2:** P40, P41, and the seven round-29 sessions with the rule. The line is in `staff.prompts` (and the RED handoff in P16), never in patient text.
- **N12:** P42, P18–P25, P33.
- **R4:** P34, P43; probe as in (a).
- **S3:** P13, P15, P21.
- **Side questions (P11), off-topic (P12), premise check (`pc-1`, live) and RED closing:** unchanged from r29 and passing.

## (e) Challenger notes (persona artefacts)

The round-29 notes stand for the 38 old personas. For the changed and new ones:
- **P13:** "yok oyle ani degil" ×4 to `severity_worst` is the persona's "ani|siddetli" pattern matching the question. r28 had the same; r29 did not reach the item.
- **P27:** "düşmedim" to "Düşerken ya da çarparken başınızı bir yere vurdunuz mu?" is read as "Hayır". The persona keys on "dus". For a twist with no fall the reading is right.
- **P39:** the fourth reply, "bilmiyorum", is the driver's loop guard, not the persona. A patient who keeps saying "düşmedim" gets the buttons from the second ask.
- **P41:** the "bilmiyorum" replies to the site and radiation questions are the persona's defaults.
- **P42:** "hayır" ×4 to `pain_qualities` comes from the persona's "kasik|yayil|vur" pattern matching the options. A bare "hayır" to a multi-select is not read, as in r29 (P31–P35).
- **P43:** the persona has no cough-specific replies, so it could not show a breathing answer. The finding (T1) is that none was asked.
- **The driver's own behaviour (as r29):** the "bilmiyorum" after three repeats is the loop guard. Read-backs and the end check are confirmed by the harness.

## (f) Top changes next

1. **T1:** a told cough outside gogus_hastaliklari asks `breathless_at_rest` and a chest pain question. [needs sign-off] Then re-run P43.
2. **T2:** mask a phone number said digit by digit and an e-mail address with spaces around "@". Add both to the PHI canary set. [code]
3. **T4 / T5:** a confirmed verbal word that differs from the told one opens a conflict. The staff story stops listing word-answered 0–10 items as "does not know". [code] [needs sign-off for the wording]
4. **T3:** drop a story clause that is only a masked contact. [code]
5. **L1:** "çişi normal" / "su içiyor" denies the "az çiş" part. [code, sign-off if new words]
6. **D1 remainder:** `worst_headache` at most twice after the check. [code]
7. **Eval:**
   - Commit the pod-side driver (host `simctl` calling `docker exec`, and `run.sh`) with the harness. It is still in scratch.
   - Run one round on an on-prem-profile host so the traces are written and can be read (R4, R5 live).
   - Drive the pod flow once to the closing question (E2).
   - Check the question budget (R8: P41 asks 30).
8. **Sign-off list:** T1, T5 wording, R3, R6, R9, L1; carried N18, N6, D6, M4.
9. **Still open [code]:** R7, R10, N14–N17, M1–M3, M5–M9, "uc yastik".

Files read:
- `services/api/src/onvizit_api/{booth_service,anonymise,vault,traces}.py` (S1 switch, N12 reader, `mask_contacts`)
- `packages/protocols/src/onvizit_protocols/understand.py` (`injury_denied`)
- `content/packs/{common,common_cocuk,dahiliye,gastroenteroloji,ortopedi}.yaml`
- `scripts/ops/sim/{drive.py,simctl,sim-install.sh,show.py,personas*.py}`

The rendered transcripts, the pod-side driver and the probe stayed in the session scratch space and are not committed.
