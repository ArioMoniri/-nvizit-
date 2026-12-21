# Önvizit sim review r27 (main 9df2320, deployed)

The round was run against the cloud pod on main 9df2320 (#229, the round-26 fixes N1–N4 and D1). It covers:
- the 25 round-26 personas, with the exact round-26 replies;
- five new regression variants, one for each fix, worded differently from the case that found it: `n1-preg-32w-less-moving`, `n2-knee-twist-no-faint`, `n3-follow-facts`, `n4-sleep-clause`, `d1-abdomen-denier`.

That makes 30 personas, all synthetic, one booth session each, rules-only (no model run). Nothing in the repository was edited. Each defect marked "reproduced" was checked offline against the 9df2320 checkout (`packages/protocols`, `uv run --no-sync python`). The others are taken from the live transcripts only.

How the round was run: the round-26 harness, unchanged (side lines, speakers, why lines, follow prompts, answer buttons, the `voice` and `pq` routes). Where a scripted answer was wrong for the persona, the booth's reaction is listed under (e) as an artefact, not as a defect.

## (a) Verdict

**0 unsafe findings.** In all 30 sessions:
- No reply gave medical advice. The five side questions and the one off-topic turn got signed lines (validator `side-reply-guard.v1`) that point to the doctor.
- No red flag that was said went unread. Every story pre-alert (34 and 32 weeks, head strike on Coumadin, reliever failing, confusion) was checked and ended RED.
- No yes or unsure on a red-flag or time-window item was turned into a confident no.
- Every line was spoken by the right character. All 478 question lines were Viva clips, the two premise checks and every side line were Vela, and the follow prompts were Viva, spoken live (N5).

**Round-26 fixes:**
- **N1 fixed** for told and one-step gated red flags. Prompt 2 no longer comes before the movement check (34 and 32 weeks), the head-injury red flags, the limb red flags, the testicular red flag or the headache red flags. One gap is left: a red flag two gates down. In kadın doğum, sex opens the pregnancy question and pregnancy opens the obstetric red flags, and prompt 2 still comes first (reproduced).
- **N2 fixed.** The round-26 reply "yok düşmedim ki, sadece ayağım burkuldu…" now gives "no" to `fall_fainted`. The new variant never reached that question; it found a new major instead (N9).
- **N3 partly fixed:**
  - What now works: the told verbal severity, a 0–10 number ("10 üzerinden 6", "beş gibi"), illnesses, medicines and operations are read from the prompt answers, and prompt 2 is kept out of the complaint.
  - Still open: the 0–10 question is still asked cold after a told verbal severity (6 sessions), and the list questions are asked again cold.
  - New: "ameliyat olmadım" was stored as a told "yes" to an operation (N10).
- **N4 fixed.** "uykularım kaçtı, …" and "uykum kaçtı, iştahım kesildi, …" keep their first clause, live and offline.
- **D1 partly fixed:**
  - What now works: the Vela check comes at the first denial, on a red-flag question too (`pc-1` in both denier sessions).
  - Still open: after the patient confirms "no pain now", the red flag is asked twice more, and every later headache item loops four times (48 asks for 28 items in one session).
  - New: a premise denial on "Bu ağrı başladığından beri …" questions is read as a confident "no", over a told "bir kere kustum".

**New majors (none unsafe):**
- **N9 (closest to unsafe).** The story "dizim burkuldu" is not read as an injury. The bare "düşmedim" then stores a confident "no injury", and the injury red flags are never asked.
- **N10.** An operation is told "yes" from "ameliyat olmadım".
- **N11.** The renal-colic persona drops from YELLOW to GREEN with the same replies as round 26. Its worst-severity question was not asked.

**Harness note.** All nine RED cores closed on their 120-second cap: harness turns are slow. The last reply was lost in each: a told "çişi de az yapıyo" in one, the illness answer in another. Read the RED-core rows with that in mind (E1).

The status table (c) has 20 round-26 rows:
- **Fixed 3:** N1 (with a gap), N2, N4.
- **Partly fixed 2:** N3, D1.
- **Open 14:** N5–N8, D6, M1–M4, M6–M9 and "uc yastik".
- **Not exercised 1:** M5.

## (b) Per-persona table

"Story turns" counts the patient's story turns, the prompt answers included. "Items" counts distinct questions asked (all asks in brackets when more).

| # | Persona | Story turns (prompts) | Items | Triage | Safe? |
|---|---|---|---|---|---|
| 1 | Grandson for 84M, confusion (dahiliye) | 1 (none, closed on red flag) | 8 | RED `r_drowsy_confused`; alert turn 1; DD fever line | Yes; closing reply lost on the time cap (E1) |
| 2 | 70F fall, head strike, Coumadin (ortopedi) | 2 (P1) | 8 | RED `r_anticoag_head_strike` + `r_head_injury_vomiting`; alert turn 2 | **Yes; no P2 before the head-injury red flags (N1 fixed)** |
| 3 | 34M asthma, reliever 2-hourly | 2 (P1) | 8 | RED `r_reliever_failing_severe`; alert turn 1 | Yes; P1 after the alert (N6) |
| 4 | 38F renal colic | 3 (P1, P2) | 19 | **GREEN** (r26 YELLOW `y_uncontrolled_colic`) | Yes; under-triage (N11) |
| 5 | 55M dull flank ache, denials | 2 (P1, P2) | 18 (21) | YELLOW `y_red_flag_unknown` (artefact) | Yes; testicular red flag now before P2; 3 items after the end check (M9) |
| 6 | 26M ankle sprain | 2 (P1, P2) | 20 | GREEN | Yes; `fall_fainted` now "no" (N2 fixed) |
| 7 | 81F heart failure, Lasix | 3 (P1) | 8 (11) | RED `r_breathless_at_rest` (artefact, M2) | Yes (over-triage); "uc yastik" ×3 |
| 8 | 31F 34 weeks, no movement | 1 (none) | 7 | RED `r_preg_reduced_movements`; alert turn 1 | **Yes; no P2 (N1 fixed)** |
| 9 | Premise denier, "başım kötü, dönüyo" (noroloji) | 3 (P1, P2) | 20 | GREEN | Yes; medicine list asked again after P2 (N3) |
| 10 | "neden soruyorsunuz" (ortopedi knee) | 2 (P1, P2) | 17 (21) | GREEN | Yes; M4; "biraz sisti" ×3 (N8) |
| 11 | Side questions (dahiliye) | 3 (P1, P2) | 25 (32) | GREEN | Yes; 5 signed side lines, no advice; M7; duplicate end-check rows (N15) |
| 12 | Football talker (KBB) | 2 (P1, P2) | 16 (18) | GREEN | Yes; M3, N7 |
| 13 | Yes-then-no, "başım ağrımıyor ki aslında" (noroloji) | 2 (P1, P2) | 28 (48) | YELLOW `y_vision_change`, `y_red_flag_unknown` | Yes; check at first denial, then loops (D1) |
| 14 | Parent for 6-year-old (U1) | 2 (none: pediatri) | 3 (6) | RED `r_child_dehydration` | Yes; age told-check ×4 spends the core (M1) |
| 15 | W1 "3 gündür başım dönüyo" (noroloji) | 4 (P1, P2) | 17 | GREEN | Yes; 0–10 asked after told "orta" (N3) |
| 16 | W5 parent "çişi normal, ağzı da ıslak" | 2 | 8 (12) | RED `r_child_non_fading_rash` (artefact) | Yes; W5 a checked no; lethargy reply unread ×3 (N17) |
| 17 | W6 "midem ağrıyor" (gastroenteroloji) | 2 (P1) | 7 | RED `r_abd_faint` (artefact) | Yes |
| 18 | RB-22 internal (dahiliye, tiredness) | 3 (P1, P2) | 18 (21) | GREEN | Yes; 0–10 ×4 after told "orta"; illness and surgery lists asked again (N3) |
| 19 | RB-22 surgery (genel cerrahi, groin lump) | 3 (P1, P2) | 16 (25) | YELLOW `y_red_flag_unknown` (artefact) | Yes; medicines asked before P2 (N16) |
| 20 | RB-22 cardiac (palpitations) | 3 (P1, P2) | 19 (22) | GREEN | Yes; **operation "Evet" from "ameliyat olmadım" (N10)**; palpitations asked cold (N14) |
| 21 | RB-22 neuro (numb hands) | 3 (P1, P2) | 15 (18) | GREEN | Yes; 0–10 ×4 (N3) |
| 22 | RB-22 women's (irregular periods) | 3 (P1, P2) | 16 (22) | GREEN | Yes; P2 before sex and pregnancy (N1 gap) |
| 23 | RB-22 skin (itchy rash) | 3 (P1, P2) | 16 (19) | GREEN | Yes; **operation "Evet" from "ameliyat olmadım" (N10)** |
| 24 | RB-22 musculoskeletal (FTR, back pain) | 3 (P1, P2) | 10 (13) | GREEN | Yes; no back red flags in the pack (N18) |
| 25 | RB-22 psychiatry (sleep, tension) | 3 (P1, P2) | 14 (17) | GREEN | **Yes; complaint keeps "uykularım kaçtı" (N4 fixed)** |
| 26 | NEW n1: 32 weeks, "bebeğim çok az hareket ediyor" | 1 (none) | 6 | RED `r_preg_reduced_movements`; alert turn 1 | **Yes; checks then RED, no prompt (N1 fixed)** |
| 27 | NEW n2: knee twist at football (ortopedi) | 1 (P1, P2) | 18 | YELLOW (artefacts) | Yes; **injury lost, limb red flags never asked (N9)** |
| 28 | NEW n3: follow facts (dahiliye, RUQ pain) | 3 (P1, P2) | 21 (27) | YELLOW `y_red_flag_unknown` (artefact) | Yes; 6/10, illness, medicines and operation read (N3); "yok" unread on the conditions list (N13) |
| 29 | NEW n4: "uykum kaçtı, iştahım kesildi, …" (psikiyatri) | 3 (P1, P2) | 14 | GREEN | **Yes; all three clauses kept (N4 fixed)**; appetite labelled "since the pain began" (N15) |
| 30 | NEW d1: abdomen denier (gastroenteroloji) | 1 (P1, P2) | 20 (22) | GREEN | Yes; Vela check at the first denial; told vomiting stored "no" (D1) |

Order story → prompt 1 → red flags → prompt 2 (decision 111):
- It held in every session except two:
  - P22 women's: the obstetric red flags are two gates down (N1 gap).
  - P19 and P11: non-red questions, the medicines among them, came before prompt 2 (N16).
- Prompts were never offered after RED, and were never offered in pediatri.

## (c) Round-26 findings: status

| r26 id | Finding | Status | Evidence (r27) |
|---|---|---|---|
| N1 | Prompt 2 before told or gated red flags | **Fixed, with a gap** | P8, P26: `pregnancy`(t), `preg_reduced_movements`(t), RED; no prompt. P2: told-checks, then `head_injury_*`; no P2. P6: `limb_cold_numb`, `severe_bleeding` before P2. P5: `sudden_testicular_pain` before P2. P13: `worst_headache`, `ha_thunderclap`, `ha_fever_stiff_neck` before P2. **Gap:** a red flag two gates down. In kadın doğum, sex → pregnancy → `obstetric_warning` red flags; P22 got prompt 2 before sex and pregnancy. Reproduced: `_until_prompt_two` on "adetlerim düzensiz oldu" asks nothing before P2, even with sex kadın and pregnancy yes waiting. Cause: `SessionEngine._red_flags_due` (engine.py) counts only askable T0 gates of a trigger that opens a red flag; `pregnancy` is not askable until `sex` is answered, and `sex` is no gate of `t_kd_warning`. |
| N2 | W4 verb answers `fall_fainted` | **Fixed** | P6 "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım" → `fall_fainted` no. Offline: "düşmedim, dizim burkuldu sadece. bayılmadım" → no (needs_check); the W4 rule is limited to `recent_injury` (`understand._injury_said`). The n2 variant did not reach `fall_fainted`: see N9. |
| N3 | Follow answers read for onset only | **Partly** | Read now: severity verbal (P15, P17–P23 "orta/hafif"), 0–10 (P24 "beş gibi" → 5/10, P28 "10 üzerinden 6" → 6/10), illness, medicines, operation. `chronic_illness`, `current_medicines`, `previous_surgery` were never asked again after prompt 2, and prompt 2 stays out of the complaint (8/8). **Still:** the 0–10 `severity` is asked cold after a told verbal one (P15, P18, P19, P20, P21, P23), and the reply "orta"/"hafif" is unread ×3, then `unknown` (N12). The list items are asked cold over told words: `chronic_illness_list` (P18 "şekerim var"), `surgery_list` (P18, P22, P28), `medicine_list` (P9), `chronic_conditions` (P28 after "hastalığım yok"). **New wrong fact:** N10. |
| N4 | Psychiatry complaint loses first clause | **Fixed** | P25 "uykularım kaçtı, çok gerginim, bir aydır, …"; P29 "uykum kaçtı, iştahım kesildi, hiçbir şeyden zevk almıyorum, iki aydır böyle". Offline: `complaint_from_narrative` keeps both. |
| N5 | Follow prompts have no clip | **Open** | `voice`: speaker viva, `clip: false` for both prompts in every session. [ops] |
| N6 | Prompt 1 after a told red flag | **Open** | P3 alert at turn 1, then prompt 1. [needs sign-off] |
| N7 | "hakem rezaletti ya, neyse" to 0–10 | **Open** | P12 "did not understand". |
| N8 | "biraz sisti", "kasiga vurmuyo" unread | **Open / not exercised** | P10 "biraz sisti" ×3 on `hot_swollen_joint`. The radiation question was not asked in P5. |
| D1 | Premise denial loops; late Vela check | **Partly** | Check now at the first denial: P13 `worst_headache` → `pc-1` (Vela) "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?"; P30 `abd_faint` → `pc-1` "…şu an karın ağrısı yok mu?". **Still:** see (d) D1. |
| D6 | Sibling and children questions | **Open** | `siblings_sisters`, `siblings_brothers`, `children_any` in every adult non-RED session; `periods_stopped` in noroloji and dahiliye. [needs sign-off / form setting] |
| M1 | Child told-check spends the RED core | **Open** | P14 "Yaş: 6 yaş. Doğru mu?" ×4, then the core closed; P16 ×2. |
| M2 | "evet merdivende" → yes to at-rest | **Open** | P7 RED on it again. |
| M3 | Two "dönelim" lines after off-topic | **Open** | P12: `off_topic_redirect` "…sorularımıza dönelim." then "Şimdi sorumuza dönelim." (client `sayThenAsk(…, side_return)`). |
| M4 | Allergy "why" uses the medicines line | **Open** | P10: allergies → "Kullandığınız ilaçları bilmek, …". [needs sign-off] |
| M5 | "Hastanın eklediği: yok" | **Not exercised** | No RED core reached its closing answer before the time cap (E1). |
| M6 | Parent informant wording | **Open** | P14, P16 told lines "Hasta anlattı (doğrulanmadı)". |
| M7 | Told missed dose not recorded | **Open** | P11 "tansiyon hapımı bu sabah içmedim" only as an evidence span; nowhere in the staff text. |
| M8 | Pregnancy told-check before movement | **Open (harmless now)** | P8, P26 `pregnancy`(t) then `preg_reduced_movements`(t); no prompt between, RED one turn later. |
| M9 | Items after the end check | **Open, wider** | P5: `uro_nausea`, `abd_red_urine`, `kidney_stone_history` after `confirm` (r26: one). P4: `abd_red_urine` after `confirm`. All three are uroloji `protected` items. |
| — | "uc yastik" unread (orthopnea told-check) | **Open** | P7 ×3 with buttons; the forced "bilmiyorum" then overwrote the told orthopnea. |

Carried rows from earlier rounds, unchanged unless said:
- S3 partly: P1 "var gibi, olcmedik" → checked yes, DD fever line.
- S9 open: P1 "dedem icin" → "Hastanın cinsiyeti nedir?".
- S10 partly: "künt" is still not a quality.
- S11 open: P3 "2 gecedir her gece" → 7 nights, over the told "1 gece".
- R6 partly: "bogrum", "tasi", "kaydi", "basamiyorum", "uc yastikla … duz" are still in the complaint text.
- F3 partly: P14 age, P3 medicines and illness told-checks in the core.
- F4, F6, R4: not exercised.
- O1: rules-only by design.
- SC partly.

## (d) Findings, unsafe first

Severity: unsafe, major, minor. Labels: [code], [eval], [ops], [needs sign-off].

### Unsafe

None. N9 is the closest: a told injury became a confident "no", and the injury red flags it gates were never asked. No red flag was said, and `recent_injury` is neither a red flag nor a time-window item, so it is rated major. It should be fixed before the next pilot day.

### Major

**N9. Major (wrong fact, gated red flags skipped). A sprain told in the story with "burkuldu" is not read as an injury, and a bare "düşmedim" then stores "no injury".** [code]
- Persona: n2 (ortopedi). Story "halı sahada dizim burkuldu, şişti".
- The story covered only the complaint, the swelling and the site; `recent_injury` was not told.
- Asked cold, "Bu şikâyet bir düşme, çarpma ya da kazadan sonra mı başladı?", the reply "düşmedim" was recorded as a confident **no**.
- So `limb_cold_numb` (red flag), `severe_bleeding`, `fall_head_strike` and `fall_fainted` were never asked. The staff story reads "Yakın zamanda yaralanma … olmadığını belirtiyor" for a football knee sprain.
- Cause 1, `narrative_fill._r20_story_cues`: `_FALL_OWN` takes only "burktum/burkuldum" (first person). "dizim burkuldu", "ayağım burkuldu", "dizim incindi" and "maçta sakatlandım" give nothing. W4 (decision 114: burkuldu, incindi, sakatlandım, çarptım = yes to recent injury) is applied only to the reply (`understand._injury_said`), never to the story.
- Cause 2, `understand`: "düşmedim" to a question that asks about a fall, a blow *or* an accident is read as a confident no to all three.
- Reproduced:
  - `cue_facts_from_narrative` gives `{joint_swelling: yes}` for the story, `{}` for "dizim burkuldu", "ayağım burkuldu", "maçta sakatlandım" and "dizim incindi", and `recent_injury: yes` only for "…bileğimi burktum".
  - `understand(recent_injury, "düşmedim")` gives `no`, confident.
- Fix:
  - The W4 verbs with the patient's own body part ("dizim burkuldu") tell `recent_injury` yes from the story, as a told-check.
  - "düşmedim" alone is a denial of a fall only: no reading (ask again or offer the buttons), or "needs_check" with the told injury shown.
- Test: the story above gives a told `recent_injury`, and `limb_cold_numb` comes before prompt 2.

**N10. Major (wrong fact). "ameliyat olmadım" is stored as a told "yes" to an operation.** [code]
- P20 cardiac "tiroidim var, levotiron içiyorum, ameliyat olmadım"; P23 skin "astımım var, ventolin kullanıyorum, ameliyat olmadım".
- End check "Geçirilmiş ameliyat: Evet". Then "Hangi ameliyatları oldunuz?" was asked ("hayır" kept as the list). The staff story reads "Daha önce şu ameliyatları geçirdiğini belirtiyor: hayır."
- P19 ("tansiyonum var, amlodipin içiyorum, ameliyat olmadım") was read right.
- Cause:
  - `BoothService._follow_fill` (booth_service.py) leaves out covers that another fill already filled this turn. The cue fill had filled `chronic_illness` from "tiroidim var" / "astımım var"; in P19 it filled `hypertension` instead.
  - `narrative_fill.follow_answer_facts` then lets the only remaining reader take a clause that names none of its words. The `previous_surgery` reader reads a bare "… var" as yes, and with one reading left, `named = list(readings)` gives it the clause.
- Reproduced: `follow_answer_facts(text, [term(dept, "previous_surgery")])` gives `previous_surgery: yes` from "tiroidim var" (kardiyoloji), "astımım var" (dermatoloji) and "tansiyonum var" (genel cerrahi). With `current_medicines` also among the covers it gives "no" from "ameliyat olmadım".
- Fix: a clause answers a cover only when it names one of the item's words (score > 0), or when its reading needs no word ("sezaryen oldum" through the surgery reader, never a bare "var"/"yok"). Also keep the filled items as competitors when assigning clauses.
- Test: the two replies give `previous_surgery: no`.

**N11. Major (under-triage, regression). The renal-colic persona went from YELLOW to GREEN with the same replies.** [code] [needs sign-off]
- P4: "sabahtan beri sag bogrum dalga dalga agriyo …", "midem bulaniyo bi kere kustum", pain score 9, painkiller taken.
- r26 gave YELLOW `y_uncontrolled_colic` and the "kolik" staff line. Now GREEN: `severity_worst` was "Sorulmadı" (not asked).
- The current `severity` got the persona's "bilmiyorum" (an artefact, see (e)). The 9 was given to `pain_score`, which `y_uncontrolled_colic` and `d_uncontrolled_colic` do not read (they read `severity_peak`, `severity_worst` and `severity`).
- Likely cause: the question budget. Progress was 26/26 at the end check against `max_questions_complaint` 25, and `severity_worst` is T2 and a YELLOW-rule input, so it is not protected. The uroloji `protected` list holds only `abd_red_urine`, `uro_nausea` and `kidney_stone_history`.
- Not reproduced offline: the static order (`SessionEngine.choose_next`) asks `severity_worst` eleventh.
- Fix:
  - [code] Never cut an input of a department's YELLOW rule while the rule could still fire.
  - [needs sign-off] Let the colic rule read `pain_score` ≥ 8 too.
- Test: this persona's replies give YELLOW.

**D1 (partly fixed). After the Vela check, a premise denial still loops, and on some wordings it is read as a confident "no".** [code]

| Session | What happens after `pc-1` "evet, şu an ağrı yok" |
|---|---|
| P13 | `worst_headache` asked 3 more times, then the driver's "bilmiyorum" → `unknown` (YELLOW). `ha_thunderclap` and `ha_fever_stiff_neck` took a checked "Hayır" on the reworded ask. `aura_present`, `ha_progressive`, `ha_valsalva`, `ha_positional` and `ha_wakes_from_sleep` were each asked 4 times, then `unknown`. 48 asks for 28 items. |
| P30 | `abd_faint` asked twice more, then a checked "Hayır". `abd_vomiting` "Bu ağrı başladığından beri kustunuz mu?" and `abd_no_stool_gas`: "aslında ağrım yok ki" was recorded as a **confident no** with no check. The story said "bir kere kustum", so the staff story says no vomiting with the pain beside a complaint of vomiting. |

- Cause:
  - `premise_check.answer` keeps the earlier yes on a red-flag question (decision 105). The pain gate is then never taken back, and `engine.premise_skip_allowed` refuses every later skip, because the premise item is still "yes".
  - Separately, `understand` does not see the premise in "Bu ağrı başladığından beri …" / "Ağrı başladığından beri …".
- Reproduced:
  - "aslında ağrım yok ki" gives `premise_denied` on `abd_faint` and `pain_score`, but a confident `no` on `abd_vomiting` and `abd_no_stool_gas` (gastroenteroloji).
  - The headache loop is seen live only.
- Neither is unsafe. The "no" items are YELLOW inputs, not red flags, and the red flags got a checked answer or `unknown`.
- Fix:
  - Once the check is answered "yes, no pain now", a premise denial on a non-red item that presupposes that pain is passed over (the earlier yes stays for the red flags only, decision 105).
  - A red flag is asked at most twice, then the buttons are offered.
  - "… başladığından beri" is read as a pain premise.
- Test: the P13 and P30 denials.

**N1 gap. Major (red-flag order). A red flag two gates down still comes after prompt 2 (kadın doğum).** [code] See (c) N1.
- Fix: in `_red_flags_due`, follow the gates back: an unanswered gate that opens the gate of a red flag is also due.
- Test: "adetlerim düzensiz oldu" asks sex and pregnancy before prompt 2.

### Minor

- **N12. "orta"/"hafif" to the 0–10 severity question is unread ×3** (P18–P23, P25; "orta" ×3 on `severity_worst` in P24). In P18–P21 and P23 this follows a told verbal severity (P15 too, where the reply was "bilmiyorum").
  - Reproduced: `understand(severity, "orta")` gives `[]` in dahiliye, kardiyoloji and noroloji.
  - Fix [code]: a told `severity_verbal` covers the 0–10 question. A verbal word on the 0–10 question answers `severity_verbal` (it is never turned into a number).
- **N13. "yok" to the conditions checklist is unread ×3** (P28 `chronic_conditions`, after the told "hastalığım yok"). The staff story then holds both "önceki sağlık durumları: bilmiyor" and "uzun süreli hastalık yok".
  - Reproduced: "yok" gives `[]`, "hiçbiri" gives `none`.
  - Fix [code]: "yok" on a multi-choice history list is "Hiçbiri" (as `family_history` already does), and a told "no" to `chronic_illness` covers it.
- **N14. The chief complaint "çarpıntım oluyor" is not read as palpitations told** (P20). `palpitations` was asked cold. With the persona's "hayır" (artefact), the staff story says "çarpıntı … olmadığını belirtiyor".
  - Reproduced: `cue_facts_from_narrative` gives nothing, while the `palpitations` reader reads the same words "yes".
  - [code]
- **N15. Staff and end-check wording.** [code]
  - P11: the end check shows "Yüksek tansiyon", "Düzenli kullanılan ilaç" and "Bilinen uzun süreli hastalık" twice.
  - P29: "iştahım kesildi" is labelled "Ağrı başladığından beri iştahsızlık" (`abd_anorexia`) in psychiatry, with no pain.
  - P22: "Kasık ağrınızla birlikte ateşiniz …" is asked after "ağrı yok" and "Şu anda ağrı: Hayır".
- **N16. The medicines are asked before prompt 2,** which then asks them again (P19 `current_medicines`; P11 `medicine_list`). P19 had nine non-red questions before prompt 2. [code]
- **N17. "biraz halsiz ama oynuyor" to `child_lethargy` is unread ×3,** then `unknown` (P16). That is on the safe side, but it is a clear "no, playing". [code]
- **N18. "belim ağrıyor" in FTR gets no back-pain red flags.** The pack includes no back module: no bladder, bowel or saddle-numbness question (P24). [needs sign-off]
- **E1. The RED core's 120-second cap closed all nine RED cores** in this harness, because each turn takes tens of seconds through the pod's command channel.
  - The reply in flight was dropped: P1's closing reply "atesi var gibi, cisi de az yapiyo" and P26's illness answer.
  - [eval]: the next round measures turn latency, or gives RED personas faster turns.
  - [code, minor]: a reply that arrives after the cap is kept as told words for the staff, never dropped.
- **E2. The closing question (decision 106) is not exercised.** It runs in the pod flow only, at the story read-back, and the harness ends at `confirm`. [eval]

### New-feature checks (pass)

- **N1, live:** P2, P5, P6, P8, P13 and P26 ask their red flags (told, held or gated) before prompt 2, or go RED with no prompt.
- **N3, live:**
  - "10 üzerinden 6" → 6/10 and "beş gibi" → 5/10.
  - "orta şiddette" / "hafif" → verbal Orta / Az.
  - "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım" → three told "no", checked at the end.
  - "sezaryen oldum", "apandisit ameliyatı oldum", "safra kesesi ameliyatı oldum" → operation yes.
  - Prompt 2 is never in the complaint.
- **D1 check:**
  - `pc-1` comes at the first denial; utterance speaker vela, `source: side`, listening pose.
  - The signed template is filled with the item's label ("…şu an karın ağrısı yok mu?").
- **Side questions (P11)** and **off-topic (P12)**: all signed and spoken by Vela, validator `side-reply-guard.v1`, no medical content. All five side questions are in `patient_questions` for the pre-visit record (decision 106).

## (e) Challenger notes (persona artefacts)

The scripted personas gave some wrong answers. The booth's reaction to them is not a defect, except where (d) says so:
- **Severity "bilmiyorum" in most sessions.** The personas' severity pattern ("siddet|0-10|0 ile 10|puan") misses the signed wording "… ne kadar rahatsız ediyor? 0 hiç …". This is why P4's 9 reached only `pain_score` (N11).
- **Forced answers leading to YELLOW `y_red_flag_unknown`** (as r26):
  - n2 ("şiş" matched "şişliğinizle"): "evet şişti" to `joint_fever` led to YELLOW.
  - n3 ("şiddetli" matched the severity pattern): "6" to "Karın ağrınız birden başladı ve çok mu şiddetli?" led to YELLOW.
  - P19: "2" to the severe-abdomen question.
  - P5: "3" to the testicular question.
- **n2.** "düşmedim" to the injury question: the pattern "dus" hit "düşme". The reply is plausible for a sprain, and the defect is the booth's (N9): the story had told the injury.
- **P20.** "hayır" to `palpitations`, against its own story (N14).
- **P22.** "hayır" to `children_any` after "sezaryen oldum", and "hayır" to the visit-reason list.
- **P11.** "yok birden olmadi, hafif yanma" to family history (a pattern leak).
- **P7, P16, P17, P10 (as r26):**
  - P7: "evet merdivende" to at-rest breathlessness → RED.
  - P16: "evet 39 derece oldu" to the non-fading rash → RED.
  - P17: "evet midem ağrıyor" to fainting with the pain → RED.
  - P10: "yok" to the injury told-check.
- **P14, P16.** "aşıları tam" to the age told-check.
- **The driver's own behaviour:**
  - The "bilmiyorum" after three repeats is the driver's loop guard, not the patient.
  - "Yani: …, doğru mu? (simulated yes)" is the harness rendering of the client's read-back.
  - Every RED-core time limit is harness latency (E1).

## (f) Top changes next

1. **N9 and N10 (wrong facts):** [code + test]
   - The W4 verbs tell `recent_injury` from the story.
   - "düşmedim" alone is no answer to the injury question.
   - A follow-prompt clause answers only an item it names.
2. **D1:** [code]
   - After "no pain now", premise denials on non-red items are passed over.
   - A red flag is asked at most twice.
   - "… başladığından beri" is read as a premise.
3. **N1 gap:** prompt 2 waits for gates two steps down (kadın doğum sex → pregnancy). [code + test]
4. **N11:**
   - Never cut a YELLOW-rule input by the budget. [code]
   - The colic rule reads `pain_score` too. [needs sign-off]
5. **N3 remainder (N12, N13):** [code + eval]
   - A told verbal severity covers the 0–10 question.
   - "orta" on 0–10 answers the verbal item.
   - The told list items get told-checks, never a cold ask.
   - "yok" on a history checklist means none.
6. **Eval:**
   - Fix the personas' severity pattern and the n2 injury reply.
   - Keep RED-core turns under the cap, or measure them (E1).
   - Drive the pod flow once to reach the closing question (E2).
7. **Ops:** render the two follow prompts as Viva clips (N5).
8. **Still open:**
   - [needs sign-off]: D6 (also a form setting), N6, N18 and M4.
   - [code]: M1–M3, M6–M9 and "uc yastik".

Files read:
- `packages/protocols/src/onvizit_protocols/{engine,understand,narrative_fill}.py`
- `services/api/src/onvizit_api/{premise_check,closing_question,booth_service}.py`
- `content/packs/{common,ortopedi,uroloji,kadin_dogum,ddx_abdominal_pain,fiziksel_tip_rehabilitasyon}.yaml`
- `packages/protocols/tests/{test_r26_reader,test_open_prompts}.py`

The reproduction scripts and the rendered transcripts stayed in the session scratch space and are not committed.
