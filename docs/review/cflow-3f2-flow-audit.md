# C-FLOW kit 3f.2: question-flow audit and muayene form coverage

Branch `claude/flow-form-3f2-8392e5` (kit-3f1 `4af5bde8` + C-REV #488 merged + C-FLOW commit). Generated with
`scripts/flow_audit.py`: one typical adult patient per department (story = a chief complaint only; pain
present, onset "a few days" then 3 days, severity 6, pain score 6; every red flag "no"; other yes/no "no",
lists "none"). Item and field ids only; no patient data.

## Pattern asked for

complaint → onset/duration → character/severity → associated symptoms and red flags (red first, as the
engine requires) → history (illness, medicines, allergies) → department specifics → closing.

## What the audit found (before, kit-3f1 + #488)

1. **History split in two, in every adult department.** Ordering was tier-first, so the T0 history items
   (age, sex, pregnancy, allergies, current medicines) were asked right after onset/severity, *before* the
   complaint's own questions and the pain block; the rest of the history (chronic illness, diabetes,
   hypertension, surgery, periods) came back after them. Live kardiyoloji visit: Q4–8, then again Q16, Q21+.
2. **Severity asked three times** in 25/26 departments: `severity` (now, 0–10), `severity_worst` (worst,
   0–10, a T2 module opened whenever `severity_peak` was not told) and `pain_score` (pain, 0–10) — the
   "severity 3×" seen live. pediatri asks it once.
3. **Onset split**: `onset` and the onset number (`onset_days_count`) were separated by the history block.
   With #488, at most one onset number is asked (no "1–8 weeks" after "2 days"); confirmed in all packs.
4. **No id repeats** in any replay (no item asked twice); no stacked preamble left after #488 (booth side).
5. **Department details after the history**: kardiyoloji `cp_duration`/`cp_radiation` (T2) still come at
   the very end in the coherence replay; they are `order_last`/budget-driven, unchanged (left as is).

## Fix (ordering, one optional skip; no wording, rule, threshold, tier or red-flag change)

- **Safety band first, unchanged**: red flags, the "Önemli belirtiler" section (#488), RED-rule inputs and
  the gates in front of them keep exactly their old order (test `test_no_red_flag_moves_later`). A gate
  opened by an answer (e.g. `pain_sites` after "ağrı var") is asked as soon as it opens.
- **Then one pattern** for every other question: complaint (onset, onset number right after it, severity,
  the complaint's own questions, the pain block) → department questions (associated symptoms, details) →
  history, medicines, allergies → the `order_last` history block (family, smoking, alcohol, fall risk).
  T0 items are still asked (never cut), just in their phase.
- **No third severity scale**: once `pain_score` is answered, `severity_worst` is waived (kept where a RED
  rule reads it). Its budget slot goes to one more optional department question (e.g. nöroloji
  `memory_change`, gogus `night_sweats`, many `periods_regular`).
- **STT «Uyuyor»/«Yokla»** (heard for "yoo"/"yok la"): already read as nothing on all 354 red items (never
  yes, never no); the booth re-asks with no cap and a red flag can't be skipped. New: the API also skips
  the model lane for that whole reply on a red/RED-input yes/no item, so the inference guard is not the only one.

Result of the replays after the fix: in all 26 departments the phase never goes back outside the safety
band, no repeats, ≤1 onset number placed right after `onset`, ≤2 severity scales; question count equal, or
−1 (the waived `severity_worst`).

## Muayene form coverage (general map `muayene-2`; department maps live on the pod, none in the repo)

Department × field: ✓ = filled by the typical replay; story = from the told story; `onset+X` = count/unit/date
from `onset` and the number `X` (bucket only → phrase in the story, never an invented date); cond. = item in
the pack, asked only on its condition/budget; doctor = `doctor_completes` (left to the doctor on purpose);
– = not applicable (obstetric-only fields outside kadin_dogum; smoking/alcohol never asked of children,
decision 140).

| dept | complaintdefination | dtStartTime | 9900_TC | 281008_LS | 633_LS | 4229_LS | 4232_LS | 4231_LM | 4231_LM_D | 4233_LM | 6000110_LS | 201870_TC | 201871_LS | 8317_LS | 5432_LS | 8319_LS | 4552_LS | 2663_TC | momBlood | dadBlood | history: allergies | history: medicines | history: surgeries | history: smoking | history: alcohol |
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
| kadin_dogum | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | cond. | cond. | cond. | doctor | doctor | doctor | ✓ | doctor | doctor | ✓ | ✓ | ✓ | ✓ | ✓ |
| kalp_damar_cerrahisi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| kardiyoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| kulak_burun_bogaz | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| nefroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| noroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| ortopedi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | cond. | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| pediatri | story | onset+bucket | story | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | **MISSING** | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | – | – |
| plastik_cerrahi | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| psikiyatri | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| romatoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| tibbi_onkoloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| uroloji | story | onset+onset_days_count | story | ✓ | ✓ | ✓ | ✓ | ✓ | via pain_sites | ✓ | ✓ | – | – | – | – | – | – | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |

Columns: complaintdefination=chief_complaint, calcDate=onset, chkTime=onset, dtStartTime=onset, 9900_TC=story, 281008_LS=fall_risk, 633_LS=pain_present, 4229_LS=pain_score, 4232_LS=pain_frequency, 4231_LM=pain_sites, 4231_LM_D=None, 4233_LM=pain_qualities, 6000110_LS=diabetes, 201870_TC=gravida, 201871_LS=parite, 8317_LS=abortus, 5432_LS=dc_count, 8319_LS=ectopic_count, 4552_LS=living_children, 2663_TC=lmp_days_ago, momBlood=blood_group, dadBlood=father_blood_group


### Gaps (MISSING), for the owner / C-MED — need signed content, not built here

- **pediatri**: no item feeds `281008_LS` fall risk (not asked of children by decision 140: "not asked on
  purpose"), and none feeds `633_LS`/`4229_LS`/`4232_LS`/`4231_LM`/`4231_LM_D`/`4233_LM` (pain present,
  score, frequency, sites, qualities) or `6000110_LS` diabetes: `common_cocuk` has no pain block and no
  diabetes item. Proposal for C-MED: a child pain block (pain present → score/sites) in `common_cocuk`, or
  mark these fields "not asked" for pediatri in the signed map. Needs new signed text → READY-FOR-MEDICAL item.
- **kadin_dogum**: `5432_LS` (C/S count), `8319_LS` (ectopic count), `4552_LS` (living children),
  `momBlood`/`dadBlood` (blood groups) are `doctor_completes`: not asked on purpose (owner decision);
  `gravida/parite/abortus` are conditional (asked when the obstetric module opens).
- **dahiliye** `6000110_LS` diabetes: filled from the `chronic_conditions` list (its diabetes option implies the
  `diabetes` answer, confirmed at the end check), so the yes/no is not asked again.

## Per-department question order (typical patient)

### beyin_cerrahisi

- before (25 q): sudden_one_side_weakness → onset → severity → fall_head_strike → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (24 q): sudden_one_side_weakness → fall_head_strike → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### dahiliye

- before (30 q): blood_vomit_stool → onset → severity → abdominal_pain → fever_present → polyuria → polydipsia → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → digestive_symptoms → weight_loss → age_years → sex → pregnancy → previous_surgery → periods_stopped → chronic_conditions → chronic_illness → hypertension → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (30 q): blood_vomit_stool → abdominal_pain → fever_present → polyuria → polydipsia → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → digestive_symptoms → weight_loss → fatigue → age_years → sex → pregnancy → allergies → current_medicines → previous_surgery → periods_stopped → chronic_conditions → chronic_illness → hypertension → family_history → fall_risk → smoking → alcohol_use

### dermatoloji

- before (30 q): sudden_face_swelling → rash_with_mouth_eye_sores → rash_fever_widespread → skin_spreading_painful → onset → severity → onset_days_count → severity_worst → skin_sites → skin_appearance → skin_spreading → skin_itch → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (30 q): sudden_face_swelling → rash_with_mouth_eye_sores → rash_fever_widespread → skin_spreading_painful → onset → onset_days_count → severity → skin_sites → skin_appearance → skin_spreading → skin_itch → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → skin_new_contact → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use

### dis_hekimligi

- before (24 q): face_neck_swelling_airway → onset → severity → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (23 q): face_neck_swelling_airway → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### endokrinoloji

- before (28 q): self_harm_thoughts → onset → severity → polyuria → polydipsia → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (28 q): self_harm_thoughts → polyuria → polydipsia → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### enfeksiyon_hastaliklari

- before (24 q): onset → severity → fever_present → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (23 q): fever_present → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### fiziksel_tip_rehabilitasyon

- before (25 q): self_harm_thoughts → onset → severity → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### gastroenteroloji

- before (27 q): blood_vomit_stool → abd_sudden_severe → onset → severity → abdominal_pain → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (26 q): blood_vomit_stool → abd_sudden_severe → abdominal_pain → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### genel

- before (25 q): self_harm_thoughts → onset → severity → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### genel_cerrahi

- before (28 q): severe_pain_rigid_abdomen → rigid_abdomen → vomiting_blood → hernia_incarcerated → blood_vomit_stool → onset → severity → abdominal_pain → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (28 q): severe_pain_rigid_abdomen → rigid_abdomen → vomiting_blood → hernia_incarcerated → blood_vomit_stool → abdominal_pain → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### gogus_hastaliklari

- before (30 q): breathless_at_rest → coughing_blood → sudden_breathless_onset → onset → severity → cough_present → wheeze → chest_tightness → onset_days_count → fever → exertional_dyspnea → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (30 q): breathless_at_rest → coughing_blood → sudden_breathless_onset → wheeze → chest_tightness → onset → onset_days_count → severity → cough_present → fever → exertional_dyspnea → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → night_sweats → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use

### goz_hastaliklari

- before (28 q): sudden_vision_loss → painful_red_eye_vision → chemical_eye_injury → retinal_detachment_signs → penetrating_eye_injury → onset → severity → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (27 q): sudden_vision_loss → painful_red_eye_vision → chemical_eye_injury → retinal_detachment_signs → penetrating_eye_injury → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### hematoloji

- before (29 q): severe_bleeding → self_harm_thoughts → low_immunity → sickle_cell → onset → severity → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (29 q): severe_bleeding → self_harm_thoughts → low_immunity → sickle_cell → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### kadin_dogum

- before (30 q): onset → severity → age_years → sex → pregnancy → onset_days_count → gyn_visit_reason → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → gyn_bleeding_pattern → gyn_dizzy_tired → gyn_discharge_fever → gyn_pads_per_day → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → lmp_days_ago → allergies → current_medicines → children_any → family_history → fall_risk → smoking → alcohol_use
- after (30 q): age_years → sex → pregnancy → onset → onset_days_count → severity → gyn_visit_reason → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → gyn_bleeding_pattern → gyn_dizzy_tired → gyn_discharge_fever → gyn_pads_per_day → gyn_pain_with_periods → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → lmp_days_ago → children_any → family_history → fall_risk → smoking → alcohol_use

### kalp_damar_cerrahisi

- before (27 q): cold_painful_limb → tearing_chest_back_pain → aaa_pain → onset → severity → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (26 q): cold_painful_limb → tearing_chest_back_pain → aaa_pain → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### kardiyoloji

- before (29 q): syncope → onset → severity → chest_pain_present → exertional_dyspnea → leg_swelling → orthopnea → onset_days_count → palpitations → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (29 q): syncope → chest_pain_present → pain_present → exertional_dyspnea → leg_swelling → orthopnea → onset → onset_days_count → severity → palpitations → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → previous_surgery → periods_stopped → periods_regular → chronic_illness → diabetes → hypertension → family_history → fall_risk → smoking → alcohol_use

### kulak_burun_bogaz

- before (28 q): breathing_difficulty_noisy → cannot_swallow_saliva → sudden_hearing_loss → onset → severity → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → voice_change → mouth_opening → one_side_swelling → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (27 q): breathing_difficulty_noisy → cannot_swallow_saliva → sudden_hearing_loss → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → voice_change → mouth_opening → one_side_swelling → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → fall_risk → smoking → alcohol_use

### nefroloji

- before (28 q): self_harm_thoughts → on_dialysis → low_urine → onset → severity → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (28 q): self_harm_thoughts → on_dialysis → low_urine → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### noroloji

- before (31 q): sudden_one_side_weakness → sudden_speech_difficulty → sudden_vision_double → onset → severity → headache_present → onset_days_count → vision_change → seizure → severity_worst → dizziness → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → numbness_tingling → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (31 q): sudden_one_side_weakness → sudden_speech_difficulty → sudden_vision_double → headache_present → onset → onset_days_count → severity → vision_change → seizure → dizziness → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → numbness_tingling → memory_change → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → family_history → fall_risk → smoking → alcohol_use

### ortopedi

- before (30 q): onset → severity → pain_location → bladder_bowel_change → saddle_anaesthesia → recent_injury → pain_present → leg_weakness → onset_days_count → severity_worst → pain_sites → pain_score → leg_numbness → fever → weight_loss → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → cancer_history → hot_swollen_joint → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (30 q): pain_location → bladder_bowel_change → saddle_anaesthesia → recent_injury → pain_present → leg_weakness → onset → onset_days_count → severity → pain_score → pain_frequency → pain_sites → leg_numbness → fever → weight_loss → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → cancer_history → hot_swollen_joint → periods_stopped → fall_risk → smoking → alcohol_use

### pediatri

- before (28 q): child_lethargy → child_breathing_difficulty → child_dehydration → child_dry_mouth → child_seizure → child_face_swelling → child_colour → child_green_vomit → child_ingestion → onset → severity → child_fever → severe_bleeding → age_years → sex → ear_pain → cough → rash → vomiting_diarrhoea → pregnancy → child_vaccines → allergies → current_medicines → siblings_sisters → siblings_brothers → chronic_illness → previous_surgery → family_history
- after (28 q): child_lethargy → child_breathing_difficulty → child_dehydration → child_dry_mouth → child_seizure → child_face_swelling → child_colour → child_green_vomit → child_ingestion → age_years → sex → child_fever → severe_bleeding → onset → severity → ear_pain → cough → rash → vomiting_diarrhoea → pregnancy → allergies → current_medicines → child_vaccines → siblings_sisters → siblings_brothers → chronic_illness → previous_surgery → family_history

### plastik_cerrahi

- before (25 q): self_harm_thoughts → onset → severity → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### psikiyatri

- before (28 q): self_harm_thoughts → harm_to_others → self_harm_act → onset → severity → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (28 q): self_harm_thoughts → harm_to_others → self_harm_act → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### romatoloji

- before (25 q): self_harm_thoughts → onset → severity → age_years → onset_days_count → fever → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (25 q): self_harm_thoughts → age_years → onset → onset_days_count → severity → fever → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → general_symptoms → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use

### tibbi_onkoloji

- before (26 q): mscc_symptoms → onset → severity → recent_chemotherapy → onset_days_count → severity_worst → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → allergies → current_medicines → family_history → fall_risk → smoking → alcohol_use
- after (25 q): mscc_symptoms → recent_chemotherapy → onset → onset_days_count → severity → pain_present → pain_score → pain_frequency → pain_sites → pain_qualities → age_years → sex → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → family_history → fall_risk → smoking → alcohol_use

### uroloji

- before (26 q): urinary_retention → onset → severity → fever_present → sex → pain_present → onset_days_count → severity_worst → pain_score → pain_frequency → pain_sites → pain_qualities → abd_red_urine → uro_nausea → age_years → pregnancy → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → allergies → current_medicines → fall_risk → smoking → alcohol_use
- after (26 q): urinary_retention → sex → pain_present → fever_present → onset → onset_days_count → severity → pain_score → pain_frequency → pain_sites → pain_qualities → abd_red_urine → uro_nausea → age_years → pregnancy → allergies → current_medicines → chronic_illness → diabetes → hypertension → previous_surgery → periods_stopped → periods_regular → fall_risk → smoking → alcohol_use
