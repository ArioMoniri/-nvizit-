# C-FLOW kit 3f.2: question-flow audit and muayene form coverage

Branch `claude/flow-form-3f2-8392e5`: kit-3f1 `4af5bde8`, with C-REV #488 merged and the C-FLOW commits on top.
Generated with `scripts/flow_audit.py`. Each department gets one typical adult patient: the story is a chief
complaint only; pain present; onset "a few days", then 3 days; severity 6; pain score 6; every red flag
"no"; other yes/no "no"; lists "none". The baseline ("before") is `git archive 9a58f4e9` (kit-3f1 + #488).
Item and field ids only; no patient data.

## The pattern asked for

complaint → onset/duration → character/severity → associated symptoms and red flags (red first, as the
engine requires) → history (illness, medicines, allergies) → department specifics → closing.

## What the audit found (before: kit-3f1 + #488)

1. **History split in two, in every adult department.** The order was tier first, so the T0 history items
   (age, sex, pregnancy, allergies, current medicines) came right after onset and severity, *before* the
   complaint's own questions and the pain block. The rest of the history (chronic illness, diabetes,
   hypertension, surgery, periods) came back after them. In the live kardiyoloji visit that was Q4–8, then
   again from Q16 and Q21.
2. **Severity asked three times** in 25 of 26 departments: `severity` (now, 0–10), `severity_worst` (worst,
   0–10; a T2 module that opens whenever `severity_peak` was not told) and `pain_score` (pain, 0–10). This
   is the "severity 3×" seen live. pediatri asks it once.
3. **Onset split:** the history block separated `onset` from the onset number. With #488, at most one onset
   number is asked (no "1–8 weeks" after "2 days"); confirmed in all packs.
4. **No repeats:** no replay asked an item twice. #488 also removed the stacked preamble (booth side).
5. **Left as is (signed or pre-existing):**
   - pediatri asks its child-history items (chronic illness, surgery) after the `order_last` siblings block.
   - In ortopedi, `hot_swollen_joint` (a RED-rule input that a late answer opens) is asked at the same place
     as at baseline.
   - The signed precedence `pain_score → pain_frequency → pain_sites` keeps the pain block in one piece.

## Fix (ordering and one optional skip; no wording, rule, threshold, tier or red-flag change)

- **Safety band first, unchanged.** Red flags, the "Önemli belirtiler" section (#488), RED-rule inputs and
  the gates in front of them keep exactly their old order (`test_no_red_flag_moves_later`). A gate that an
  answer opens (e.g. `pain_sites` after "ağrı var") is asked as soon as it opens.
- **Then one pattern** for the required (T0/T1) questions:
  - the complaint: onset, then the onset number right after it, then severity, the complaint's own
    questions, and the pain block (its T2 items included, by the signed precedence);
  - then the department's questions;
  - then history, medicines and allergies.

  T0 items are still asked (never cut); they now wait for their phase.
- **Optional (T2) questions keep their old relative order** after the required ones and before the
  `order_last` history block. The question budget therefore keeps the same optional questions. An earlier
  variant moved them into the pattern, and the independent verifier showed that cut e.g. kadin_dogum's
  `gravida`; that variant was reverted.
- **No third severity scale:** once `pain_score` is answered, `severity_worst` is skipped. It is still asked
  wherever a rule of the pack reads it: uroloji's protection `p_uro_colic_nausea` and its staff line
  `d_uncontrolled_colic` (verifier finding). Its budget slot goes to the next optional question.
- **STT «Uyuyor»/«Yokla»** (heard for "yoo"/"yok la"):
  - On all 354 red items the reader already reads nothing for them (never yes, never no).
  - The booth asks again with no cap, and a red flag can't be skipped.
  - New: on a red flag or a yes/no RED-rule input the API also skips the model lane for that whole reply,
    so the inference service's guard is no longer the only one.

### Questions asked, before → after (typical patient)

Against the baseline, no question is lost except `severity_worst` (kept in uroloji). There are no
triage/red differences, and the set and order of red flags asked is identical. The verifier's 78 replays
(3 patients × 26 departments) agree, and in ortopedi a red is now reached after 2 questions instead of 9.

| dept | count | no longer asked | now asked |
|---|---|---|---|
| beyin_cerrahisi | 25 → 24 | severity_worst | – |
| dahiliye | 29 → 29 | severity_worst | diabetes_treatment |
| dermatoloji | 28 → 29 | severity_worst | pain_frequency, pain_qualities |
| dis_hekimligi | 24 → 23 | severity_worst | – |
| endokrinoloji | 28 → 28 | severity_worst | high_cholesterol |
| enfeksiyon_hastaliklari | 24 → 23 | severity_worst | – |
| fiziksel_tip_rehabilitasyon | 25 → 25 | severity_worst | high_cholesterol |
| gastroenteroloji | 27 → 26 | severity_worst | – |
| genel | 25 → 25 | severity_worst | high_cholesterol |
| genel_cerrahi | 28 → 28 | severity_worst | periods_regular |
| gogus_hastaliklari | 28 → 29 | severity_worst | pain_frequency, pain_qualities |
| goz_hastaliklari | 28 → 27 | severity_worst | – |
| hematoloji | 29 → 29 | severity_worst | high_cholesterol |
| kadin_dogum | 30 → 30 | severity_worst | parite |
| kalp_damar_cerrahisi | 27 → 26 | severity_worst | – |
| kardiyoloji | 29 → 29 | severity_worst | orthopnea |
| kulak_burun_bogaz | 28 → 27 | severity_worst | – |
| nefroloji | 28 → 28 | severity_worst | high_cholesterol |
| noroloji | 29 → 29 | severity_worst | pain_qualities |
| ortopedi | 30 → 30 | severity_worst | pain_frequency |
| pediatri | 28 → 28 | – | – |
| plastik_cerrahi | 25 → 25 | severity_worst | high_cholesterol |
| psikiyatri | 28 → 28 | severity_worst | high_cholesterol |
| romatoloji | 25 → 25 | severity_worst | high_cholesterol |
| tibbi_onkoloji | 26 → 25 | severity_worst | – |
| uroloji | 26 → 26 | – | – |

## Muayene form coverage (general map `muayene-2`; department maps live on the pod, none in the repo)

Legend:
- ✓ = filled in the typical replay
- story = from the told story
- `onset+X` = count, unit and date from `onset` plus the number `X` (with the bucket only, the phrase goes
  into the story; a date is never invented)
- cond. = the item is in the pack but is asked only on its condition or budget
- doctor = `doctor_completes` (left to the doctor on purpose)
- – = not applicable: obstetric-only fields outside kadin_dogum, and smoking/alcohol/fall risk, which are
  never asked of children (decision 140)

| dept | complaintdefination | dtStartTime | 9900_TC | 281008_LS | 633_LS | 4229_LS | 4232_LS | 4231_LM | 4231_LM_D | 4233_LM | 6000110_LS | 201870_TC | 201871_LS | 8317_LS | 5432_LS | 8319_LS | 4552_LS | 2663_TC | momBlood | dadBlood | hist: allergies | hist: medicines | hist: surgeries | hist: smoking | hist: alcohol |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| beyin_cerrahisi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| dahiliye | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | via chronic_conditions | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| dermatoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| dis_hekimligi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| endokrinoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| enfeksiyon_hastaliklari | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| fiziksel_tip_rehabilitasyon | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| gastroenteroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| genel | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| genel_cerrahi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| gogus_hastaliklari | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| goz_hastaliklari | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| hematoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| kadin_dogum | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | ✓ | ✓ | cond. | doctor | doctor | doctor | ✓ | doctor | doctor | ✓ | ✓ | ✓ | ✓ | ✓ |
| kalp_damar_cerrahisi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| kardiyoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| kulak_burun_bogaz | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| nefroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| noroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| ortopedi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | cond. | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| pediatri | story | onset+bucket | story | – (decision 140) | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | – | – |
| plastik_cerrahi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| psikiyatri | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| romatoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| tibbi_onkoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| uroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |

Field sources: `complaintdefination`=chief_complaint, `dtStartTime`=onset, `9900_TC`=story, `281008_LS`=fall_risk, `633_LS`=pain_present, `4229_LS`=pain_score, `4232_LS`=pain_frequency, `4231_LM`=pain_sites, `4231_LM_D`=None, `4233_LM`=pain_qualities, `6000110_LS`=diabetes, `201870_TC`=gravida, `201871_LS`=parite, `8317_LS`=abortus, `5432_LS`=dc_count, `8319_LS`=ectopic_count, `4552_LS`=living_children, `2663_TC`=lmp_days_ago, `momBlood`=blood_group, `dadBlood`=father_blood_group

### Gaps, for the owner and C-MED (these need signed content; not built here)

- **pediatri:** no item feeds `633_LS`, `4229_LS`, `4232_LS`, `4231_LM`, `4231_LM_D` or `4233_LM` (pain
  present, score, frequency, sites, other site, qualities), and none feeds `6000110_LS` (diabetes):
  `common_cocuk` has no pain block and no diabetes item. `281008_LS` (fall risk) is not asked of children,
  on purpose (decision 140). Proposal for C-MED: a child pain block (pain present → score/sites) in
  `common_cocuk`, or a signed map that marks these fields "not asked" for pediatri. **READY-FOR-MEDICAL
  decision.**
- **kadin_dogum:** `5432_LS` (C/S count), `8319_LS` (ectopic count), `4552_LS` (living children) and
  `momBlood`/`dadBlood` (blood groups) are `doctor_completes`: not asked, on purpose. `gravida`, `parite`
  and `abortus` are conditional (budget/module).
- **dahiliye** `6000110_LS` (diabetes): filled from the `chronic_conditions` list. Its diabetes option
  implies the `diabetes` answer, confirmed at the end check, so the yes/no question is not asked again.
- dermatoloji and gogus_hastaliklari now also fill `4232_LS` and `4233_LM` (the pain block's T2 items are
  no longer cut by the budget).

## Question order per department (typical patient)

### beyin_cerrahisi

- before (25 q): sudden_one_side_weakness → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → fall_head_strike → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (24 q): sudden_one_side_weakness → fall_head_strike → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### dahiliye

- before (29 q): blood_vomit_stool → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → abdominal_pain → fever_present → onset_days_count → polyuria → polydipsia → severity_worst → pain_present → pain_score → previous_surgery → periods_stopped → chronic_conditions → chronic_illness → hypertension → pain_frequency → pain_sites → pain_qualities → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (29 q): blood_vomit_stool → abdominal_pain → fever_present → polyuria → polydipsia → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → previous_surgery → periods_stopped → chronic_conditions → chronic_illness → hypertension → periods_regular → diabetes_treatment → family_history → fall_risk → smoking → alcohol_use

### dermatoloji

- before (28 q): sudden_face_swelling → rash_with_mouth_eye_sores → rash_fever_widespread → skin_spreading_painful → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → severity_worst → skin_sites → skin_appearance → skin_spreading → skin_itch → pain_present → pain_score → pain_sites → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use
- after (29 q): sudden_face_swelling → rash_with_mouth_eye_sores → rash_fever_widespread → skin_spreading_painful → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → skin_sites → skin_appearance → skin_spreading → skin_itch → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use

### dis_hekimligi

- before (24 q): face_neck_swelling_airway → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (23 q): face_neck_swelling_airway → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### endokrinoloji

- before (28 q): self_harm_thoughts → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → polyuria → polydipsia → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (28 q): self_harm_thoughts → polyuria → polydipsia → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → family_history → fall_risk → smoking → alcohol_use

### enfeksiyon_hastaliklari

- before (24 q): onset → severity → age_years → sex → pregnancy → allergies → current_medicines → fever_present → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (23 q): fever_present → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### fiziksel_tip_rehabilitasyon

- before (25 q): self_harm_thoughts → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → fall_risk → smoking → alcohol_use

### gastroenteroloji

- before (27 q): blood_vomit_stool → abd_sudden_severe → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → abdominal_pain → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → pain_frequency → pain_sites → pain_qualities → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (26 q): blood_vomit_stool → abd_sudden_severe → abdominal_pain → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### genel

- before (25 q): self_harm_thoughts → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → fall_risk → smoking → alcohol_use

### genel_cerrahi

- before (28 q): severe_pain_rigid_abdomen → rigid_abdomen → vomiting_blood → hernia_incarcerated → blood_vomit_stool → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → abdominal_pain → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → fall_risk → smoking → alcohol_use
- after (28 q): severe_pain_rigid_abdomen → rigid_abdomen → vomiting_blood → hernia_incarcerated → blood_vomit_stool → abdominal_pain → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### gogus_hastaliklari

- before (28 q): breathless_at_rest → coughing_blood → sudden_breathless_onset → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → cough_present → onset_days_count → fever → exertional_dyspnea → severity_worst → wheeze → chest_tightness → pain_present → pain_score → pain_sites → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use
- after (29 q): breathless_at_rest → coughing_blood → sudden_breathless_onset → wheeze → chest_tightness → onset → onset_days_count → severity → cough_present → fever → exertional_dyspnea → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use

### goz_hastaliklari

- before (28 q): sudden_vision_loss → painful_red_eye_vision → chemical_eye_injury → retinal_detachment_signs → penetrating_eye_injury → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (27 q): sudden_vision_loss → painful_red_eye_vision → chemical_eye_injury → retinal_detachment_signs → penetrating_eye_injury → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### hematoloji

- before (29 q): severe_bleeding → self_harm_thoughts → low_immunity → sickle_cell → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → pain_frequency → pain_sites → pain_qualities → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (29 q): severe_bleeding → self_harm_thoughts → low_immunity → sickle_cell → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → family_history → fall_risk → smoking → alcohol_use

### kadin_dogum

- before (30 q): onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → gyn_visit_reason → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → lmp_days_ago → gyn_bleeding_pattern → gyn_dizzy_tired → gyn_discharge_fever → pain_frequency → pain_sites → pain_qualities → gravida → children_any → family_history → fall_risk → smoking → alcohol_use
- after (30 q): age_years → sex → pregnancy → onset → onset_days_count → severity → gyn_visit_reason → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → gyn_bleeding_pattern → gyn_dizzy_tired → gyn_discharge_fever → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → lmp_days_ago → gravida → parite → children_any → family_history → fall_risk → smoking → alcohol_use

### kalp_damar_cerrahisi

- before (27 q): cold_painful_limb → tearing_chest_back_pain → aaa_pain → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (26 q): cold_painful_limb → tearing_chest_back_pain → aaa_pain → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### kardiyoloji

- before (29 q): syncope → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → chest_pain_present → onset_days_count → palpitations → exertional_dyspnea → severity_worst → pain_present → pain_score → previous_surgery → leg_swelling → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → chronic_illness → diabetes → hypertension → family_history → fall_risk → smoking → alcohol_use
- after (29 q): syncope → chest_pain_present → pain_present → exertional_dyspnea → leg_swelling → orthopnea → onset → onset_days_count → severity → palpitations → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → previous_surgery → periods_stopped → periods_regular → chronic_illness → diabetes → hypertension → family_history → fall_risk → smoking → alcohol_use

### kulak_burun_bogaz

- before (28 q): breathing_difficulty_noisy → cannot_swallow_saliva → sudden_hearing_loss → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → high_cholesterol → voice_change → fall_risk → smoking → alcohol_use
- after (27 q): breathing_difficulty_noisy → cannot_swallow_saliva → sudden_hearing_loss → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → voice_change → fall_risk → smoking → alcohol_use

### nefroloji

- before (28 q): self_harm_thoughts → on_dialysis → low_urine → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (28 q): self_harm_thoughts → on_dialysis → low_urine → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → family_history → fall_risk → smoking → alcohol_use

### noroloji

- before (29 q): sudden_one_side_weakness → sudden_speech_difficulty → sudden_vision_double → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → headache_present → onset_days_count → vision_change → seizure → severity_worst → dizziness → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → periods_stopped → family_history → fall_risk → smoking → alcohol_use
- after (29 q): sudden_one_side_weakness → sudden_speech_difficulty → sudden_vision_double → headache_present → onset → onset_days_count → severity → vision_change → seizure → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → dizziness → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → family_history → fall_risk → smoking → alcohol_use

### ortopedi

- before (30 q): onset → severity → age_years → sex → pregnancy → allergies → current_medicines → pain_location → bladder_bowel_change → saddle_anaesthesia → recent_injury → onset_days_count → severity_worst → pain_present → pain_score → pain_sites → chronic_illness → diabetes → hypertension → previous_surgery → leg_weakness → leg_numbness → fever → weight_loss → cancer_history → hot_swollen_joint → periods_stopped → fall_risk → smoking → alcohol_use
- after (30 q): pain_location → bladder_bowel_change → saddle_anaesthesia → recent_injury → pain_present → leg_weakness → onset → onset_days_count → severity → pain_score → pain_frequency → pain_sites → leg_numbness → fever → weight_loss → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → cancer_history → hot_swollen_joint → periods_stopped → fall_risk → smoking → alcohol_use

### pediatri

- before (28 q): child_lethargy → child_breathing_difficulty → child_dehydration → child_dry_mouth → child_seizure → child_face_swelling → child_colour → child_green_vomit → child_ingestion → onset → severity → age_years → sex → child_fever → severe_bleeding → pregnancy → allergies → current_medicines → ear_pain → cough → rash → child_vaccines → vomiting_diarrhoea → siblings_sisters → siblings_brothers → chronic_illness → previous_surgery → family_history
- after (28 q): child_lethargy → child_breathing_difficulty → child_dehydration → child_dry_mouth → child_seizure → child_face_swelling → child_colour → child_green_vomit → child_ingestion → age_years → sex → child_fever → severe_bleeding → onset → severity → ear_pain → cough → rash → pregnancy → allergies → current_medicines → child_vaccines → vomiting_diarrhoea → siblings_sisters → siblings_brothers → chronic_illness → previous_surgery → family_history

### plastik_cerrahi

- before (25 q): self_harm_thoughts → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → fall_risk → smoking → alcohol_use

### psikiyatri

- before (28 q): self_harm_thoughts → harm_to_others → self_harm_act → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (28 q): self_harm_thoughts → harm_to_others → self_harm_act → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → family_history → fall_risk → smoking → alcohol_use

### romatoloji

- before (25 q): self_harm_thoughts → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → age_years → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → fall_risk → smoking → alcohol_use

### tibbi_onkoloji

- before (26 q): mscc_symptoms → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → recent_chemotherapy → onset_days_count → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use
- after (25 q): mscc_symptoms → recent_chemotherapy → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### uroloji

- before (26 q): urinary_retention → onset → severity → age_years → sex → pregnancy → allergies → current_medicines → onset_days_count → fever_present → severity_worst → pain_present → pain_score → chronic_illness → diabetes → hypertension → previous_surgery → pain_frequency → pain_sites → pain_qualities → periods_stopped → periods_regular → high_cholesterol → fall_risk → smoking → alcohol_use
- after (26 q): urinary_retention → sex → pain_present → fever_present → onset → onset_days_count → severity → pain_score → pain_frequency → pain_sites → pain_qualities → severity_worst → age_years → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → high_cholesterol → fall_risk → smoking → alcohol_use
