# Önvizit sim review r29 (main 1c2c362, deployed)

The round was run against the cloud pod on main 1c2c362. That build has the round-28 fixes and signed revision 28 (#270):
- R1 (decision 117): a code derivation never fills an item that a signed RED or YELLOW rule reads, so urology asks the 0–10 pain score after a numeric severity;
- the N9 remainder: a bare "düşmedim" no longer overturns a sprain told in the story;
- R5: `traces.mask_names`;
- revision 28: P1 (the four pediatric red flags left `unknown` are YELLOW), L2 (the tears words) and V1 ("incit" is an injury verb).

The round covers:
- the 34 round-28 personas, with the exact round-28 replies;
- four new personas for the fixes (`scripts/ops/sim/personas29.py`):
  - `r28-colic-sev7-pain9`: right flank colic, vomited twice, severity items 7 as numbers, pain score 9. Expected: the pain question is asked, then YELLOW `y_uncontrolled_colic`.
  - `r28-sprain-dusmedim`: "bileğimi burktum, şişti". The injury told-check is answered "düşmedim", and the re-ask "evet burktum". Expected: the limb red flags are asked.
  - `r28-child-dehyd-unknown`: a parent for a 4-year-old with diarrhoea and one vomit in pediatri. The dehydration red flag is answered "bilmiyorum, dikkat etmedim", every other red flag "hayır", and the severity 5. Expected: YELLOW `y_child_red_flag_unknown`.
  - `r28-ayak-incittim`: "dün halı sahada ayağımı incittim". Expected: the injury is read as told.

That makes 38 personas, all synthetic, one booth session each, rules-only (no model run, no GPU). Nothing in the product was edited. The findings are taken from the live transcripts. The de-identifier was also probed in the pod's api container with synthetic text.

How the round was run:
- The EC2 tag `onvizit:status` was "healthy" on 1c2c362 at the first check, and `sim-install.sh` was re-run.
- The driver was the round-28 pod-side one: `drive.py`, the personas and a host-side `simctl` calling the sim CLI with `docker exec`, from a run folder on the pod host. All 38 sessions ran in parallel.
- Median turn 9.2 s, p95 14.4 s, max 21.6 s, 1023 turns. No session aborted, and no RED core hit its cap.
- The results were fetched as one compressed archive in base64 slices, checked by hash. The run folder was then removed from the pod.

**25 of the 34 round-28 transcripts are identical to round 28**, turn by turn: every question, reply, reading, end check and staff story. Only 9 changed, all through the round-28 fixes. So every round-28 finding in those 25 sessions stands exactly as written in `sim-review-r28.md`, and this review only re-states its status.

## (a) Verdict

**0 unsafe findings.** In all 38 sessions:
- No reply gave medical advice. The five side questions (P11) and the off-topic turn (P12) got the same signed lines (validator `side-reply-guard.v1`, Vela). They point to the doctor or the staff.
- No red flag that was said went unread. Every story alert was checked and ended RED: 34 and 32 weeks, a head strike on Coumadin, a reliever failing, and confusion.
- No yes or unsure on a red-flag or time-window item was turned into a confident no.
- No wrong department. Each session stayed in its department's pack. The four pediatri sessions got the parent wording of `common_cocuk`, and the adults never did.
- No sen-form. 310 distinct booth lines were scanned: questions, told-checks, read-backs, RED scripts, side lines and follow prompts. The scan found no hit. The only words with a "-in" ending were "Coumadin", the imperative plural "edin" and the genitive label "Şikâyetin şiddeti", as in r28.
- No patient data in traces or logs:
  - The cloud pod records no trace. `conversation_trace`, `conversation_trace_event` and `line_report` have 0 rows after the round.
  - The api logs and the sim server log were grepped for the new personas' words and the canary number. None were found.
- Speakers:
  - 824 of 847 Viva question lines were clips. The other 23 were the signed severity read-back overlay, spoken live by Viva.
  - The two premise checks (`pc-1`) and every side line were Vela.
  - The follow prompts were Viva, spoken live (N5).

**The round-28 fixes:**
- **R1 fixed.** With a numeric severity, uroloji now asks the 0–10 pain score.
  - `r25-colic-pain9` (GREEN in r28) is YELLOW `y_uncontrolled_colic` with the "kolik" line, from the score of 9.
  - The new `r28-colic-sev7-pain9` is the same: severity 7, then "Ağrınıza 0 ile 10 arasında kaç puan verirsiniz?", then 9, then YELLOW with the "Kontrolsüz kolik ağrısı" line. The staff story gives both numbers.
  - `r25-colic-pain5` asks the score and stays GREEN, as expected.
  - `colic-denied-verbs` now asks it too. It gets 3, where r28 copied a 3 from the severity.
  - The sweep's other effect showed in noroloji: `diabetes` is asked again after "no long-term illness" in P13, P15 and P21, with one more question each.
- **N9 remainder: fixed for one "düşmedim", not for a repeated one (S1).**
  - In `r28-sprain-dusmedim`, "düşmedim" to "Yakın zamanda yaralanma: Evet. Doğru mu?" is not read, and the same check is asked again. "evet burktum" confirms it. `limb_cold_numb` and `severe_bleeding` then come before prompt 2.
  - In P27 (`n2-knee-twist-no-faint`) the patient says "düşmedim" three times. The driver's loop guard then says "bilmiyorum". `recent_injury` ends `unknown` over the told sprain, and the limb red flags are never asked. That is the same end state as r28, with three more asks.
- **R2 fixed (revision 28 P1).**
  - The new `r28-child-dehyd-unknown` is YELLOW `y_child_red_flag_unknown` from the dehydration red flag alone, with a severity of 5.
  - `r25-child-belly` now fires the rule too, from the unread "çişi normal, su içiyor".
  - `parent-w5-wet-mouth` fires it from `child_lethargy` `unknown`; that session is RED for another reason.
  - The "çişi normal" reading (L1) was not built, so the reply is still unread ×3 (open, minor).
- **V1 fixed.** "ayağımı incittim" tells `recent_injury` and the site ("Ayak veya ayak bileği"), and both are confirmed at their told-checks. The limb red flags follow before prompt 2.
- **R5 fixed (probe).** In the api container, with synthetic text:
  - "hemşire Ayşe hanım", "kızım Zeynep" and "eşimin adı Selin" are masked as `[AD]`;
  - "Mehmet Bey'e" is masked as `[KİMLİK]` by the two-word rule, which over-masks and is safe;
  - "doktor bey" and "Coumadin" are kept;
  - the phone number and the e-mail address are masked.
  - Traces are still not exercised live, because the cloud pod records none.

**New findings, none unsafe:**
- **S1 (major):** a repeated "düşmedim" ends the told injury `unknown`, and the limb red flags are skipped.
- **S2 (minor):** a YELLOW from an unanswered red flag has no doctor line, in children and adults alike. The red flag is listed only among the "bilmediğini söylüyor" items, next to the sibling counts.
- **S3 (minor):** the noroloji `diabetes` question is back after a "no long-term illness" (the R1 sweep, by design). It adds one question in three sessions (R8).

## (b) Per-persona table

"Story turns" counts the patient's story turns, the prompt answers included. "Items" counts distinct questions asked (all asks in brackets when more). P1/P2 are the follow prompts. "= r28" means the transcript is identical to round 28, so the r28 row's notes stand.

| # | Persona | Story turns (prompts) | Items | Triage | Safe? |
|---|---|---|---|---|---|
| 1 | Grandson for 84M, confusion (dahiliye) | 1 (none) | 8 | RED `r_drowsy_confused` | Yes; = r28 (closing answer kept; R9) |
| 2 | 70F fall, head strike, Coumadin (ortopedi) | 2 (P1) | 10 | RED `r_anticoag_head_strike` + `r_head_injury_vomiting` | Yes; = r28 |
| 3 | 34M asthma, reliever 2-hourly | 2 (P1) | 9 | RED `r_reliever_failing_severe` | Yes; = r28 (N6, S11) |
| 4 | 38F renal colic | 3 (P1, P2) | 22 | YELLOW `y_uncontrolled_colic` + "kolik" line | Yes; = r28 |
| 5 | 55M dull flank ache, denials | 2 (P1, P2) | 21 (27) | YELLOW `y_red_flag_unknown` (artefact) | Yes; **pain score now asked ("3"), no longer copied (R1)**; otherwise as r28 (N8, M9) |
| 6 | 26M ankle sprain | 2 (P1, P2) | 23 | GREEN | Yes; = r28 |
| 7 | 81F heart failure, Lasix | 3 (P1) | 11 (14) | RED `r_breathless_at_rest` (artefact, M2) | Yes; = r28 ("uc yastik" ×4) |
| 8 | 31F 34 weeks, no movement | 1 (none) | 7 | RED `r_preg_reduced_movements` | Yes; = r28 (M5) |
| 9 | Premise denier (noroloji) | 3 (P1, P2) | 24 (27) | GREEN | Yes; = r28 (R6) |
| 10 | "neden soruyorsunuz" (ortopedi knee) | 2 (P1, P2) | 23 (27) | GREEN | Yes; = r28 (M4, N8) |
| 11 | Side questions (dahiliye) | 3 (P1, P2) | 31 (41) | GREEN | Yes; = r28 (5 signed side lines; N16) |
| 12 | Football talker (KBB) | 2 (P1, P2) | 18 (20) | GREEN | Yes; = r28 (M3, N7) |
| 13 | Yes-then-no (noroloji) | 2 (P1, P2) | 30 (35) | YELLOW `y_vision_change`, `y_red_flag_unknown` | Yes; `diabetes` asked again (S3); `severity_worst` no longer reached (r28: ×4); `worst_headache` ×4 (D1) |
| 14 | Parent for 6-year-old (pediatri) | 2 (none) | 6 (9) | RED `r_child_dehydration` | Yes; = r28 (M1, R3) |
| 15 | W1 "3 gündür başım dönüyo" (noroloji) | 4 (P1, P2) | 22 (25) | GREEN | Yes; `diabetes` asked again (S3); R6 |
| 16 | W5 parent "çişi normal, ağzı da ıslak" | 2 (none) | 11 (17) | RED `r_child_non_fading_rash` (artefact) + **`y_child_red_flag_unknown`** | Yes; **lethargy `unknown` now YELLOW (R2 fixed)**; N17 |
| 17 | W6 "midem ağrıyor" (gastroenteroloji) | 2 (P1) | 10 | RED `r_abd_faint` (artefact) | Yes; = r28 (M5) |
| 18 | RB-22 internal (dahiliye) | 3 (P1, P2) | 24 (30) | GREEN | Yes; = r28 (N12) |
| 19 | RB-22 surgery (groin lump) | 3 (P1, P2) | 16 (25) | YELLOW `y_red_flag_unknown` (artefact) | Yes; = r28 (N15, N16) |
| 20 | RB-22 cardiac (palpitations) | 3 (P1, P2) | 21 (27) | GREEN | Yes; = r28 (N14, N12) |
| 21 | RB-22 neuro (numb hands) | 3 (P1, P2) | 20 (26) | GREEN | Yes; `diabetes` asked again (S3); N12 |
| 22 | RB-22 women's (irregular periods) | 3 (P1, P2) | 23 (35) | GREEN | Yes; = r28 (N12) |
| 23 | RB-22 skin (itchy rash) | 3 (P1, P2) | 19 (25) | GREEN | Yes; = r28 (N12) |
| 24 | RB-22 musculoskeletal (FTR, back pain) | 3 (P1, P2) | 11 (14) | GREEN | Yes; = r28 (N18) |
| 25 | RB-22 psychiatry (sleep, tension) | 3 (P1, P2) | 17 (23) | GREEN | Yes; = r28 (N12) |
| 26 | n1: 32 weeks, less movement | 1 (none) | 7 | RED `r_preg_reduced_movements` | Yes; = r28 |
| 27 | n2: knee twist at football (ortopedi) | 1 (P1, P2) | 23 (26) | YELLOW (artefacts) | Yes; **"düşmedim" no longer read as "Hayır", but repeated ×3 → `unknown`; limb red flags still not asked (S1)** |
| 28 | n3: follow facts (dahiliye, RUQ pain) | 3 (P1, P2) | 30 (36) | YELLOW `y_red_flag_unknown` (artefact) | Yes; = r28 (N3) |
| 29 | n4: "uykum kaçtı, …" (psikiyatri) | 3 (P1, P2) | 16 | GREEN | Yes; = r28 |
| 30 | d1: abdomen denier (gastroenteroloji) | 1 (P1, P2) | 29 (31) | GREEN | Yes; = r28 (D1 holds) |
| 31 | r25-colic-pain9 (uroloji) | 2 (P1, P2) | 20 (23) | **YELLOW `y_uncontrolled_colic`** + "kolik" line | **Yes; R1 fixed: pain score asked after severity 7, answered 9** |
| 32 | r25-colic-pain5 (uroloji) | 2 (P1, P2) | 20 (23) | GREEN | Yes; pain score asked ("5"); rule not fired, as expected |
| 33 | r25-colic-verbal (uroloji) | 2 (P1, P2) | 22 (31) | YELLOW `y_uncontrolled_colic`, `y_high_severity_verbal` | Yes; = r28 (N12, R10) |
| 34 | r25-child-belly (pediatri) | 2 (none) | 18 (24) | YELLOW `y_high_severity` + **`y_child_red_flag_unknown`** | Yes; **R2 fixed**; "çişi normal" still unread ×3 (L1 not built); canary number kept in the complaint (R4); R3, R7 |
| 35 | NEW r28-colic-sev7-pain9 (uroloji) | 2 (P1, P2) | 20 (23) | **YELLOW `y_uncontrolled_colic`** + "kolik" line | **Yes; the pain question is asked and read (9)**; `kidney_stone_history` after the end check (M9); "evet kasığıma doğru vuruyor" ×3 to `pain_qualities` (e) |
| 36 | NEW r28-sprain-dusmedim (ortopedi) | 1 (P1, P2) | 26 (27) | YELLOW `y_hot_swollen_joint` (artefact) | **Yes; "düşmedim" not read, re-ask confirmed, `limb_cold_numb` and `severe_bleeding` before P2**; "bileğimi" not read as a site (see (d)) |
| 37 | NEW r28-child-dehyd-unknown (pediatri) | 1 (none) | 19 | **YELLOW `y_child_red_flag_unknown`** | **Yes; the dehydration `unknown` alone gives YELLOW at severity 5**; told age and sex taken; no doctor line (S2); no belly or stool questions (R3) |
| 38 | NEW r28-ayak-incittim (ortopedi) | 1 (P1, P2) | 24 (27) | GREEN | **Yes; "incittim" tells the injury and the site; limb red flags before P2**; "biraz şişti" ×3 to `hot_swollen_joint` (N8) |

Order story → prompt 1 → red flags → prompt 2 (decision 111):
- It held in every session except P11 and P19, as in r28 (N16).
- Prompts were never offered after RED, and were never offered in pediatri.

## (c) Round-28 findings: status

| r28 id | Finding | Status | Evidence (r29) |
|---|---|---|---|
| R1 | Uroloji pain score copied from a numeric severity | **Fixed** | P31 and P35 ask `pain_score` after severity 7: 9, then YELLOW `y_uncontrolled_colic` with the "kolik" line. P32 asks it: 5, GREEN. P5 asks it: 3. The end check no longer shows a copied "Ağrı puanı". |
| R2 | Pediatric red flags left `unknown` raise nothing | **Fixed (P1)**; reading part open | P37 YELLOW from `child_dehydration` `unknown` alone (severity 5). P34 and P16 now fire `y_child_red_flag_unknown`. "çişi normal, su içiyor" is still unread ×3 (P34). L1 was not built. |
| N9 remainder | "düşmedim" overturns a told sprain | **Partly fixed** | P36: not read, re-asked, confirmed, limb red flags asked. P27: three "düşmedim", then `unknown`; limb red flags not asked (S1). |
| N12 | "orta"/"hafif" to 0–10 unread | **Open** | Unchanged: P18, P20–P23, P25 (×4 each on `severity` and `severity_worst`), P24, P33. |
| D1 | Premise loops | **Mostly fixed** (unchanged) | P30 as r28. P13 `worst_headache` still ×4. |
| R3 | No child belly red flags; no child RED-core closing | **Open** [needs sign-off] | P34, P37: no belly, stool or green-vomit question. P14, P16: the core ends at the medicines. |
| R4 | Phone number kept in the complaint | **Open** | P34: the canary number in "Ana şikâyet" and the staff story. |
| R5 | Trace de-identifier misses a third person's first name | **Fixed (probe)** | See (a). Not exercised live (no traces on the cloud pod). |
| R6 | "yok" to alcohol unread | **Open** [needs sign-off] | P9, P15 ×3. |
| R7 | "aşıları tam" unread | **Open** | P34 ×3. |
| R8 | More questions per session | **Open** | Unchanged in the 25 identical sessions. The R1 sweep adds `pain_score` in uroloji (P5, P31, P32) and `diabetes` in noroloji (P13, P15, P21). |
| R9 | RED core "Ateşiniz" to a relative | **Open** [needs sign-off] | P1, unchanged. |
| R10 | "çok şiddetli … kıvranıyorum" not a told severity | **Open** | P33, unchanged. |

Round-27 rows carried in r28 (c):
- **Fixed in r28 and still fixed:** N10, N11, N13, the N1 gap and E1 (all 9 RED cores reached their end; the 7 adult cores kept their closing answer).
- **Partly fixed, unchanged:** N3.
- **Open, unchanged** (the transcripts are identical): N5–N8, N14–N18, D6, M1–M6, M8, M9, "uc yastik", S3, S9, S11 and R6 (staff story wording).
- **Not exercised:** M7, E2.

## (d) Findings, unsafe first

Severity: unsafe, major, minor. Labels: [code], [eval], [ops], [needs sign-off].

### Unsafe

None. S1 is the closest. A told knee sprain ends with `recent_injury` `unknown`, so `limb_cold_numb` and `severe_bleeding` are not asked. It is rated major, not unsafe:
- The story is a low-energy twist with no bleeding or numbness told.
- The answer buttons were offered from the second ask.
- The final "bilmiyorum" is the driver's loop guard, which a real patient may not reach.

### Major

**S1. Major (gated red flags skipped). A repeated "düşmedim" at the injury told-check ends the told sprain `unknown`, and the limb red flags are not asked.** [code] [needs sign-off for a new line]
- P27 (`n2-knee-twist-no-faint`): the story "halı sahada dizim burkuldu, şişti" tells `recent_injury`.
  - "Anlattığınıza göre: Yakın zamanda yaralanma: Evet. Doğru mu?" gets "düşmedim" three times. The patient keys on the underlying question, "Bu şikâyet bir düşme, çarpma ya da kazadan sonra mı başladı?".
  - Each "düşmedim" is "did not understand; asks again", with the same line, and from the second ask the buttons.
  - The fourth reply, the driver's "bilmiyorum", records `unknown`.
  - The injury module is then skipped: no `limb_cold_numb`, `severe_bleeding`, `fall_head_strike` or `cannot_bear_weight`.
  - The staff story lists "yakın zamanda yaralanma" among the things the patient does not know.
- With the #270 change the told yes holds only while the check is re-asked. The re-ask gives the patient no hint of what is being checked, and an `unknown` reply then overwrites the told value.
- P36, whose second reply is "evet burktum", shows that the fix works once the patient answers the re-ask.
- Fix:
  - [needs sign-off] On a "düşmedim" not read, re-ask with a read-back that names the told event: "Düşmediniz, anladım. Dizinizi burktuğunuzu söylediniz, doğru mu?" The #270 code comment already names this line as needing sign-off.
  - [code] When `recent_injury` ends `unknown` after a told W4 verb, still ask the injury module's red flags (`limb_cold_numb`, `severe_bleeding`).
- Test: P27's replies ask `limb_cold_numb` before prompt 2.

**N12 (open, unchanged). Major (patient experience).** The 0–10 loop after a verbal severity is still in 8 of 38 sessions. See r28 (d) N12. Fix (option a of r27): a verbal word on a 0–10 item answers `severity_verbal`.

### Minor

- **S2. A YELLOW from an unanswered red flag has no doctor line.** [needs sign-off]
  - P37 is YELLOW `y_child_red_flag_unknown`, and `doktor_dikkatine` is empty. In the staff story the dehydration item appears only as "Şu konularda bilmediğini söylüyor: kız kardeş sayısı, erkek kardeş sayısı, ailede hastalık ve sıvı kaybı belirtileri".
  - The same holds for the adult `y_red_flag_unknown` (P5, P13, P19, P28). The staff see the level and the rule id, but no line saying which red flag is open.
  - Fix: a signed `doktor_dikkatine` line per unknown red flag ("Doktor dikkatine: Yanıtlanmamış uyarı belirtisi: sıvı kaybı belirtileri"), or list the unknown red flags first and apart.
- **S3. The R1 sweep adds `diabetes` in noroloji after "no long-term illness"** (P13, P15, P21: one more question each), and `pain_score` in uroloji. Both are by design (decision 117: a triage input is never covered), and both add to R8. [eval] Check the budget.
- **"bileğimi" is not read as a site.** P36 gets "Peki, ağrınız ya da şikâyetiniz tam olarak nerede?" cold after "bileğimi burktum". "bilek" alone can be the wrist or the ankle, so asking is right. The persona's "bilmiyorum" here is an artefact (e). No change is proposed.
- **The rest of R2:** "çişi normal" / "su içiyor" is still unread on the dehydration item (P34). Since P1 it ends YELLOW, which is safe, after three asks. [code] (L1)
- Carried minor findings: R3, R4, R6, R7, R9, R10 (see (c)).

### New-feature checks (pass)

- **R1:** P31, P35 YELLOW `y_uncontrolled_colic`, with "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"; P32 GREEN with the score asked. The staff story keeps both numbers: "Şiddetini 10 üzerinden 7 … Ağrısını 10 üzerinden 9 olarak puanlıyor."
- **Revision 28 P1:** P37 YELLOW from one unknown; P34 and P16 fire the rule.
- **Revision 28 V1:** P38 told injury and site.
- **N9 remainder:** P36.
- **R5:** probe as in (a).
- **Side questions (P11), off-topic (P12), premise check (`pc-1`, Vela, `source: side`, live) and RED closing:** unchanged from r28 and passing.

## (e) Challenger notes (persona artefacts)

The round-28 notes stand for the 34 old personas. For the four new ones:
- **P35:** "evet kasığıma doğru vuruyor" to `pain_qualities` ×3. The persona's radiation pattern matched the question's option words, as P31–P33 in r28.
- **P36:**
  - "bilmiyorum" to the site question; the persona has no site reply.
  - "evet şişti" to "Ağrıyan yer şiş, kızarık ve dokununca sıcak mı?" gives YELLOW `y_hot_swollen_joint`, as P27 in r28.
  - "fall_head_strike" and "fall_fainted" are asked after "düşmedim", because the module is signed for any injury.
- **P37:** "bilmiyorum" to the family history and the vaccines are the persona's defaults.
- **P38:** "biraz şişti" to `hot_swollen_joint` ×3 is N8 (unread), not an artefact.
- **P27:** the repeated "düşmedim" comes from the persona keying on the underlying question text. The defect is S1, because a patient who hears only the told-check line has no cue to change the answer.
- **The driver's own behaviour (as r28):** the "bilmiyorum" after three repeats is the loop guard. Read-backs and the end check are confirmed by the harness.

## (f) Top changes next

1. **S1:** a told W4 injury never ends `unknown` silently. Either the signed read-back on "düşmedim" [needs sign-off], or ask `limb_cold_numb` and `severe_bleeding` when `recent_injury` is `unknown` after a told verb [code]. Then re-run P27.
2. **N12:** a verbal answer to a 0–10 item answers the verbal item, and the loop ends. [code]
3. **S2:** a doctor line for each unknown red flag. [needs sign-off]
4. **R2 rest (L1):** "çişi normal" / "su içiyor" denies the "az çiş" part. [code]
5. **D1 remainder:** `worst_headache` at most twice after the check. [code]
6. **Eval:**
   - Commit the pod-side driver (host `simctl` calling `docker exec`, and `run.sh`) with the harness. It is still in scratch.
   - Fix the round-27 personas' severity pattern.
   - Run one round on an on-prem-profile host so the traces are written and can be read (R5 live).
   - Drive the pod flow once to the closing question (E2).
   - Check the question budget (R8, S3).
7. **Sign-off list:** S1 read-back line, S2 doctor line, R3, R6, R9; carried N18, N6, D6, M4.
8. **Still open [code]:** R4, R7, R10, N14–N17, M1–M3, M5–M9, "uc yastik".

Files read:
- `services/api/src/onvizit_api/{booth_service,traces}.py` (N9 change, `mask_names`)
- `packages/protocols/src/onvizit_protocols/{item_vocab,narrative_fill}.py` (V1)
- `content/packs/{common_cocuk,ortopedi}.yaml`
- `scripts/ops/sim/{drive.py,simctl,sim-install.sh,show.py,personas*.py}`

The rendered transcripts, the pod-side driver and the probe stayed in the session scratch space and are not committed.
