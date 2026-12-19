# Question depth, DDx-driven interviewing and EHR coverage (gap report and design)

**Status: signed and live (pack revision 11, 2026-12-12).** On the clinical owner's explicit instruction
the drafted items, edits, decision-table changes and weights were signed (clinician, pharmacist and Vivax
Teknoloji, roles only; see `content/packs/SIGNOFF.md`, revision 11) and moved into `content/packs/`
(`ddx_chest_pain`, `ddx_headache`, `ddx_abdominal_pain`, `ddx_obgyn`, the EHR core in `common.yaml`),
`content/decision/` and `content/ddx/` (`weights.yaml`, `ehr_map.yaml`); `content/proposals/ddx-depth/` was
removed. The scorer (`ONVIZIT_DDX_SCORER`, default on) runs hidden: it never proposes a differential to
anyone; it asks targeted questions from the signed question bank after red flags and changes its hidden
differential with each confirmed answer. Owner decisions recorded with revision 11 that change this
design: the complaint sets "follow the complaint" into every adult department; the signed items are a
question bank, not a sequence (the scorer chooses across tiers, section 3's head-tier rule is replaced);
`bladder_bowel_change` is asked in beyin_cerrahisi and ortopedi only with back or leg pain; the staff
view and option C display of section 4 are not built (nothing of the differential is shown). The text
below is the original proposal, kept for its reasoning and references.

**Owner feedback this answers.** The questions feel shallow; there is no visible theory behind them that
uses what the patient already said to ask the next question and help the doctor's differential later; and
the questions do not cover the fields of the hospital's examination page.

## 0. Summary

1. **EHR coverage.** Of the nineteen field groups on the examination page (section 1), thirteen are
   things the patient can tell us and six are measured, written or held by staff or the hospital system
   (vitals, examination note, diagnoses, Coombs result, previous visit, treatment / plan / approval). The
   booth has an item for every patient-reportable field, but **five of the thirteen are T2** (fall risk,
   height and weight, blood group, the obstetric numbers, the partner's blood group) and are cut by the T2
   coverage target or the 30-question fatigue cap. In simulated sessions they are unasked in kardiyoloji
   and noroloji, and the obstetric block in kadin_dogum always stops after G/P/A (D&C, ectopic, living
   children and the partner's blood group never asked). "Yakınma başlangıç" has a number and unit only
   when the patient happens to say one; "Aktif gebelik" is asked as a possibility; the LMP is asked only
   after a "yes" to pregnancy. Nothing in the staff view is arranged by the examination page, and there is
   no HPI (Öykü) paragraph: the summary is a list of label-value rows grouped by pack section.
2. **Depth.** 20 of 26 departments have at most five department-specific items, and all of them are
   yes/no red-flag screens; the rest of every interview is the same ~36-item adult core (complaint, onset,
   severity, demographics, allergies, medicines, past history, pain block, EHR items). Only kardiyoloji,
   noroloji, dahiliye, ortopedi, gogus_hastaliklari and pediatri characterise a complaint at all, and even
   there the OPQRST/SOCRATES features that separate the common from the dangerous causes are mostly
   missing: no pleuritic, positional or palpation question for chest pain; no thunderclap, fever, Valsalva,
   positional, progression or jaw-claudication question for headache; "is it sudden and very severe?" is
   the only abdominal-pain question (no location, migration, radiation, food relation, vomiting, bowel,
   jaundice, urine or pregnancy features).
3. **The theory exists but has nothing to work with.** The booth already has a deterministic Bayesian
   question selector (`decision_model.py`, signed tables in `content/decision/`). It can only reorder items
   that exist, its hypotheses are per department rather than per complaint, and it sits behind the static
   tier order and the candidate slice. With a thin item bank, information gain has nothing to choose
   between.
4. **Design.** Complaint-level ("hypothesis-driven") interviewing: for each chief complaint a hidden
   differential (common and can't-miss causes) and the discriminating features with signed weights taken
   from cited guidelines and history-taking meta-analyses (section 3). A deterministic scorer keeps a
   weighted differential from confirmed answers only and asks the unasked item that best splits the
   currently likely diagnoses, can't-miss diagnoses weighted up, always after red flags. Drafts cover the
   patient-reportable EHR gaps and the chest-pain, headache, abdominal-pain and obstetric/gynaecology
   feature sets; the other complaints are specified here for the next round.
5. **Do not show diagnosis names to anyone.** The patient never sees the differential. For clinicians we
   recommend showing only the confirmed features (pertinent positives and confirmed negatives) under the
   Öykü, never differential names, ranks or scores: naming or ranking diagnoses would make the booth
   software that gives patient-specific diagnostic information, which under EU MDR Rule 11 (and the Turkish
   regulation that transposes it) is at least class IIa, and invites anchoring (section 3.10).
6. **Budget is the binding constraint.** Adding items without shortening the core makes sessions longer
   (P8 never drops T0/T1). The plan pairs every addition with core merges and keeps common-cause
   discriminators at T2, ordered by the scorer (section 3.11, change C12).

## 1. EHR field to booth coverage

"Who" says whether the field may be asked of the patient. **Staff** fields are measured or written by
staff or the clinician; the booth must never ask them and never fill them (a home reading the patient
volunteers, such as `fever_max` or `known_glucose`, stays in the Öykü as the patient's own measurement).
"Mapped" says whether the staff view or summary presents the item as that EHR field today. Item ids are
in `content/packs/common.yaml` unless another file is named.

| EHR field | Who | Booth items today | Mapped today | Gap | Proposal |
|---|---|---|---|---|---|
| Yakınma | patient | `chief_complaint` (T0 free text; filled from the story) | Yes: handoff `complaint` row and the "Şikâyetiniz" section | Covered | Copy block "Yakınma" (section 4) |
| Yakınma başlangıç zamanı (N + gün/hafta/ay/yıl önce) | patient | `onset` (T0, four buckets); `onset_unit`, `onset_amount` derived, filled only when the onset answer itself says "6 gündür" | Partly: `composed_value` shows "3 gün önce" when the number was said, else the bucket text ("Birkaç gün önce") | No number when the patient taps a bucket; the EHR needs N + unit | `onset_days_count` / `onset_weeks_count` / `onset_months_count` asked once, only when no number was said; the unit comes from the bucket (draft `ddx_ehr_core.yaml`). One short question, not the form pair the question-quality review removed |
| Öykü (HPI) | patient | Complaint modules: kardiyoloji `chest_pain` (13 items), noroloji `headache` (9), dahiliye `abdominal` (1) and `fever` (2), ortopedi back pain and injury, gogus_hastaliklari `cough` (2), pediatri; common pain block (`pain_present`, `pain_score`, `pain_frequency`, `pain_sites`, `pain_qualities`), `severity`, `severity_peak` | No: rows are spread over "Şikâyetiniz", "Ağrınız", "Önemli belirtiler" and "Ayrıntılar" (`summary.build_patient_summary`); no paragraph | No HPI; 20 departments have no complaint characterisation; DDx features missing (section 2) | Deterministic HPI paragraph from confirmed facts (section 4.2); complaint feature items (section 3, drafts) |
| Özgeçmiş | patient | `chronic_illness` + `chronic_illness_list`, `diabetes`, `hypertension`, `previous_surgery` + `surgery_list`, `family_history` (T2), `allergies` + `allergy_list`, `current_medicines` + `medicine_list`; `heart_history` (kardiyoloji), `chronic_conditions` (dahiliye), `smoking` (kardiyoloji, gogus_hastaliklari only) | Partly: "Sağlık bilgileriniz" and "İlaçlarınız ve alerjileriniz" sections; parsed medicine lists in the handoff | No single block; smoking asked in 2 of 26 departments; no alcohol or cholesterol; `family_history` usually cut | Özgeçmiş block (section 4); move `smoking` to the core (C6); `high_cholesterol`, `alcohol_use` (draft) |
| Düşme riski var mı? | patient | `fall_risk` (T2 multi-choice: walking, vision, aids, fall in the last year) | No: shows the chosen options, not Evet/Hayır | T2: unasked when the cap is reached (kardiyoloji, noroloji simulations) | T1 (C1); Evet if any option but "Hiçbiri" (`ehr_map.yaml`) |
| Geçmiş gebelik: Gravida, Parite, Abortus, D&C, Ektopik, Yaşayan | patient | `gravida`, `parite`, `abortus`, `dc_count`, `ectopic_count`, `living_children` (T2, module `obstetric`; opened by `pregnancy` = yes, or for every woman in kadin_dogum) | No: separate rows | T2: kadin_dogum always stops after G/P/A (D&C, ectopic, living children never asked); no consistency check | T1 in kadin_dogum (C5); one block in EHR order with a staff-only consistency note |
| Son adet tarihi (+ gebelik haftası) | patient | `lmp_days_ago` (T1, module `obstetric`) | Yes: "X hafta Y gün" | Asked only after `pregnancy` = yes (or in kadin_dogum), not when the patient is unsure, which is when it matters; no menopause question; a day count, not a date | `periods_stopped`, `periods_regular`; LMP also when `pregnancy` = unknown (draft trigger `t_ddx_lmp_when_unsure`); staff view shows the date |
| Aktif gebelik var mı? | patient | `pregnancy` (T0, women 12-55): "Şu anda hamile olma ihtimaliniz var mı?" | Partly: "Gebelik olasılığı" | A possibility is not an active pregnancy | `pregnancy_confirmed` (test or doctor); Evet only when both are yes (C7) |
| Ateş + ölçüm yeri, bel çevresi, SpO2, solunum sayısı, nabız + ritim, kan basıncı | **staff** | None (correct) | — | Must not be asked | Keep; patient's own readings labelled "hastanın ölçümü" |
| Ağrısı var mı? | patient | `pain_present` (T1); pediatri has no equivalent | Yes (Evet/Hayır) | Covered for adults | Map directly |
| Boy, Kilo, BMI | patient (declared) | `height_cm`, `weight_kg` (T2); BMI computed (`summary.composed_value`, "VKİ x, beyan"); pediatri has neither | Yes, when asked | T2: unasked in kardiyoloji, noroloji, genel_cerrahi simulations; a child's weight is never asked | T1 (C2, C3; weight also for dosing, pharmacist); child weight in the next pediatri round |
| Diyabeti var mı? | patient | `diabetes` (T1); implied by `heart_history` / `chronic_conditions` | Yes | Covered; treatment unknown | `diabetes_treatment` (T2, draft) |
| Muayene notu | **staff** | None | — | Must not | — |
| Tanılar (ICD-10, ön/kesin) | **staff** | None. (`icd10.py` only reads a code the patient types into their past history) | — | Must not; the booth proposes no diagnosis or code | — |
| Beyan edilen kan grubu | patient | `blood_group` (T2) | Yes, when asked | T2: unasked in kardiyoloji, noroloji simulations | T1 in surgical departments and kadin_dogum (C4) |
| Baba kan grubu (obstetrik) | patient | `father_blood_group` (T2, module `obstetric`) | Yes, when asked | Never reached in kadin_dogum simulations; no Rh-negative follow-up | T1 in kadin_dogum (C5); `anti_d_received` for an Rh-negative pregnant patient (draft) |
| İndirekt Coombs testi | **staff** (lab) | None | — | Must not | — |
| Önceki başvuru | hospital system | None | — | Not a booth field | — |
| Tedavi notu, ameliyat önerisi, sonraki geliş, plan notu, onay | **staff** | None | — | Must not | — |

Patient-reportable fields: complaint, onset, HPI, past history, fall risk, obstetric history, LMP, active
pregnancy, pain yes/no, height and weight, diabetes, declared blood group, partner's blood group. Every
one has an item; the gaps are tier (budget), granularity (onset number, pregnancy fact, LMP gating) and
presentation (no EHR-shaped staff view, no HPI paragraph).

## 2. Why depth feels shallow

### 2.1 What each department asks

Counts from the compiled signed packs (`PackRegistry.load(content/packs)`; derived items excluded). "Own"
are the items the department pack adds to its common core.

| Department | Asked items | Own items | T0 / T1 / T2 | Red flags | Own items that are yes/no |
|---|---|---|---|---|---|
| kardiyoloji | 54 | 19 | 16 / 19 / 19 | 6 | 11 of 19 |
| dahiliye | 54 | 19 | 16 / 19 / 19 | 5 | 12 of 19 |
| noroloji | 52 | 17 | 13 / 22 / 17 | 4 | 12 of 17 |
| ortopedi | 52 | 17 | 15 / 21 / 16 | 5 | 14 of 17 |
| gogus_hastaliklari | 46 | 11 | 12 / 18 / 16 | 3 | 7 of 11 |
| pediatri | 29 | 10 | 17 / 9 / 3 | 7 | 5 of 10 |
| endokrinoloji | 43 | 5 | 13 / 17 / 13 | 4 | 5 of 5 |
| kadin_dogum | 39 | 4 | 13 / 14 / 12 | 5 | 4 of 4 |
| 12 departments (beyin_cerrahisi, dermatoloji, dis_hekimligi, enfeksiyon_hastaliklari, gastroenteroloji, genel_cerrahi, goz_hastaliklari, kalp_damar_cerrahisi, kulak_burun_bogaz, psikiyatri, tibbi_onkoloji, uroloji) | 36-39 | 1-3 | ~11 / 14 / 12 | 2-4 | all |
| 6 departments (genel, fiziksel_tip_rehabilitasyon, hematoloji, nefroloji, plastik_cerrahi, romatoloji) | 38 | 0 | 10 / 15 / 13 | 2 | — |

So for 20 departments the interview is the adult core plus one to five red-flag screens. In
gastroenteroloji and genel_cerrahi a patient with abdominal pain is asked whether it is sudden and severe
and whether there is blood, and then the core; nothing about where the pain is, what it does or what comes
with it. In kadin_dogum the reason for the visit is never asked beyond the free-text complaint.

### 2.2 Follow-up chains are one level deep

Modules open on one trigger and hold a flat list. Examples:

- **Chest pain** (`kardiyoloji.yaml`): `chest_pain_present` = yes opens six questions, four of them red
  flags (`cp_rest_20min`, `cp_cold_sweat`, `cp_crescendo`, `cp_breathless` → `cp_breathless_rest`), then
  `cp_trigger`, `cp_duration`, `cp_relief_rest` (only for exertional pain) and, at T2, `cp_character` and
  `cp_radiation`. There is no question about pleuritic, positional or palpation-reproducible pain, reflux,
  onset speed, PE risk (one leg, immobility, prior clot, haemoptysis) or infection: the features that move
  the ACS probability most *down* (pleuritic LR 0.2, positional 0.3, palpable 0.3; JAMA2005-CPHx) and the
  features of the other can't-miss causes (aortic dissection, PE, pneumothorax) are absent. The radiation
  and quality items that carry the strongest *positive* LRs are T2.
- **Headache** (`noroloji.yaml`): `headache_present` opens `worst_headache` (red flag: sudden *and* worst
  ever), `headache_frequency`, `headache_side`, `aura_present` (→ type, minutes, contraception),
  `analgesic_days_month` and, at T2, `headache_features` (throbbing, light, nausea). SNNOOP10 secondary
  features are not asked: fever and neck stiffness, thunderclap onset without "worst", Valsalva or
  positional change, progression, a new headache after 50, cancer or immunosuppression, head injury, jaw
  claudication. Migraine versus tension-type versus cluster (attack duration, activity, phonophobia,
  pressing quality, autonomic eye signs) cannot be separated.
- **Abdominal pain** (`dahiliye.yaml`): `abdominal_pain` opens one item, `abd_sudden_severe`. Location is
  the generic `pain_sites` option "Karın"; `digestive_symptoms` (T2) is the last item asked in the dahiliye
  simulation. Appendicitis, biliary disease, pancreatitis, obstruction, renal colic, ectopic pregnancy and
  aortic aneurysm cannot be told apart from what the booth collects.

### 2.3 How the next question is picked, and what the budget cuts

The frontier (`frontier.compute_frontier`) orders eligible items by tier, red flags first, catalogue
order (`static_order`); once the patient described something, items in the same section or module as the
story come right after red flags and T0 (`follow_up_group`). The ranker lanes (decision model, rank plan,
live ranker) may only reorder inside the head group (`candidates`, P3). T2 items stop once 60 % of active
T2 items are covered (`t2_coverage_target`), after 30 answered questions (`fatigue_max_questions`) or at
600 s (`time_cap_s`); T0 and T1 are never dropped (P8).

Simulation (static order; the complaint module and section marked as related, as if the story had
described the complaint, but no items filled from the story; every red flag "no"; decision model off. The
decision model only reorders inside the slice and can end T2 early, so it can only drop more):

| Department, patient | Questions | Unasked active items at the end |
|---|---|---|
| kardiyoloji, man 58, chest pain | 30 (cap) | `family_history`, `fall_risk`, `blood_group`, `height_cm`, `weight_kg`, `leg_swelling`, `heart_history`, `smoking` |
| noroloji, woman 58, headache | 30 (cap) | `fall_risk`, `blood_group`, `height_cm`, `weight_kg`, `numbness_tingling`, `memory_change` |
| dahiliye, woman 58, abdominal pain | 30 (cap) | `weight_loss`, `fatigue`, `urination_change` |
| genel_cerrahi, woman 58, pain | 22 | `height_cm`, `weight_kg` |
| kadin_dogum, woman 30, pregnant | 27 | `dc_count`, `ectopic_count`, `living_children`, `father_blood_group` |

In the three departments that do characterise a complaint, 17 to 21 of the 30 questions are the generic
core, and the cap removes the cardiovascular risk factors (`heart_history`, `smoking`) together with the
EHR items. The order is a catalogue order, not a reasoning order: without a related story, `cp_character` and
`cp_radiation` (T2) come after every T1 core item and compete with the T2 EHR items for what is left.

### 2.4 The existing theory, and why it cannot show

`decision_model.py` (`ONVIZIT_DECISION_MODEL`, on in compose) is a sound deterministic Bayesian
expected-information-gain selector over signed tables (`content/decision/<dept>.yaml`: priors and
`P(answer | hypothesis)`, with sources). Three things keep it from producing depth:

1. **Item bank.** It can only pick among items that exist. In 20 departments the candidates are red-flag
   screens and the core; there is nothing discriminating to gain information from.
2. **Granularity.** Hypotheses are per department (kardiyoloji: stable angina, ACS, arrhythmia, heart
   failure, risk follow-up, non-cardiac chest pain). "Non-cardiac chest pain" lumps reflux, chest wall
   pain, pericarditis, PE, pneumothorax and dissection, so no question is ever worth asking to separate
   them, and the can't-miss non-coronary causes have no hypothesis at all.
3. **Position.** It reorders inside the candidate slice after red flags and required items; T2 items it
   would value most are the first the budget cuts.

The summary does not show any of it (by design), and nothing in the staff view says why a question was
asked, so the doctor sees a form.

### 2.5 The narrative is read, but only for items

The story is mined for facts (LLM extraction plus deterministic readers), which fill items as pending facts
checked at the end (P2). What the patient said never changes *which complaint set* is explored beyond the
section/module relation, and the told facts reach triage and the differential only after the end check.

## 3. Hypothesis-driven interviewing

### 3.0 Principles

- **Per chief complaint**, not per department: a complaint set opens when its trigger item is confirmed
  (chest pain = yes, headache = yes, abdominal pain = yes, …) in whatever department the patient is in.
- **Common and can't-miss**: each set lists the frequent causes and the dangerous ones; can't-miss
  causes get questions even when unlikely (they are weighted up when choosing the next question, never
  when presenting anything).
- **Discriminating features only**: a feature is worth a question when it moves at least two diagnoses
  apart. Features come from OPQRST/SOCRATES (onset, provocation and palliation, quality, region and
  radiation, severity, timing), associated symptoms and risk factors, with signed weights from cited
  sources (likelihood ratios where published, guideline descriptions otherwise, marked `expert`).
- **The patient is only asked what they feel**, in the existing B1 `siz` style, one question per screen,
  never told what it might mean. Red flags stay red flags: anything that should trigger RED is a red-flag
  item with a RED rule, never a weight.
- **Only confirmed answers count**, and an unasked or "Bilmiyorum" item is never a negative (P2, P9).

The weights are in `ddx_weights.yaml` (now signed and live as [`content/ddx/weights.yaml`](../../content/ddx/weights.yaml)) (natural-log
likelihood ratios, per feature and diagnosis, with the source of each row). The tables below summarise
them: ↑ raises, ↓ lowers; item ids in `code` are drafted (`content/proposals/ddx-depth/`) or existing.

### 3.1 Chest pain (kardiyoloji; draft `ddx_chest_pain.yaml`)

Common: chest wall / musculoskeletal pain, reflux, stable angina, pneumonia or pleurisy. Can't-miss: ACS,
acute aortic syndrome, pulmonary embolism, pneumothorax (pericarditis and tamponade as serious). Priors are
approximate primary-care proportions (SMW2008-CP, EJGP2009-CP) and must be set by the clinician for this
clinic.

| Feature (item) | Raises | Lowers | Source |
|---|---|---|---|
| Exertional (`cp_trigger` exertion/both), relieved by rest within minutes (`cp_relief_rest`) | stable angina ↑↑, ACS ↑ (LR 2.4) | chest wall, reflux | JAMA2005-CPHx; ESC CCS 2024 |
| Rest pain > 20 min (`cp_rest_20min`, red flag), crescendo (`cp_crescendo`, red flag) | ACS | — | ESC ACS 2023 |
| Radiation right arm (LR 4.7), both arms (4.1), left arm (2.3) (`cp_radiation`) | ACS | — | JAMA2005-CPHx |
| Radiation to the back (`cp_radiation` back) | aortic syndrome | — | JAMA2002-AD |
| Pressure (`cp_character`, LR 1.3); sweating (`cp_cold_sweat`, 2.0); nausea or vomiting (`cp_nausea`, 1.9); like a previous MI (`cp_similar_prior_mi`, 1.8) | ACS | — | JAMA2005-CPHx |
| Sharp or stabbing (`cp_character`) | chest wall, pericarditis, pneumothorax | ACS (LR 0.3) | JAMA2005-CPHx |
| Pleuritic (`cp_pleuritic`) | pericarditis, PE, pneumothorax, pneumonia | ACS (LR 0.2) | JAMA2005-CPHx; ESC pericardial 2015; ESC PE 2019; BTS 2023 |
| Worse lying, better leaning forward (`cp_positional`) | pericarditis | ACS (LR 0.3) | ESC pericardial 2015; JAMA2005-CPHx |
| Reproduced by pressing (`cp_palpation`, patient-reported), by movement (`cp_movement`) | chest wall | ACS (LR 0.3) | JAMA2005-CPHx; AHA/ACC 2021 |
| Acid regurgitation (`cp_reflux`), after meals or lying after meals (`cp_meal_related`), burning (`cp_character`) | reflux | — | ACG GERD 2022 |
| Abrupt maximal onset (`cp_onset_speed`) / gradual onset | dissection (LR 1.6), PE, pneumothorax / — | — / dissection (LR 0.3 for absence of sudden onset) | JAMA2002-AD |
| Abrupt, tearing or ripping (`cp_abrupt_tearing`, **proposed red flag**) | aortic syndrome (LR 1.2-10.8) | — | JAMA2002-AD; ADD-RS (Circ2011-ADDRS); ESC aortic 2024 |
| One leg newly swollen or painful (`cp_one_leg_swelling`), surgery or bed rest in 4 weeks (`cp_recent_immobility`), prior clot (`cp_prior_clot`), haemoptysis (`cp_haemoptysis`) | PE (prediction-rule items) | — | TH2000-PE; ESC PE 2019 |
| Fever or productive cough (`cp_fever_cough`); recent viral illness (`cp_recent_viral`) | pneumonia; pericarditis | — | AHA/ACC 2021; ESC pericardial 2015 |
| Seconds-long pain (`cp_duration` < 2 min) | chest wall | ACS, angina | AHA/ACC 2021 |
| Risk factors: hypertension, diabetes, smoking, cholesterol, early family CAD, prior MI, age ≥ 65, male; age < 40 | coronary causes (hypertension also aortic) | coronary causes (age < 40) | ESC CCS 2024 pre-test tables; JAMA2015-ACS |

### 3.2 Headache (noroloji; draft `ddx_headache.yaml`)

Common: tension-type, migraine, medication overuse, (cluster, rarer). Can't-miss: subarachnoid haemorrhage
and other thunderclap causes, meningitis or encephalitis, space-occupying lesion or raised intracranial
pressure, giant cell arteritis, subdural haematoma after injury (intracranial hypotension as serious).

| Feature (item) | Raises | Lowers | Source |
|---|---|---|---|
| Peak within a minute (`ha_thunderclap`, **proposed red flag**); sudden and worst ever (`worst_headache`, red flag) | SAH and thunderclap causes | migraine, tension-type | SNNOOP10 (Neurology2019-SNNOOP10); ACEP 2019; CMAJ2017-SAH |
| Fever (`ha_fever`); fever with neck stiffness (`ha_fever_stiff_neck`, **proposed red flag**) | CNS infection (SAH for neck stiffness) | — | JAMA1999-MEN; SNNOOP10 |
| Different from usual (`ha_pattern_change`); progressive over weeks (`ha_progressive`) | mass / raised ICP | primary headaches | SNNOOP10 |
| Starts or worsens with cough, strain, bending (`ha_valsalva`); worse lying (`ha_positional`) | mass / raised ICP | — | SNNOOP10 |
| Worse upright, better lying (`ha_positional`) | intracranial hypotension | — | ICHD-3 7.2 |
| Head injury before (`ha_head_injury`) | post-traumatic / subdural | — | ICHD-3 5; NICE CG150 |
| Cancer or immunosuppression (`ha_immuno_cancer`) | mass, CNS infection | — | SNNOOP10 |
| New headache at ≥ 50 (`age_years` + `headache_frequency` first time); jaw claudication (`ha_jaw_claudication`, LR 4.2); scalp tenderness (`ha_scalp_tenderness`, LR 1.6); new visual change (`vision_change`) | GCA (and mass for new at ≥ 50) | GCA below 50 (entry criterion) | SNNOOP10; JAMA2002-GCA; ARD2022-GCA |
| Attacks 15 min to 3 h (`ha_duration`), one-sided (`headache_side`), red or watering eye or runny nose on that side (`ha_eye_autonomic`), wakes from sleep (`ha_wakes_from_sleep`) | cluster | migraine (duration) | ICHD-3 3.1 |
| Attacks 4 h to 3 days, throbbing, nausea, light or sound sensitivity, worse with routine activity, aura (`ha_duration`, `headache_features`, `ha_sound`, `ha_activity_worse`, `aura_present`) | migraine | tension-type | ICHD-3 1.1, 1.2; JAMA2006-HA (POUND) |
| Pressing, band-like (`ha_pressing_band`); not worse with activity | tension-type | migraine | ICHD-3 2 |
| Painkillers on ≥ 15 days a month (`analgesic_days_month`); daily headache | medication overuse | — | ICHD-3 8.2 |

### 3.3 Abdominal pain (dahiliye, and by C11 gastroenteroloji and genel_cerrahi; draft `ddx_abdominal_pain.yaml`)

Common: gastroenteritis, dyspepsia or peptic ulcer, constipation or functional pain, biliary colic,
cystitis, renal colic. Can't-miss: appendicitis, acute pancreatitis, bowel obstruction, ectopic pregnancy,
symptomatic or ruptured aortic aneurysm, mesenteric ischaemia (cholangitis and diverticulitis serious).

| Feature (item) | Raises | Lowers | Source |
|---|---|---|---|
| Right lower (`abd_location`, LR 7.3-8.5); periumbilical then right lower (`abd_migration`, LR 3.2); anorexia (`abd_anorexia`, LR 1.3) | appendicitis | appendicitis when no migration | JAMA1996-APP; WSES 2020 |
| Right upper (`abd_location`), to the right shoulder (`abd_radiation`), after fatty meals (`abd_after_fatty_meal`), jaundice (`abd_jaundice`), dark urine or pale stool (`abd_dark_urine`) | biliary (cholangitis with jaundice) | — | JAMA2003-CHOL; TG18 |
| Epigastric (`abd_location`), to the back (`abd_radiation`), daily alcohol (`alcohol_use`), vomiting | pancreatitis (back also aneurysm) | — | ACG 2024 |
| Better with food (`abd_food_relief`), epigastric, blood or black stool (`blood_vomit_stool`) | peptic disease | — | expert |
| Vomiting (`abd_vomiting`) with no gas or stool (`abd_no_stool_gas`), distension (`abd_distension`), previous surgery (`previous_surgery`) | obstruction | obstruction when no vomiting | AEM2013-SBO |
| Flank (`abd_location`), loin to groin (`abd_radiation`), red urine (`abd_red_urine`), colicky (`pain_frequency`) | renal colic | — | EAU urolithiasis 2024 |
| Suprapubic, burning (`urination_change`, LR 1.5), frequency (`polyuria`, 1.8), fever | cystitis / pyelonephritis | — | JAMA2002-UTI |
| Frequent watery stool (`abd_diarrhoea`) | gastroenteritis | appendicitis, obstruction | expert |
| Woman 12-55: late period (`abd_period_late`), vaginal bleeding (`abd_vaginal_bleeding`), pregnancy possible (`pregnancy`) | ectopic pregnancy | ectopic (small weight) when pregnancy denied; impossible for men or over 55 | NICE NG126 |
| Fainting or near-fainting (`abd_faint`, **proposed red flag**); sudden severe (`abd_sudden_severe`, red flag); age ≥ 65; male | aneurysm, ectopic (fainting); mesenteric ischaemia (sudden, age) | — | ESVS AAA 2024; ESVS mesenteric 2017 |
| Left lower (`abd_location`), fever, age ≥ 65 | diverticulitis | — | WSES diverticulitis 2020 |

### 3.4 Fever (adult) and child fever (specification only; next round)

- **Adult** (dahiliye, enfeksiyon_hastaliklari). Common: viral respiratory infection, urinary infection,
  pneumonia, gastroenteritis, skin infection. Can't-miss: sepsis, meningitis, endocarditis, and in Türkiye
  brucellosis and tuberculosis as easily missed. Features to add: rigors; confusion or drowsiness (sepsis,
  red flag candidate); localising symptoms (cough with sputum, dysuria and flank pain, red hot skin, sore
  throat, diarrhoea, severe headache); raw milk or unpasteurised cheese, or work with animals
  (brucellosis); night sweats and weight loss (tuberculosis, lymphoma; `night_sweats` and `weight_loss`
  exist in gogus_hastaliklari and dahiliye); known valve disease, injected drugs or recent dental work
  (endocarditis); recent travel; immunosuppression or chemotherapy (neutropenic fever, red flag
  candidate); recent hospital stay or antibiotics. Existing: `fever_present`, `fever_max`, `fever_days`.
  Sources: NICE sepsis guidance (NG51 and its 2024 successor for people aged 16 and over; edition to
  verify at sign-off); the national brucellosis guideline of the Turkish Ministry of Health (edition to
  verify); ESC 2023 endocarditis guidelines (Eur Heart J 2023;44:3948-4042).
- **Child** (pediatri). Common: viral infection, otitis media, gastroenteritis, urinary infection,
  pneumonia. Can't-miss: meningitis and sepsis (red flags exist: under three months, lethargy, breathing,
  dehydration, seizure, stiff neck, non-fading rash), Kawasaki disease (fever ≥ 5 days with red eyes, red
  lips, rash, swollen hands or feet), septic arthritis (not using a limb). Features to add, per the NICE
  traffic-light table: fever days; poor feeding; fewer wet nappies; not using a limb or not bearing weight;
  red eyes, cracked lips, swollen hands or feet; pain or smell on passing urine; fast breathing; ear pulling
  (`ear_pain` exists). Also the child's **weight** (dosing; pharmacist). Source: NICE NG143 (2019,
  updated 2021).

### 3.5 Breathlessness (gogus_hastaliklari, kardiyoloji; specification only)

Common: asthma, COPD exacerbation, heart failure, respiratory infection, anaemia, deconditioning or
anxiety. Can't-miss: PE, pneumothorax, ACS, severe asthma, tamponade. Features to add: onset (sudden: PE,
pneumothorax; days: infection, heart failure; months: COPD, interstitial disease, anaemia); orthopnoea and
waking breathless at night (heart failure; LR about 2.2 and 2.6, and prior heart failure about 5.8 in
JAMA 2005;294:1944-56); wheeze, triggers (allergen, exercise, cold air), night or early-morning cough and
day-to-day variability (asthma); pack-years (COPD; `smoking_years`, `smoking_per_day` exist in
kardiyoloji); bilateral ankle swelling (heart failure; `leg_swelling` exists) versus one leg (PE); pleuritic
pain; fever and sputum (`sputum` exists); haemoptysis (`coughing_blood` red flag exists); known heart or
lung disease. Sources: ESC heart failure 2021 (Eur Heart J 2021;42:3599-3726); GINA 2024; GOLD 2025; ESC
PE 2019; BTS pleural 2023; ATS dyspnoea statement (Am J Respir Crit Care Med 2012;185:435-52).

### 3.6 Back pain (ortopedi, fiziksel_tip_rehabilitasyon, beyin_cerrahisi; specification only)

ortopedi already screens cauda equina (`saddle_anaesthesia`, `bladder_bowel_change`,
`weakness_progressive`), infection and malignancy flags (`fever`, `weight_loss`, `cancer_history`,
`night_pain`) and morning stiffness. Common: non-specific mechanical pain, radiculopathy, spinal stenosis.
Can't-miss: cauda equina, fracture, malignancy, infection, aortic aneurysm (referred), and inflammatory
back pain (axial spondyloarthritis) as easily missed. Features to add: pain below the knee in one leg
(radiculopathy); leg pain on walking eased by sitting or bending forward (stenosis); minor trauma with
age > 70, osteoporosis or long-term steroids (fracture); injected drugs or immunosuppression (infection);
onset before 45, lasting > 3 months, better with exercise and not with rest, waking in the second half of
the night (inflammatory back pain); age > 60 with abdominal pulsation or pain (aneurysm). Sources: NICE
NG59 (2016, updated 2020); ACP 2017 (Ann Intern Med 2017;166:514-30); red flags for malignancy and
fracture, systematic review (BMJ 2013;347:f7095); ASAS inflammatory back pain criteria (Ann Rheum Dis
2009;68:784-8); the national suspected cauda equina pathway of the NHS GIRFT programme (2023).

### 3.7 Urinary symptoms (uroloji, dahiliye, nefroloji; specification only)

Common: cystitis, prostatic enlargement (lower urinary tract symptoms), overactive bladder, urethritis.
Can't-miss: pyelonephritis or urosepsis, urinary retention (red flag exists), visible haematuria from
cancer, testicular torsion (red flag exists), obstructed infected kidney. Features to add: dysuria,
frequency and urgency with no vaginal discharge (cystitis; vaginal discharge lowers it, LR 0.3, and the
combination of dysuria and frequency without discharge raises it strongly; JAMA2002-UTI); fever, rigors,
flank pain (pyelonephritis); visible blood in urine at ≥ 45 (cancer pathway, NICE NG12); weak stream,
straining, nocturia (prostatic; IPSS); new partner or urethral discharge (urethritis); recurrent
infections; pregnancy; male sex (complicated infection). Sources: EAU urological infections 2024; EAU
non-neurogenic male LUTS 2024; NICE NG12 (2015, updated 2023); JAMA2002-UTI.

### 3.8 Obstetric and gynaecology visits (kadin_dogum; draft `ddx_obgyn.yaml`)

- **Not pregnant.** The reason for the visit (`gyn_visit_reason`: bleeding, pelvic pain, discharge,
  fertility, contraception, check-up). Abnormal bleeding pattern (`gyn_bleeding_pattern`: heavy, long,
  intermenstrual, postcoital, postmenopausal; pads a day; dizziness or fatigue) maps onto the FIGO
  PALM-COEIN classification (Int J Gynecol Obstet 2018;143:393-408) and the cancer pathway for
  postmenopausal bleeding (NICE NG12, YELLOW staff note proposed). Pelvic pain with periods, with
  intercourse (endometriosis), with fever or offensive discharge (pelvic inflammatory disease, YELLOW
  candidate). Contraception and last cervical screening. Can't-miss to add next round: ovarian torsion
  (sudden severe one-sided lower abdominal pain with vomiting; red flag candidate) and ectopic pregnancy
  (late period, bleeding, pain; covered in 3.3).
- **Pregnant.** The four signed red flags stay (bleeding, severe abdominal pain, reduced movements, fluid
  leak). Proposed: pre-eclampsia symptoms (`obs_severe_headache_vision`, `obs_upper_abdominal_pain`,
  `obs_sudden_swelling`) as a YELLOW with a staff note to measure blood pressure (NICE NG133, 2019,
  updated 2023); the clinician decides at sign-off whether any should be RED. Previous caesarean. Rh:
  `anti_d_received` for an Rh-negative pregnant patient (EHR partner blood group and Coombs block).
- **EHR block.** LMP, active pregnancy, G/P/A/D&C/ectopic/living, partner's blood group: see section 1.

### 3.9 Deterministic selection rule

Implemented in `onvizit_protocols.ddx` (prototype, off) and tested in `tests/test_ddx.py` and
`tests/properties/test_ddx_scorer_properties.py`.

**Score.** For an active complaint set (its `applies_when` holds on confirmed answers), the score of
diagnosis *d* is

    s_d = prior_d + Σ_{f fired} w_{f,d}

where a feature *f* fires when its predicate holds on the **confirmed** answers and `w` is a signed
natural-log likelihood ratio (0 when absent). Predicates may use only `eq`, `in`, `contains` and the
numeric comparisons; `not`, `ne`, `answered` and the value "unknown" are rejected when the weights load,
because each could be true for an item that was never answered. An absent, "Bilmiyorum" or "not
understood" item therefore never fires anything: **unasked is never negative (P9)**, and a pertinent
negative needs an explicit confirmed "no" (for example `cp_f_not_pleuritic`). Only confirmed answers are
read (**P2**); pending story facts do not count.

**Attention.** `α_d = softmax(s)_d × b^[d is can't-miss]`, renormalised, with `b = cant_miss_boost`
(draft 3). It says how much a diagnosis matters for choosing the next question; it is never shown and is
not a probability anyone reads.

**Discrimination of an unasked item *i*.**

    D(i) = Σ_{f reads i} Σ_d α_d · | w_{f,d} − Σ_e α_e w_{f,e} |

the attention-weighted mean absolute deviation of each feature's weights: large when the answer would move
the currently likely (or dangerous) diagnoses apart, zero when the item reads no feature of an active set.
It is an information-gain-like proxy. A full expected information gain (as `decision_model.py` computes)
needs `P(answer | diagnosis)` for every cell, which history-taking studies rarely publish; they publish
likelihood ratios. When the clinicians have signed sensitivities, the complaint sets can be expressed as
`decision.v1` tables and use the existing EIG code; `ddx.v0` is the LR-based bridge. Known limitation: D
ignores how often a feature is present, so a rare feature with large weights scores high; a signed
`p_present` per feature would fix that in v1.

**Pick.** `pick(candidates, answers, priority)`:

1. Only items of the engine's candidate slice are considered; the result is a member or `None` (**P3**;
   `None` falls back to the decision model, the rank plan, the live ranker and static order).
2. **Priority items** (red flags, items a RED rule reads, urgent mentions) in the slice win, first in
   incoming order, whatever their score: the scorer never moves a red flag behind anything (**P6**).
3. Otherwise the highest D, ties in slice order, if D ≥ `min_score`.
4. **Recommended wiring:** only within the head tier of the slice (T0, then T1, then T2), so the scorer
   reorders *within* required questions and within optional ones but never lets an optional question
   overtake a required one (section 3.11 shows why).
5. The pick and a trace with item ids and numbers only (`Ranking.trace()`, no diagnosis ids) are written
   into `question_presented`, as the decision model does, so replay never recomputes it (**P15**). The
   functions are pure, read no clock and do not depend on dict order (property-tested).
6. It never stops T0/T1 questions (**P8**). A settle rule for T2 (stop when the top attention mass is high
   and no item is informative) can reuse `decision_model.settled`'s guards; not in the prototype.

**Lane order when switched on:** urgent mentions and red flags → DDx scorer (when a complaint set is
active) → decision model → rank plan → live ranker → static order.

**Open decision (owner).** Pending story facts do not count in the prototype (strict P2). The decision model
already lets pending facts *order* questions (never triage or the summary). Letting them steer the DDx
ordering too would make the story count sooner; it needs an explicit owner decision and a P2 note.

### 3.10 What the clinician sees: no diagnosis names (recommended)

Options considered:

| Option | What the doctor sees | Assessment |
|---|---|---|
| A. Ranked differential with scores | "ACS 34 %, pericarditis 21 %, …" | Patient-specific diagnostic output: software intended to provide information used to take decisions for diagnosis is at least class IIa under EU MDR 2017/745 Annex VIII Rule 11 (IIb or III where a wrong decision could cause serious deterioration or death, as for chest pain); Türkiye's Medical Device Regulation (Tıbbi Cihaz Yönetmeliği, 2021) transposes the MDR. MDCG 2019-11 treats software that interprets patient data to give a diagnostic indication as a device. The US 2022 clinical decision support guidance likewise treats a patient-specific list or ranking of diagnoses, especially in time-critical settings, as device software. Uncalibrated weights would present false precision, and the list would anchor the clinician (automation bias). **Rejected.** |
| B. Unranked list of diagnoses "to consider" | "Consider: ACS, pericarditis, PE" | Still a patient-specific diagnostic suggestion (same classification argument), still anchoring, and contradicts the booth's rule that it gives no diagnosis. **Rejected.** |
| C. Features relevant to the differential, no names | Under Öykü: "Öne çıkan yanıtlar (hasta beyanı)": confirmed positives ("Derin nefes ya da öksürükle artan ağrı", "Yatınca artan, öne eğilince azalan ağrı") and confirmed negatives ("Nefesle artmıyor (hasta Hayır dedi)"); unasked items under "Sorulmadı" | Organises what the patient said, the way a good HPI does; every line is the patient's own confirmed answer in neutral words. No diagnosis, rank or score. **Recommended.** |

The prototype supports only C: `relevant_features()` returns the feature id, its neutral staff label, the
items it read and whether it is a confirmed negative, never a diagnosis id, name or score. The weights
loader rejects a staff label that names a differential (whole-word match on ids and names) or uses
diagnostic wording (`tanı`, `teşhis`, `şüphe`, `olası`, `muhtemel`, `ayırıcı`). Diagnosis names exist only
in the weights file for reviewers. The patient never sees any of it; the patient summary is unchanged.

Caveats for regulatory review (not legal advice): even option C and the hidden ordering are part of the
booth's logic, and the booth's RED/YELLOW triage is already the function most likely to bring it under
medical-device rules. The intended-purpose statement, risk file and clinical evaluation should describe
the question-ordering logic whichever option is chosen; ask the hospital's regulatory adviser to confirm
the qualification before production use. The scorer is rule-based (no machine learning), which keeps it
outside most of the EU AI Act's definitions, but the device question stands on its own.

### 3.11 Simulated effect, and the budget

Same simulation as 2.3 but with no story relation, the draft packs composed onto the signed ones
(`tests/test_ddx.py::_compose`), and optional answers "no" (or the last option) unless the case says
otherwise. "Position" is the question number at which the key
discriminator was asked; "—" means never.

| Case (story) | Order | Questions | Key discriminators (position) |
|---|---|---|---|
| kardiyoloji, man 34, pleuritic and positional pain after a viral illness | static | 34 | `cp_pleuritic` 27, `cp_positional` —, `cp_fever_cough` — |
| | DDx, any tier | 43 | 20, 30, 17 |
| | DDx, head tier only | 34 | 19, —, — |
| noroloji, woman 67, new headache, jaw claudication, visual change | static | 39 | `ha_jaw_claudication` 32, `vision_change` 37, `ha_pattern_change` 26 |
| | DDx, any tier | 45 | 22, 23, 25 |
| | DDx, head tier only | 39 | 18, 19, 20 |
| dahiliye, woman 24, right lower pain that migrated, late period | static | 38 | `abd_location` 27, `abd_migration` 28, `abd_vaginal_bleeding` 34, `abd_period_late` 35 |
| | DDx, any tier | 46 | 15, 16, 30, 31 |
| | DDx, head tier only | 38 | 15, 16, 22, 23 |

Readings:

- Within the head tier the scorer asks the discriminators of the likely and the dangerous diagnoses
  roughly ten questions earlier at no extra length.
- Letting it pick across tiers asks optional items before required ones and makes the session longer
  (P8 then forces every T1 anyway): hence the head-tier wiring.
- Even so, the drafts as proposed add 4 to 8 required questions (34-39 against 30 today), and the T2
  common-cause discriminators (positional, reflux, palpation) are never reached because the core uses the
  budget. The additions are acceptable only together with **core shortening (C12)**: one combined
  past-history multi-choice where a department already has `heart_history` or `chronic_conditions`; skip
  `pain_score` when `severity` already scored the pain; skip `pain_sites` when the complaint set fixes the
  site; let the story fill more (it already fills many core items); and, later, take blood group, height
  and past history from the hospital record for returning patients when an integration exists.
- Tiers in the drafts follow that rule: T0 for the proposed red flags, T1 for discriminators of can't-miss
  diagnoses, T2 for discriminators between common causes (ordered by the scorer, cut by the budget).

## 4. Staff view aligned to the examination page

### 4.1 Sections

A new staff-only projection (Turkish; never in the patient summary or the signed document) with one block
per EHR field in the page's order, each with a copy button, built only from confirmed answers, with told
but unconfirmed facts marked "Hasta anlattı (doğrulanmadı)" as today and unasked items as "Sorulmadı"
(never "Hayır", P9). The mapping is drafted in
[`ehr_map.yaml`](../../content/ddx/ehr_map.yaml):

1. **Yakınma**: `chief_complaint`.
2. **Yakınma başlangıç**: number and unit (from `onset_amount`/`onset_unit`, else the bucket follow-up;
   12 months or more shown in years), else the bucket text.
3. **Öykü**: the HPI paragraph (4.2), then "Öne çıkan yanıtlar (hasta beyanı)" (positives),
   "Sorulup 'Hayır' dediği" (confirmed negatives), "Sorulmadı" (what the booth could not ask).
4. **Özgeçmiş**: Hastalıklar / Ameliyatlar / Alerjiler / İlaçlar (lexicon-parsed names) / Soy geçmiş /
   Alışkanlıklar (smoking with pack-years as today, alcohol).
5. **Düşme riski**: Evet / Hayır / Sorulmadı with the chosen reasons.
6. **Geçmiş gebelik**: G, P, A, D&C, ektopik, yaşayan in that order; a staff-only consistency note when
   gravida is less than parity + abortions + ectopics (+1 if pregnant now); the booth never corrects it.
7. **Son adet tarihi**: the date (session date − `lmp_days_ago`) and "X hafta Y gün"; "Adetler kesilmiş"
   when `periods_stopped` = yes.
8. **Aktif gebelik**: Evet only when `pregnancy` and `pregnancy_confirmed` are both yes; "Olası
   (doğrulanmamış)" otherwise when possible or unknown; Hayır.
9. **Ağrısı var mı?** 10. **Boy, kilo, BMI** ("beyan"). 11. **Diyabet** (with treatment). 12. **Beyan
   edilen kan grubu**. 13. **Baba kan grubu** (with anti-D for an Rh-negative pregnant patient).

Vitals, examination note, diagnoses, Coombs, treatment and plan get no block: the booth does not touch
them. The existing handoff rows (RED trigger, story red flags, conflicts, concerns, medicines, prompts)
stay above these blocks.

### 4.2 Öykü paragraph (deterministic)

Built in a fixed order from confirmed answers with one signed Turkish template per item or feature; no
model writes it. Sketch with invented example values (not a patient):

> 58 yaşında erkek hasta. Yakınma 3 gün önce başlamış. Göğüste baskı ya da sıkışma tarzında, sol kola
> yayılan, yürürken ya da merdiven çıkarken gelen ve dinlenince birkaç dakikada geçen ağrı tarif ediyor;
> ağrı genellikle 5 dakika sürüyor, şiddeti 6/10. Eşlik eden: eforla nefes darlığı. Sorulup "Hayır"
> dediği: dinlenirken 20 dakikadan uzun ağrı, soğuk terleme, bayılma, derin nefesle artan ağrı.
> Sorulmadı: bacaklarda şişlik.

Rules: only confirmed answers (told facts appear only in the separate "doğrulanmadı" list); a negative
only for an explicit "Hayır"; "Bilmiyorum" stated as such; the patient's own words for free text;
numbers with units as the summary renders them today; no interpretation, no diagnosis words. The
templates are staff text and need clinician sign-off like the existing staff notes.

## 5. Migration plan

| Phase | Change | Kind | Sign-off |
|---|---|---|---|
| 0 (this branch) | Gap report, drafts in `content/proposals/ddx-depth/`, `ddx.py` prototype behind `ONVIZIT_DDX_SCORER` (off), tests | Docs, draft content, code; no behaviour change | None needed to merge; nothing is live |
| 1 | EHR-aligned staff view (4.1), onset date and LMP date computation, G/P/A consistency note, fall-risk Evet/Hayır derivation, HPI paragraph builder (4.2) | Code (services/api staff view, protocols summary helpers); no pack hash changes | Clinician: HPI templates, block titles, consistency note text (staff text, as SIGNOFF.md "staff text and UI strings") |
| 2 | EHR items: tiers C1-C5, C7; `ddx_ehr_core` items (onset counts, `pregnancy_confirmed`, `periods_stopped`, `periods_regular`, `diabetes_treatment`, `high_cholesterol`, `alcohol_use`, `anti_d_received`); `smoking` into the core (C6); per-department tier support for C4/C5 (small DSL change) | Pack edits in `content/packs` (new hashes), new TTS clips, DSL/compiler change for per-department tiers | Clinician: every item, wording, option, tier, trigger. Pharmacist: `weight_kg` (dosing), `diabetes_treatment`, `alcohol_use`. Translators plus clinician: en/ar/ru of every new or changed text (i18n sign-off) |
| 2b | Core shortening C12 and budget review C13 | Pack edits | Clinician |
| 3 | Complaint feature items: `ddx_chest_pain`, `ddx_headache`, `ddx_abdominal_pain`, `ddx_obgyn`; C8-C11 | Pack edits | Clinician: items, wording, tiers. **Triage changes, explicit sign-off:** proposed red flags `cp_abrupt_tearing`, `ha_thunderclap`, `ha_fever_stiff_neck`, `abd_faint` (RED rules, scripts, unknown-answer YELLOW rules); proposed YELLOW rules `y_abd_obstruction_pattern`, `y_abd_possible_pregnancy`, `y_obs_preeclampsia_symptom`, `y_gyn_postmenopausal_bleeding`, `y_gyn_bleeding_symptomatic` and their staff notes. Decision tables (`content/decision/*.yaml`) need new rows for the new items if the decision model stays on (signed tables) |
| 4 | Weights: `ddx_weights.yaml` reviewed and moved to a signed location with `status: signed` and a `signoff` record; scorer wired after red flags, head tier only, pick and trace in `question_presented`; shadow mode first (compute and record the scorer's pick, keep the current pick) on the eval patients, then on | Code (services/api lane) and signed content | Clinician: every prior, weight, staff label and `cant_miss` flag; the head-tier rule; the option-C display. Regulatory adviser: intended purpose and qualification before production |
| 5 | Fever, child fever, breathlessness, back pain, urinary sets (3.4-3.7); ovarian torsion | As phases 3 and 4 | As phases 3 and 4 (pharmacist for child weight) |

Checks at each phase: the existing property suite (P1-P15) over the changed packs, the content tests
(language, one question per screen, red flags with rules and scripts), `evals/` scripted patients with the
same triage before and after except where a new red flag is intended, and the simulation of section 3.11
to confirm the session length.

## 6. Open questions for the owner

1. Should pending story facts order DDx questions (3.9, open decision)?
2. Which of the proposed red flags should be RED, which YELLOW (3.1-3.3, 3.8)?
3. Acceptable session length: keep the 30-question cap and shorten the core (recommended), or raise it?
4. Is there, or will there be, a read interface to the hospital record (blood group, height, past history
   of returning patients) so the booth can skip what is already known?
5. Confirm option C (no diagnosis names for clinicians) with the hospital's regulatory adviser.

## 7. References

Short keys used in the tables and in `ddx_weights.yaml`:

- [JAMA2005-CPHx] Value and limitations of chest pain history in the evaluation of patients with suspected
  acute coronary syndromes. JAMA 2005;294:2623-9 (PMID 16304077).
- [JAMA1998-MI] Is this patient having a myocardial infarction? JAMA 1998;280:1256-63 (PMID 9786377).
- [JAMA2015-ACS] Does this patient with chest pain have acute coronary syndrome? JAMA 2015;314:1955-65
  (PMID 26547467).
- [JAMA2002-AD] Does this patient have an acute thoracic aortic dissection? JAMA 2002;287:2262-72.
- [Circ2011-ADDRS] Sensitivity of the aortic dissection detection risk score. Circulation 2011;123:2213-8.
- [TH2000-PE] Derivation of a simple clinical model to categorize patients' probability of pulmonary
  embolism. Thromb Haemost 2000;83:416-20.
- [SMW2008-CP] Chest pain in daily practice: occurrence, causes and management. Swiss Med Wkly
  2008;138:340-7.
- [EJGP2009-CP] Chest pain in primary care: epidemiology and pre-work-up probabilities. Eur J Gen Pract
  2009;15:141-6.
- [Neurology2019-SNNOOP10] Red and orange flags for secondary headaches in clinical practice: SNNOOP10
  list. Neurology 2019;92:134-44.
- [CMAJ2017-SAH] Validation of the Ottawa Subarachnoid Hemorrhage Rule in patients with acute headache.
  CMAJ 2017;189:E1379-85.
- [JAMA2006-HA] Does this patient with headache have a migraine or need neuroimaging? JAMA
  2006;296:1274-83.
- [JAMA1999-MEN] Does this adult patient have acute meningitis? JAMA 1999;282:175-81.
- [JAMA2002-GCA] Does this patient have temporal arteritis? JAMA 2002;287:92-101.
- [ARD2022-GCA] 2022 ACR/EULAR classification criteria for giant cell arteritis. Ann Rheum Dis
  2022;81:1647-53.
- [JAMA1996-APP] Does this patient have appendicitis? JAMA 1996;276:1589-94.
- [JAMA2003-CHOL] Does this patient have acute cholecystitis? JAMA 2003;289:80-6.
- [AEM2013-SBO] Adult small bowel obstruction. Acad Emerg Med 2013;20:528-44.
- [JAMA2002-UTI] Does this woman have an acute uncomplicated urinary tract infection? JAMA
  2002;287:2701-10.

Guidelines: AHA/ACC 2021 chest pain (Circulation 2021;144:e368-e454); ESC 2023 acute coronary syndromes
(Eur Heart J 2023;44:3720-3826); ESC 2024 chronic coronary syndromes (Eur Heart J 2024;45:3415-3537); ESC
2024 peripheral arterial and aortic diseases; ESC 2019 acute pulmonary embolism (Eur Heart J
2020;41:543-603); ESC 2015 pericardial diseases (Eur Heart J 2015;36:2921-64); BTS pleural disease 2023
(Thorax 2023;78 Suppl 3); ACG GERD 2022 (Am J Gastroenterol 2022;117:27-56); ICHD-3 (Cephalalgia
2018;38:1-211); NICE CG150 headaches (2012, updated 2021); ACEP clinical policy on acute headache (Ann
Emerg Med 2019;74:e41-e74); WSES appendicitis 2020 (World J Emerg Surg 2020;15:27); Tokyo Guidelines 2018
for cholecystitis and cholangitis (J Hepatobiliary Pancreat Sci 2018;25); ACG acute pancreatitis 2024 (Am
J Gastroenterol 2024;119:419-37); EAU urolithiasis 2024; EAU urological infections 2024; NICE NG126
ectopic pregnancy and miscarriage (2019, updated 2023); ESVS 2024 abdominal aorto-iliac aneurysms (Eur J
Vasc Endovasc Surg 2024;67:192-331); WSES diverticulitis 2020 (World J Emerg Surg 2020;15:32); ESVS 2017
mesenteric disease (Eur J Vasc Endovasc Surg 2017;53:460-510); ACR Appropriateness Criteria, acute
nonlocalized abdominal pain; NICE NG143 fever in under 5s; NICE NG133 hypertension in pregnancy; NICE
NG12 suspected cancer; NICE NG59 low back pain; FIGO PALM-COEIN (Int J Gynecol Obstet 2018;143:393-408);
ESC heart failure 2021; GINA 2024; GOLD 2025.

Regulation: EU MDR 2017/745, Annex VIII Rule 11; MDCG 2019-11 (qualification and classification of
software); Türkiye Tıbbi Cihaz Yönetmeliği (2021); US FDA, Clinical Decision Support Software, guidance
(2022).

Every number in the drafts must be checked against its primary source at sign-off; rows marked `expert`
have no published likelihood ratio and are a starting point for the clinician, not evidence.
