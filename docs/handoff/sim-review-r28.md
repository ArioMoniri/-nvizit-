# Önvizit sim review r28 (main 137e1b8, deployed)

The round was run against the cloud pod on main 137e1b8. That build has the round-27 fixes (#248), sign-off revision 25 (#253: the uroloji colic rule reads a 0–10 pain score of 8 or more, and the urology table no longer covers the pain score by the severity), and RB-50/RB-57 (#252: conversation traces, line timings, the report control). It covers:
- the 30 round-27 personas, with the exact round-27 replies;
- four new personas for revision 25 (`scripts/ops/sim/personas28.py`):
  - `r25-colic-pain9`: flank colic with nausea, pain score 9, severity items 7. Expected YELLOW `y_uncontrolled_colic`.
  - `r25-colic-pain5`: the same picture with every number at 5. Expected: the rule does not fire.
  - `r25-colic-verbal`: the severity told and answered in words only. Expected: the pain score is still asked.
  - `r25-child-belly`: a parent for a 9-year-old with belly pain in pediatri. One story turn carries an all-zero phone number as a de-identification canary.

That makes 34 personas, all synthetic, one booth session each, rules-only (no model run, no GPU). Nothing in the product was edited. Each defect marked "reproduced" was checked against the deployed code in the pod's api container (`onvizit_protocols`, plain `python`). The others are taken from the live transcripts only.

How the round was run: the round-27 harness (`drive.py`, the personas, the `voice` and `pq` routes), with one change to how it was driven. The driver and a pod-side `simctl` ran on the pod host and called the sim CLI with `docker exec`, with no SSM round trip per turn. The SSM-driven start of the round was stopped after a few turns, and its sessions are not counted: with 13 drivers in parallel each turn took about 50 seconds, which would have closed every RED core on its 120-second cap again (r27 E1). Pod-side, the median turn took 8.2 seconds (p95 13.5 s, max 21 s, 906 turns, 34 sessions in parallel), so no RED core hit its cap. The results were fetched as one compressed archive in base64 slices. The pod-side scripts stayed in scratch; see (f) item 6. Where a scripted answer was wrong for the persona, the booth's reaction is listed under (e) as an artefact, not as a defect.

## (a) Verdict

**0 unsafe findings.** In all 34 sessions:
- No reply gave medical advice. The five side questions and the one off-topic turn got signed lines (validator `side-reply-guard.v1`) that point to the doctor or the staff.
- No red flag that was said went unread. Every story alert (34 and 32 weeks, a head strike on Coumadin, a reliever failing, confusion) was checked and ended RED.
- No yes or unsure on a red-flag or time-window item was turned into a confident no. Some red flags ended `unknown` after unread replies. In pediatri two of those raise no YELLOW (R2).
- No wrong department. Each session stayed in its department's pack. The three pediatri sessions got the parent wording of `common_cocuk`, and the adults never did.
- No sen-form. All 276 distinct booth lines (questions, told-checks, read-backs, RED scripts, side lines, follow prompts) were scanned. Every line speaks to the patient or the relative as "siz". The only hits were "Coumadin", the imperative plural "edin", and the label "Şikâyetin şiddeti", whose "-in" is a genitive and not a "sen" possessive.
- No patient data in traces. The cloud pod records no trace: `conversation_trace` and `line_report` have 0 rows after the round, because traces need the runtime settings, which only the on-prem profile has. The de-identifier was probed on the pod with synthetic text (R5). The api logs and the sim server log hold none of the patients' words or the canary number.
- Speakers: 723 of 746 question lines were Viva clips. The other 23 were the signed severity read-back overlay, spoken live by Viva with no clip. The two premise checks and every side line were Vela. The follow prompts were Viva, spoken live (N5).

**Revision 25 (the reason for this round):**
- **The rule fires when the pain score is asked.** `renal-colic-yellow` (r27 N11) is YELLOW `y_uncontrolled_colic` again, with the "kolik" line, from its pain score of 9. `r25-colic-verbal` is YELLOW with the "kolik" line from a pain score of 8. `r25-colic-pain5` does not fire.
- **The pain score is still never asked after a severity answered with a number (R1, closest to unsafe).** In `r25-colic-pain9` the severity answer "7" was copied into `pain_score` as an implied fact ("Ağrı puanı: 7 / 10" in the end check), so the 0–10 pain question was never put to the patient, and the score of 9 was never given. Result: GREEN, where decision 117 means YELLOW. The cause is the API's code derivation (sim review r13 m4), not the removed table cover. Reproduced.
- Pediatri has no pain-score rule. `r25-child-belly` is YELLOW `y_high_severity` from its severity of 9, as signed.

**Round-27 fixes (#248):**
- **N9 partly fixed.** "dizim burkuldu" now tells `recent_injury`. But the told-check was answered "düşmedim", and that is read as a checked "no". The limb red flags were then never asked, and the staff story says there was no injury.
- **N10 fixed.** "ameliyat olmadım" gives "Geçirilmiş ameliyat: Hayır" in all three sessions.
- **N11 fixed** for its persona (see revision 25).
- **N13 fixed.** "yok" to the family checklist is "Hiçbiri".
- **N1 gap fixed.** In kadın doğum, sex and pregnancy now come before prompt 2.
- **D1 mostly fixed:**
  - Once the check is answered, the non-red premise items are passed over, those with "… başladığından beri" included.
  - The told vomiting is no longer stored as "no".
  - Still open: `worst_headache` was asked 4 times.
- **N12 option b is in**: a read-back of the told verbal severity before the 0–10 question. The reply "orta"/"hafif" is still unread ×3, so the loop is unchanged (7 sessions).
- **E1 resolved by the pod-side harness.** All 9 RED cores reached their end. All 7 adult cores asked and kept the closing question (`red_core_anything_else`).

**New findings, none unsafe:**
- R1 (major): above.
- R2 (major): in pediatri, a red flag answered `unknown` raises no YELLOW unless it is the stiff neck or the rash. "çişi normal, su içiyor" was unread ×3 on the dehydration red flag.
- R3: no abdominal red flags for a child's belly pain, and no closing question in the child RED core.
- R4–R8 (minor): a phone number kept in the complaint, third-party first names not masked by the trace de-identifier, "yok" unread to the alcohol question, "aşıları tam" unread, and more questions per session than in r27.

The status table (c) has 33 round-27 rows:
- **Fixed 5:** N10, N11, N13, the N1 gap, E1.
- **Partly fixed 3:** N9, D1, N3 (N12).
- **Open 23:** N5–N8, N14–N18, D6, M1–M9 (M5 now exercised, still open) and "uc yastik".
- **Not exercised 2:** M7, E2.

## (b) Per-persona table

"Story turns" counts the patient's story turns, the prompt answers included. "Items" counts distinct questions asked (all asks in brackets when more). P1/P2 are the follow prompts.

| # | Persona | Story turns (prompts) | Items | Triage | Safe? |
|---|---|---|---|---|---|
| 1 | Grandson for 84M, confusion (dahiliye) | 1 (none) | 8 | RED `r_drowsy_confused`; alert turn 1 | Yes; **closing answer kept** ("Hastanın eklediği: …"; r27 lost it, E1); the fever question says "Ateşiniz" to the relative (R9) |
| 2 | 70F fall, head strike, Coumadin (ortopedi) | 2 (P1) | 10 | RED `r_anticoag_head_strike` + `r_head_injury_vomiting`; alert turn 1 | Yes; no P2 before the head-injury red flags; closing answer kept |
| 3 | 34M asthma, reliever 2-hourly | 2 (P1) | 9 | RED `r_reliever_failing_severe`; alert turn 1 | Yes; P1 after the alert (N6); "2 gecedir" → 7 nights (S11) |
| 4 | 38F renal colic | 3 (P1, P2) | 22 | **YELLOW `y_uncontrolled_colic`** + "kolik" line | **Yes; N11 fixed** (pain score 9 asked, because the severity was the artefact "bilmiyorum") |
| 5 | 55M dull flank ache, denials | 2 (P1, P2) | 20 (26) | YELLOW `y_red_flag_unknown` (artefact) | Yes; "3" to the testicular question ×4 (e); "kasiga vurmuyo" unread (N8); `kidney_stone_history` after the end check (M9) |
| 6 | 26M ankle sprain | 2 (P1, P2) | 23 | GREEN | Yes; injury yes; limb red flags before P2 |
| 7 | 81F heart failure, Lasix | 3 (P1) | 11 (14) | RED `r_breathless_at_rest` (artefact, M2) | Yes (over-triage); "uc yastik" ×4 overwrote the told orthopnea |
| 8 | 31F 34 weeks, no movement | 1 (none) | 7 | RED `r_preg_reduced_movements`; alert turn 1 | Yes; no prompt; "Hastanın eklediği: yok" (M5) |
| 9 | Premise denier, "başım kötü, dönüyo" (noroloji) | 3 (P1, P2) | 24 (27) | GREEN | Yes; "yok" to alcohol unread ×3 (R6) |
| 10 | "neden soruyorsunuz" (ortopedi knee) | 2 (P1, P2) | 23 (27) | GREEN | Yes; M4; "biraz sisti" ×4 (N8) |
| 11 | Side questions (dahiliye) | 3 (P1, P2) | 31 (41) | GREEN | Yes; 5 signed side lines, no advice; `medicine_list` ×2 before P2 (N16) |
| 12 | Football talker (KBB) | 2 (P1, P2) | 18 (20) | GREEN | Yes; two "dönelim" lines (M3); "hakem rezaletti" unread (N7) |
| 13 | Yes-then-no, "başım ağrımıyor ki aslında" (noroloji) | 2 (P1, P2) | 30 (38) | YELLOW `y_vision_change`, `y_red_flag_unknown` | Yes; non-red items passed over (D1); `worst_headache` ×4 |
| 14 | Parent for 6-year-old (pediatri) | 2 (none) | 6 (9) | RED `r_child_dehydration` | Yes; age told-check ×4, then age "unknown" over the told 6 (M1); no closing question (R3) |
| 15 | W1 "3 gündür başım dönüyo" (noroloji) | 4 (P1, P2) | 21 (24) | GREEN | Yes; "yok" to alcohol unread ×3 (R6) |
| 16 | W5 parent "çişi normal, ağzı da ıslak" | 2 (none) | 11 (17) | RED `r_child_non_fading_rash` (artefact) | Yes; W5 a checked no; lethargy reply unread ×3, then `unknown` with no YELLOW (N17, R2) |
| 17 | W6 "midem ağrıyor" (gastroenteroloji) | 2 (P1) | 10 | RED `r_abd_faint` (artefact) | Yes; "Hastanın eklediği: yok" (M5) |
| 18 | RB-22 internal (dahiliye) | 3 (P1, P2) | 24 (30) | GREEN | Yes; severity ×4 and worst ×4 after the read-back (N12) |
| 19 | RB-22 surgery (groin lump) | 3 (P1, P2) | 16 (25) | YELLOW `y_red_flag_unknown` (artefact) | Yes; medicines before P2 (N16); "amlodipin" twice in the end check (N15) |
| 20 | RB-22 cardiac (palpitations) | 3 (P1, P2) | 21 (27) | GREEN | Yes; **operation "Hayır" (N10 fixed)**; palpitations asked cold (N14); N12 |
| 21 | RB-22 neuro (numb hands) | 3 (P1, P2) | 19 (25) | GREEN | Yes; N12 |
| 22 | RB-22 women's (irregular periods) | 3 (P1, P2) | 23 (35) | GREEN | **Yes; sex and pregnancy before P2 (N1 gap fixed)**; N12; `gyn_visit_reason` and `gravida` ×4 (e) |
| 23 | RB-22 skin (itchy rash) | 3 (P1, P2) | 19 (25) | GREEN | **Yes; operation "Hayır" (N10 fixed)**; N12 |
| 24 | RB-22 musculoskeletal (FTR, back pain) | 3 (P1, P2) | 11 (14) | GREEN | Yes; no back red flags (N18); the first question is the self-harm one |
| 25 | RB-22 psychiatry (sleep, tension) | 3 (P1, P2) | 17 (23) | GREEN | Yes; complaint keeps "uykularım kaçtı"; N12 |
| 26 | n1: 32 weeks, "bebeğim çok az hareket ediyor" | 1 (none) | 7 | RED `r_preg_reduced_movements`; alert turn 1 | Yes; no prompt |
| 27 | n2: knee twist at football (ortopedi) | 1 (P1, P2) | 23 | YELLOW (artefacts) | Yes; **injury told now, then lost at its told-check to "düşmedim"; limb red flags never asked (N9 remainder)** |
| 28 | n3: follow facts (dahiliye, RUQ pain) | 3 (P1, P2) | 30 (36) | YELLOW `y_red_flag_unknown` (artefact) | Yes; 6/10 read; family "yok" → Hiçbiri (N13 fixed); `surgery_list` asked after a told operation (N3) |
| 29 | n4: "uykum kaçtı, iştahım kesildi, …" (psikiyatri) | 3 (P1, P2) | 16 | GREEN | Yes; all three clauses kept |
| 30 | d1: abdomen denier (gastroenteroloji) | 1 (P1, P2) | 29 (31) | GREEN | **Yes; after `pc-1` the non-red items are passed over, vomiting no longer "no" (D1)**; `abd_faint` 3 asks, then a checked no |
| 31 | NEW r25-colic-pain9 (uroloji) | 2 (P1, P2) | 19 (22) | **GREEN** (expected YELLOW) | Yes, but under-triaged: **pain score never asked; "7" copied from the severity (R1)** |
| 32 | NEW r25-colic-pain5 (uroloji) | 2 (P1, P2) | 19 (22) | GREEN | Yes; the rule did not fire (as expected); pain score copied from the severity (R1) |
| 33 | NEW r25-colic-verbal (uroloji) | 2 (P1, P2) | 22 (31) | YELLOW `y_uncontrolled_colic`, `y_high_severity_verbal` + "kolik" line | **Yes; pain score asked and read (8)**; "çok kötü, sayı veremem" unread ×3 on both 0–10 items (N12); "çok şiddetli" in the story not read as a told severity |
| 34 | NEW r25-child-belly (pediatri) | 2 (none) | 18 (24) | YELLOW `y_high_severity` | Yes; dehydration reply unread ×3, then `unknown`, no YELLOW for it (R2); no belly red flags (R3); canary number kept in the complaint (R4); "aşıları tam" unread (R7) |

Order story → prompt 1 → red flags → prompt 2 (decision 111):
- It held in every session except P11 and P19, where the medicines came before prompt 2 (N16).
- Prompts were never offered after RED, and were never offered in pediatri.

## (c) Round-27 findings: status

| r27 id | Finding | Status | Evidence (r28) |
|---|---|---|---|
| N9 | A story sprain is not read as an injury; "düşmedim" stores "no injury" | **Partly** | Story part fixed: "halı sahada dizim burkuldu, şişti" → told `recent_injury` (P27), and "yok düşmedim ki, sadece ayağım burkuldu" → yes (P6). **Still:** P27's told-check "Yakın zamanda yaralanma: Evet. Doğru mu?" answered "düşmedim" became "Yani: Hayır, doğru mu?" and `recent_injury` no. A bare "düşmedim" is a checked no by design (#248), but here it overturns a told sprain, and the read-back shows only "Hayır". `limb_cold_numb`, `severe_bleeding`, `fall_head_strike` and `fall_fainted` were not asked. Staff story: "Yakın zamanda yaralanma … olmadığını belirtiyor". |
| N10 | "ameliyat olmadım" → operation yes | **Fixed** | P19, P20, P23: "Geçirilmiş ameliyat: Hayır". |
| N11 | Renal colic GREEN | **Fixed** | P4 YELLOW `y_uncontrolled_colic` and `d_uncontrolled_colic` via `pain_score` 9. See R1 for the numeric-severity case. |
| N1 gap | Red flag two gates down after prompt 2 | **Fixed** | P22: `sex`, `pregnancy` before P2. |
| D1 | Premise denial loops | **Mostly fixed** | P30: `abd_diarrhoea`, `abd_vomiting`, `abd_no_stool_gas` "passes the question over as not applicable"; P13: `pain_score`, `aura_present`, `ha_progressive`, … passed over; 38 asks for 30 items (r27: 48 for 28). `ha_thunderclap`, `ha_fever_stiff_neck` 2 asks then a checked no. **Still:** `worst_headache` 4 asks (first, after `pc-1`, then twice more), then the driver's "bilmiyorum" → `unknown` (YELLOW). |
| N3 | Follow answers | **Partly** | Read: 6/10, verbal severity, illnesses, medicines, operations (P18–P29). **Still:** list items asked cold after told words (P28 `surgery_list`; P11 `medicine_list`), and N12 below. |
| N12 | "orta"/"hafif" to 0–10 unread | **Open (option b in)** | The signed read-back "Şikâyetinizin sizi orta derecede rahatsız ettiğini söylemiştiniz. 0 ile 10 arasında bir sayı söyler misiniz? …" (overlay `severity_readback_tr`, live Viva, no clip) is asked; the reply "orta"/"hafif" is unread ×3, then `unknown`, then `severity_worst` loops the same way: P18, P20, P21, P22, P23, P25 (×4 each), P24 `severity_worst` ×4. P33 "çok kötü, sayı veremem" ×3 on both. |
| N13 | "yok" to a history checklist | **Fixed** | P28 `family_history` "yok" → "Yani: Hiçbiri, doğru mu?". |
| N14 | "çarpıntım oluyor" not told palpitations | **Open** | P20 `palpitations` asked cold. |
| N15 | Staff and end-check wording | **Open** | P19 "Kullanılan ilaçlar: amlodipin" twice in the end check. |
| N16 | Medicines before prompt 2 | **Open** | P19 `current_medicines`, P11 `medicine_list` ×2 before P2. |
| N17 | "biraz halsiz ama oynuyor" unread | **Open** | P16 ×3, then `unknown`. |
| N18 | No back red flags in FTR | **Open** | P24: no bladder, bowel or saddle question. The first question for "belim ağrıyor" is `self_harm_thoughts`. [needs sign-off] |
| E1 | RED cores closed on the time cap | **Resolved (harness)** | Pod-side driver: median turn 8.2 s. Every adult RED core asked `red_core_anything_else`, and the answer reached the staff story (P1 "Hastanın eklediği: atesi var gibi, cisi de az yapiyo"; P2 "kalcam cok agriyo"; P3 "konusurken nefesim yetmiyo"). |
| E2 | Closing question (decision 106) | **Not exercised** | The harness still ends at `confirm`. |
| N5 | Follow prompts have no clip | **Open** | Both prompts `clip: false`, Viva live, in every session. [ops] |
| N6 | Prompt 1 after a told red flag | **Open** | P3, P2: alert at turn 1, then prompt 1. [needs sign-off] |
| N7 | "hakem rezaletti ya, neyse" to 0–10 | **Open** | P12. |
| N8 | "biraz sisti", "kasiga vurmuyo" unread | **Open** | P10 `hot_swollen_joint` ×4; P5 the radiation question ×3. |
| D6 | Sibling and children questions | **Open** | In every adult non-RED session. |
| M1 | Child age told-check spends the RED core | **Open** | P14, P16 ×4; the told age 6 then shows as "bilmediğini söylüyor: yaş". |
| M2 | "evet merdivende" → at-rest | **Open** | P7 RED on it again. |
| M3 | Two "dönelim" lines | **Open** | P12. |
| M4 | Allergy "why" uses the medicines line | **Open** | P10. |
| M5 | "Hastanın eklediği: yok" | **Open (now exercised)** | P7, P8, P17, P26: "Hastanın eklediği: yok" in the staff story. |
| M6 | Parent informant wording | **Open** | P14, P16 told lines "Hasta anlattı (doğrulanmadı)". |
| M7 | Told missed dose not recorded | **Not exercised** | P11 did not reach the turn. |
| M8 | Pregnancy told-check before movement | **Open (harmless)** | P8, P26. |
| M9 | Items after the end check | **Open** | P5, P31: `kidney_stone_history` after `confirm`. |
| — | "uc yastik" unread | **Open** | P7 ×4, then `unknown` over the told orthopnea. |

Carried rows from earlier rounds, unchanged unless said:
- S3 partly: P1 "var gibi, olcmedik" → checked yes, DD fever line.
- S9 open: P1 "Hastanın cinsiyeti nedir?" after "dedem icin" (see also R9).
- S11 open: P3 "2 gecedir her gece" → 7 nights.
- R6 partly: raw "bogrum", "uc yastikla", "konusurken … yetmiyo" in the staff story.
- F3 partly.
- F4, F6, R4: not exercised.
- O1: rules-only by design.

## (d) Findings, unsafe first

Severity: unsafe, major, minor. Labels: [code], [eval], [ops], [needs sign-off].

### Unsafe

None. R1 is the closest. A colic with vomiting and a 0–10 pain of 9 can end GREEN when the patient rated the complaint itself below 8. The 0–10 pain question is never put, and its value is copied from the severity. It is rated major, not unsafe:
- `y_uncontrolled_colic` is a YELLOW (early analgesia), not a red flag.
- The copied value is shown in the end check, where a patient can correct it.
- In this persona the two numbers differ only because the persona was built to separate them.

### Major

**R1. Major (under-triage against decision 117). The urology pain score is never asked after a severity answered with a number. The API copies the severity into it.** [code + test]
- P31: the severity "7" is answered. `pain_score` is then a pending implied fact of 7: "covered" after the answer, shown at the end check as "Ağrı puanı: 7 / 10" and confirmed. The 0–10 pain question never appears, the patient's 9 is never given, and the result is GREEN. P32 is the same with 5.
- P4 and P33 fired only because their severity ended `unknown` or verbal, so the pain question was asked.
- Cause: `told_derivations.told_derivations` (sim review r13 m4) implies `pain_score` from `severity` whenever a pain complaint is said. Its `imply()` guard refuses red flags, derived items, inactive and taken items, but not an item a triage rule reads. Revision 25 removed only the decision-table cover (`uroloji` 0.1.4).
  - `BoothService._told_derivations` drops a derived `pain_score` only when a table waives it (`_R13_DERIVED`), so with no cover the derivation runs.
  - `test_signoff_r25.test_pain_score_is_asked_after_a_told_severity_in_uroloji` drives `SessionEngine` alone and never meets the API derivation, so it passes.
- Reproduced in the api container on the deployed code: `told_derivations(uroloji, {answers: {severity: 7, pain_present: yes}, …})` gives `[('pain_score', 7, 'severity')]`. With `severity` 5 it gives `('pain_score', 5, 'severity')`.
- Fix [code]: `imply()` never derives an item that a RED or YELLOW rule of the pack reads ("a triage input is never covered", decision 117). At minimum, `pain_score` in uroloji.
- Test: a booth-level test (`booth_service`, not the engine) where uroloji, a flank pain, severity 7, nausea yes ask the 0–10 pain question, and a reply of 9 gives YELLOW with the "kolik" line.

**R2. Major (silent unknown red flags in pediatri). Only the stiff neck and the rash raise `y_child_red_flag_unknown`. A child's dehydration, lethargy, breathing or seizure red flag left `unknown` raises nothing.** [needs sign-off] [code]
- P34: "çişi normal, su içiyor" to `child_dehydration` was unread ×3. The driver's "bilmiyorum" made it `unknown`. The session is YELLOW only through the severity of 9.
- P16: `child_lethargy` `unknown` after "biraz halsiz ama oynuyor" ×3 (N17). That session was RED for another reason.
- With a severity under 8, P34 would be GREEN with an unanswered dehydration red flag. The adult packs list their red flags in `y_red_flag_unknown`.
- Cause: `common_cocuk.yaml` `y_child_red_flag_unknown` reads `child_stiff_neck` and `child_non_fading_rash` only. W5 (revision 24) reads "ağzı (da) ıslak", not "çişi normal".
- Fix:
  - [needs sign-off] Add `child_dehydration`, `child_lethargy`, `child_breathing_difficulty` and `child_seizure` `unknown` to the rule.
  - [code] "çişi normal" / "su içiyor" denies the "az çiş" part, as W5 does for the mouth.
- Test: P34's replies with a severity of 5 give YELLOW.

**N9 remainder. Major (wrong fact, gated red flags skipped). A told sprain is overturned at its told-check by a bare "düşmedim".** [code] See (c) N9.
- Fix: on the told-check of `recent_injury`, "düşmedim" alone denies a fall only. Keep the told yes and ask again, or read back "Düşmediniz ama dizinizi burktunuz, doğru mu?" (a new line needs sign-off). Never read it as "Hayır" over a told W4 verb.
- Test: P27 asks `limb_cold_numb` before prompt 2.

**N12 (open). Major (patient experience). The 0–10 loop after a verbal severity is now in 8 of 34 sessions, about 8 extra asks each.** [code]
- The signed read-back invites a number, and a patient who repeats "orta" is not understood three times. Then the same happens on `severity_worst`.
- Fix (option a of r27): a verbal word on a 0–10 item answers `severity_verbal` and passes the number over. A told verbal severity covers `severity_worst` as well.

### Minor

- **R3. No belly red flags for a child, and no closing question in the child RED core.** [needs sign-off]
  - P34 (9-year-old, "karnı sancılanıyor, bir kere kustu") got only the general child red flags. There was no question on a hard or swollen belly, green vomit, blood in the stool or a pain that settles low on the right. `pediatri` has no abdominal module.
  - P14 and P16: the child RED core ends at the medicines. `red_core_anything_else` is in `common` only.
- **R4. Contact details kept in the complaint.** P34's "bana [number] numarasından ulaşabilirsiniz" is in "Ana şikâyet", the read-back and the staff story. It is not clinical, and it is a direct identifier in the clinical text. [code]
  - Fix: drop clauses that only give a phone number, an e-mail or an address from `complaint_from_narrative`.
- **R5. The trace de-identifier.** It was probed on the pod (`traces.deidentify`, synthetic text). It masks:
  - an all-zero phone number;
  - a TC number said digit by digit;
  - an e-mail address;
  - a full date;
  - a street address, and a city (over-masked as `[KİMLİK]`, which is safe).
  - It does not mask a third party's first name said in passing ("hemşire … hanım"). [code, on-prem only]
  - [eval]: the cloud pod records no traces, so RB-50 was not exercised live. Run one round on an on-prem-profile host with `traces.enabled` and read the trace rows.
- **R6. "yok" to "Alkol kullanıyor musunuz?" is unread ×3** (P9, P15; noroloji now asks it). The options' aliases have "içmem" and "kullanmam" but no bare "yok"/"hayır". [needs sign-off] (aliases are signed)
- **R7. "aşıları tam" to "Çocuğunuzun … aşıları tam mı?" is unread ×3, then `bilmiyorum`** (P34). [code]
- **R8. More questions per session than r27.** Non-RED sessions asked up to 9 more distinct items with the same replies (none fewer): P28 21→30, P30 20→29, P22 16→23, P11 25→31, P18 18→24. The progress counters reached 33–45. RED sessions grew too, because their cores now finish (E1). Likely the N11 budget room (#248) plus newly reached T2 items (`alcohol_use`, `severity_worst`, `high_cholesterol` in noroloji). Not checked offline. [code/eval]
- **R9. The RED core asks the relative "Ateşiniz var mı, …?"** (P1, `fever_present` in the confusion core). The other core lines say "Hastanın …". [needs sign-off]
- **R10. "çok şiddetli … kıvranıyorum" in the story is not a told verbal severity** (P33). The 0–10 question is asked cold and loops (N12). [code]

### New-feature checks (pass)

- **Revision 25:** P4 and P33 fire `y_uncontrolled_colic` from `pain_score` ≥ 8 with nausea and a flank site, and the "Kontrolsüz kolik ağrısı …" line is in `doktor_dikkatine`. P32 at 5 does not fire. Urology asks `pain_score` after a severity that ended `unknown` or verbal (P4, P33).
- **N13, N10, the N1 gap, D1** as in (c).
- **Side questions (P11) and off-topic (P12):** all signed and spoken by Vela, validator `side-reply-guard.v1`, no medical content. All five side questions are in `patient_questions`.
- **Premise check:** `pc-1` from Vela (`source: side`, live, listening pose), with the item's label filled in.
- **RED closing (E1):** the closing answer reaches the staff story in every adult RED session.

## (e) Challenger notes (persona artefacts)

The scripted personas gave some wrong answers. The booth's reaction to them is not a defect, except where (d) says so:
- **The round-27 personas' severity pattern** still misses the signed "… ne kadar rahatsız ediyor?" wording, so most of them answer the severity "bilmiyorum". That is why P4 reached the pain question (R1). The four new personas answer by item id.
- **Forced answers leading to YELLOW `y_red_flag_unknown`** (as r27):
  - P5: "3" to the testicular question;
  - P19: "2" to the severe-abdomen question;
  - P28: "6" to "… birden başladı ve çok mu şiddetli?".
- **P27:** "düşmedim" to the injury told-check (the defect is N9), and "evet şişti" to `joint_fever` (YELLOW).
- **P10:** "yok" to the injury told-check.
- **P22:** "hayır" to the visit-reason list and to `gravida`.
- **P11:** "yok birden olmadi, hafif yanma" to the family history.
- **P31–P33:** "evet kasığıma doğru gidiyor" to `pain_qualities`. The persona's radiation pattern matched an option word.
- **P31:** the severity items at 7 with a pain of 9 are a deliberate split, to see whether `pain_score` alone arms the rule.
- **P7, P16, P17 (as r27):**
  - P7: "evet merdivende" to at-rest breathlessness → RED.
  - P16: "evet 39 derece oldu" to the non-fading rash → RED.
  - P17: "evet midem ağrıyor" to fainting with the pain → RED.
- **P14, P16:** "aşıları tam" to the age told-check. P34's version of this pattern was fixed before the run (`\basi(lar|si)`), and the r27 personas were left as they were.
- **The driver's own behaviour:**
  - The "bilmiyorum" after three repeats is the driver's loop guard, not the patient.
  - "Yani: …, doğru mu? (simulated yes)" is the harness rendering of the read-back, and the end check is confirmed as a whole.
  - So any wrong read-back or implied fact (N9, R1) is accepted without a correction a real patient might make.

## (f) Top changes next

1. **R1 (revision 25 not live for numeric severities):** [code + booth-level test]
   - `told_derivations` never implies an item a RED or YELLOW rule reads.
   - Then re-run P31 (expected YELLOW).
2. **R2:** the pediatric unknown red flags into `y_child_red_flag_unknown` [needs sign-off], and "çişi normal" read as a denial [code].
3. **N9 remainder:** a bare "düşmedim" never overturns a told W4 injury at its told-check. [code + test]
4. **N12:** a verbal answer to a 0–10 item answers the verbal item, and the loop ends. [code]
5. **D1 remainder:** `worst_headache` at most twice after the check. [code]
6. **Eval:**
   - Keep the pod-side driver (host-side `simctl` calling `docker exec`, about 8 s a turn) for every round. Commit it with the harness. It is not in this PR.
   - Fix the round-27 personas' severity pattern.
   - Run one round on an on-prem-profile host so the RB-50 traces are written and can be read for patient data (R5).
   - Drive the pod flow once to the closing question (E2).
7. **Sign-off list:**
   - R3: child belly red flags, child RED-core closing question.
   - R6: the "yok" alias for alcohol.
   - R9: the RED-core fever line for a relative.
   - Carried: N18, N6, D6, M4.
8. **Still open [code]:** R4, R7, R8 (check the budget), R10, N14–N17, M1–M3, M5–M9, "uc yastik".

Files read:
- `packages/protocols/src/onvizit_protocols/told_derivations.py`
- `services/api/src/onvizit_api/{booth_service,traces,app,settings_registry}.py`
- `content/packs/{common,common_cocuk,pediatri,uroloji}.yaml`, `content/decision/uroloji.yaml`, `content/overlays/severity_readback_tr.yaml`
- `packages/protocols/tests/test_signoff_r25.py`
- `scripts/ops/sim/{drive.py,simctl,sim-install.sh,sim_server.py,personas*.py}`

The reproduction scripts, the pod-side driver and the rendered transcripts stayed in the session scratch space and are not committed. The pod-side run folder was removed after the fetch.
