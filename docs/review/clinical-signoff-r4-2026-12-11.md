# Clinical sign-off proposal after simulation rounds 5 and 6, 2026-12-11 (proposal only)

**Decisions recorded: revision 8 of [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md), 2026-12-11.**
On the clinical owner's instruction (2026-12-11), the pharmacist, the clinician and Vivax Teknoloji signed
every row as its "Evidence favours" option, recorded by `Vivax Teknoloji`. A row was built only where that
option, with the row's proposed text, fully determines what to build (text and translations, shape, tier,
rule or no rule): A14 (a), B2 and C4, each marked "Approve (revision 8)". A15 and C2 favour today's
behaviour and are marked "Keep as today". D2 is not adopted (unsafe). Every other row is marked "Open:"
with the choice it still lacks; an open row is not signed. The text below is the proposal as it was
written; only the Decision lines were filled in.

**Status at writing: proposal. Nothing in this document was signed or approved.** Nothing in `content/packs/`,
`content/decision/`, `content/lexicon/`, `content/phrases/`, the code or the tests was changed. Every
row waits for the decision of the person who signs it (clinician, pharmacist or Vivax Teknoloji, on the
clinical owner's instruction). Each row ends with an "Approve / Change / Reject" line, and every box is
empty on purpose.

This is round 4 of the clinical sign-off. It follows the layout of
[clinical-signoff-r3-2026-12-11.md](clinical-signoff-r3-2026-12-11.md) (r3) and collects:

1. **The r3 rows that stayed open.** Revision 7 of [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md)
   built the r3 rows that had one proposal. It left open every row that asks the owner to choose or to set
   a value: A1a, A2, A3, A5b, A5c, A6a-A6d, B1a-B7, C1g, C2-C5, F1 and F2 (46 rows). Each is proposed again
   here, updated with what rounds 5 and 6 showed. Where r3 offered options, the options are kept and an
   **Evidence favours** line says which one the simulation evidence points to. That line is a reading of
   the evidence, not a decision.
2. **New items from round 5** ([sim-review-r5-2026-12-11.md](sim-review-r5-2026-12-11.md)): the
   sweat/breath split (R5-M1), `cp_relief_rest`, child neck stiffness, a child non-blanching rash red flag,
   vaccination status, a DKA/HHS screen (R4-M6, R5-M5, R5-M10) and the new staff texts (R5-M1, R5-M5,
   R5-M9). The medicine-lexicon entry from R5-M7 is included for the pharmacist.
3. **New items from round 6** (`docs/review/sim-review-r6-2026-12-11.md`, on branch
   `claude/sim-review-r6`, not yet on main): `deny_cues` for red flags (R6-M2a), `cp_radiation`
   laterality (R6-M7), the foot option (r3 A6d, R6-M7), the noroloji and ortopedi dedupe covers (R6-M9),
   the TIA event-time staff label (R6-M8) and the staff-only verbatim note for an abstained red-flag reply
   (R6-M2b).

## Ground rules of this proposal

- **Evidence is synthetic.** Every quote is a reply from a simulated patient in the review documents. No
  real patient data is used, and no patient is named; personas are P1-P7 as in the reviews. Quotes are
  copied as the reviews wrote them (ASCII Turkish and dialect kept).
- **No clinical fact is invented.** A row cites a guideline only by a name that already appears in the
  `sources` of the department's `content/decision/*.yaml`, and only for what that guideline is generally
  known to say. Thresholds, ages and rule levels are left to the owner. Where a reason is the reviewers'
  own, it is quoted and marked as such.
- **Translations.** Every pack has English, Arabic and Russian files (`content/packs/i18n/`), so every new
  or changed patient text has an en/ar/ru draft. They are AI drafts and need a native-speaking clinician's
  review (`draft: true`, `signoff: null` until then). Staff-only text is Turkish only and is never
  translated. Cue words in decision tables are never shown or spoken, so they have no translation.
- **Turkish style.** New patient text follows the pack style: short, spoken, polite "-nız" forms, one
  question per item, no slashes or parentheses (the booth reads them aloud), and words that elderly
  patients and dialect speakers use ("nefesiniz daraldı", "ensesi sertleşti").
- **Numbers.** A new rule threshold carries the packs README marker `"TODO: requires clinical sign-off"`
  until the owner sets and records it. Input bounds (`min`/`max`) may be plain numbers.
- **Code status.** Main is at `f1f3b5f` (#68). Since r3, main gained #64 and #66 (revision 7 built),
  #67 (R5-C1 red-flag cue beats a denial; R5-M2 correction guard; R5-M3 own words beside a relative) and
  #68 (R5-C2 relative's list entries, R5-M4 weight lost as body weight, R5-m12 dizziness as head site).
  Round 6 ran on `f1f3b5f`. A note on r5: its "New context" paragraph says all 82 r3 rows were signed.
  Revision 7 records that 46 of them stayed open; this document follows revision 7.

## Who signs what

| Part | Signs | Covers |
| --- | --- | --- |
| I | Clinician | Questions, red flags, triage rules, decision tables, protocol questions that change the record or triage |
| II | Pharmacist | Medicine items in the packs and the medicine lexicon |
| III | Vivax Teknoloji | Patient-web copy and staff-only text |

A row that needs a second signer says so on a **Co-sign** line. Within each part the safety-critical rows
come first.

## Counts

| Part · section | Rows | From r3 (open) | New (r5) | New (r6) |
| --- | --- | --- | --- | --- |
| I.A Red flags and urgent screens | 16 | 11 | 4 | 1 |
| I.B Department question gaps | 22 | 19 | 2 | 1 |
| I.C Question shape and options | 9 | 8 (and the shared A6 question) | 0 | 0 |
| I.D Decision-table dedupe | 2 | 0 | 0 | 2 |
| I.E Protocol questions | 2 | 2 | 0 | 0 |
| **Part I, clinician** | **51** | | | |
| II.P Medicine items | 5 | 3 | 2 | 0 |
| **Part II, pharmacist** | **5** | | | |
| III.S Staff-only text | 6 | 0 | 4 | 2 |
| III.U Patient-web copy | 3 | 3 | 0 | 0 |
| **Part III, Vivax Teknoloji** | **9** | | | |
| **Total** | **65** | 46 + 1 shared question | 12 | 6 |

r6 lists the foot option (r3 A6d) among its items; it is counted once, as an r3 row (C4).

## Contents

- [Part I. Clinician](#part-i-clinician)
  - [A. Red flags and urgent screens](#a-red-flags-and-urgent-screens)
  - [B. Department question gaps](#b-department-question-gaps)
  - [C. Question shape and options](#c-question-shape-and-options)
  - [D. Decision-table dedupe](#d-decision-table-dedupe)
  - [E. Protocol questions](#e-protocol-questions)
- [Part II. Pharmacist](#part-ii-pharmacist)
- [Part III. Vivax Teknoloji](#part-iii-vivax-teknoloji)
  - [S. Staff-only text](#s-staff-only-text)
  - [U. Patient-web copy](#u-patient-web-copy)
- [Not proposed here](#not-proposed-here)
- [Cross-reference: r3 id to r4 id](#cross-reference-r3-id-to-r4-id)
- [How to sign](#how-to-sign)

Id convention: a bare id (A1, P4, S1) is a row of this document. An r3 row is written "r3 B1d". Finding
ids: "r5 R5-M1" is round 5 finding R5-M1, "r6 R6-M2" is round 6, "r5 P3" is round 5 persona P3.

---

# Part I. Clinician

## A. Red flags and urgent screens

Any RED choice below means `red_flag: true`, T0 or T1, never `multi_choice`, a `red_rules` entry to the
department's existing RED script, and (where the pack has one) an entry in `y_red_flag_unknown`. P6
("Red-flag coverage is 100 %: every red-flag item for the active department and complaint modules is
answered (or the session is RED) before the stop rule can fire.") covers a new red flag only once its
module is active, so a red flag behind a trigger is screened only for patients who open that trigger.

### A1. Split `cp_sweat_breath` into cold sweat and breathlessness (new, r5 R5-M1)

- **Pack · item:** `content/packs/kardiyoloji.yaml` · `cp_sweat_breath` (red flag, T0, module
  `chest_pain`), rules `r_cp_sweat_breath` and `y_red_flag_unknown`, precedence
  `{before: cp_sweat_breath, after: cp_trigger}`; `content/decision/kardiyoloji.yaml` likelihood
  `cp_sweat_breath`; `content/packs/i18n/{en,ar,ru}/kardiyoloji.yaml`.
- **Current text:** "Göğüs ağrınızla birlikte soğuk ter ya da nefes darlığı oldu mu?" Label: "Göğüs
  ağrısıyla terleme veya nefes darlığı".
- **Problem:** one red-flag item asks two findings. A reply that denies one and affirms the other was read
  as "no". r5 P1: "ter yok. nefesim biraz kesiliyi merdivende" was recorded `cp_sweat_breath = Hayır`
  (probe `('no', needs_check)`), while the same patient's `exertional_dyspnea` was Evet, so the record
  contradicts itself. Red flags answered in questioning are not re-shown at the end check, so the patient
  cannot fix it there. r6: "Better: 'ter yok ama nefesim daralıyor' → yes by cue. The split item still
  needs owner sign-off." The cue path helps only when the patient's words match a cue.
- **Proposed text (tr):**
  - `cp_cold_sweat`: "Göğüs ağrınızla birlikte soğuk soğuk terlediğiniz oldu mu?" Label: "Göğüs ağrısıyla
    soğuk ter".
    - en: "Along with the chest pain, have you broken out in a cold sweat?" Label: "Cold sweat with chest
      pain".
    - ar: "هل تصبّب منكم عرق بارد مع ألم الصدر؟" Label: "عرق بارد مع ألم الصدر".
    - ru: "Был ли у Вас холодный пот вместе с болью в груди?" Label: "Холодный пот при боли в груди".
  - `cp_breathless`: "Göğüs ağrınızla birlikte nefesiniz daraldı ya da kesildi mi?" Label: "Göğüs
    ağrısıyla nefes darlığı".
    - en: "Along with the chest pain, did you feel short of breath, or as if your breath was cut off?"
      Label: "Breathlessness with chest pain".
    - ar: "هل شعرتم بضيق في التنفس أو كأن نفسكم انقطع مع ألم الصدر؟" Label: "ضيق تنفس مع ألم الصدر".
    - ru: "Вместе с болью в груди Вам становилось трудно дышать или не хватало воздуха?" Label: "Одышка
      при боли в груди".
- **Shape (owner chooses):**
  - [ ] (a) Split. Both items `yes_no`, T0, `red_flag: true`, module `chest_pain`, section
    `warning_signs`, both after `cp_trigger`. Rule for `cp_cold_sweat`: [ ] RED (as today) [ ] YELLOW.
    Rule for `cp_breathless`: [ ] RED (as today) [ ] YELLOW. Both join `y_red_flag_unknown`.
    `cp_sweat_breath`, its rule and its translations are removed; the decision table gets two likelihood
    rows in place of one (numbers set by the clinician; table version bump).
  - [ ] (b) Keep the combined item. The reader keeps the interim rule from R5-M1 (a half-denial with a
    breath word is a checked yes; code, no sign-off) and staff see the conflict label S6.
- **Evidence favours:** (a). The half-denial was read "no" in rounds 4 and 5. Round 6 caught one wording
  by cue, which shows the reader can be patched one phrase at a time, but the item still holds two
  findings.
- **Source:** ESC 2023 Guidelines for the management of acute coronary syndromes (cold sweat and
  breathlessness are both associated symptoms of an acute presentation).
- **Safety effect:** with (a) and both RED, triage is as today: either finding gives RED. The difference
  is that a half-denial no longer becomes "no". P6: two red flags in `chest_pain` instead of one, so one
  more T0 question for every chest-pain patient. Choosing YELLOW for either item lowers today's
  escalation for that finding.
- **If not adopted:** a half-denied red flag can still be recorded "no" when the words miss the cue list,
  with no end-check correction. S6 is then the only safety net.
- **Code:** nothing beyond the pack and the table for (a); `item_vocab` cue stems move from
  `cp_sweat_breath` to the two items.
- **Decision:** Open: the clinician's likelihood numbers for `cp_cold_sweat` and `cp_breathless` in `content/decision/kardiyoloji.yaml` (option (a) replaces one likelihood row with two, "numbers set by the clinician"). The split, the texts and RED for both (as today, with `y_red_flag_unknown`) are determined; nothing is built until the numbers are set.

### A2. `deny_cues` for `cp_rest_20min` (new, r6 R6-M2a)

- **Table · item:** `content/decision/kardiyoloji.yaml`, new top-level list `deny_cues` (a new table
  field: `decision_model.validate_table` and the reader in `understand.py` must accept it), for the red
  flag `cp_rest_20min` (kardiyoloji, T0, module `chest_pain`).
- **Current:** #67 makes a red flag with no alert cue abstain (`episodic`) when a "no" comes with any
  other content (`_red_flag_mixed`). `cp_rest_20min` has no alert cues in the table.
- **Problem:** a clear denial that describes the stable pattern costs a turn. r6 P1, to "Göğüs ağrınız
  dinlenirken başladı ve 20 dakikadan uzun sürdü mü?": "yok. merdivende geliyi, durunca geciyi bes
  dakkada" → abstain `episodic` (probe confirms); a second turn was needed. r6: "the behaviour is safe
  (never a wrong no), so keep the principle."
- **Proposed rule:**
  `deny_cues: [{items: [cp_rest_20min], cues: ["durunca gec", "dinlenince gec", "oturunca gec", "dinlenince azal", "durunca azal"]}]`
  (ASCII-folded word prefixes, as for alert cues). Semantics the owner approves with the list:
  1. A deny cue only supports a "no" the reader already found. It never turns a "yes" or an abstention for
     another reason into "no".
  2. A cue whose word is negated by a suffix or by a following negation does not count ("durunca
     geçmiyor", "dinlenince geçmedi", "durunca da geçmez" all fail). This matters because "gecmiyor"
     starts with the prefix "gec".
  3. If any clause says the flag's own finding ("20 dakika", "yarım saat", "geçmedi", "dinlenirken
     başladı", "otururken başladı"), the reply still abstains.
  4. The answer stays `needs_check`, so the patient sees "Yani: Hayır, doğru mu?".
- **Not proposed:** "merdivende" (in the r6 list). A clause such as "merdivende başladı, oturdum,
  geçmedi" names the stairs and still describes pain that did not settle; the stairs word alone should not
  support a "no". Not proposed for `vision_change` either: in the pack it is not a red flag (it carries the
  YELLOW rule `y_vision_change`), and the P2 aura reply belongs to A16 and S2.
- **Translations:** none (cues are never shown or spoken).
- **Source:** ESC 2024 Guidelines for the management of chronic coronary syndromes (pain brought on by
  exertion that settles within minutes of rest is the stable pattern); ESC 2023 ACS guideline (prolonged
  pain at rest is the acute pattern the red flag screens for).
- **Owner chooses:** [ ] adopt with this cue list and semantics [ ] adopt with a changed list (write it)
  [ ] keep #67's abstention only.
- **Safety effect:** P6 unchanged (the red flag is still asked and answered). The risk is a cue that is
  too broad and lets a "no" through from a patient who had rest pain; the semantics above are the guard.
  Any later cue list for another red flag is a new sign-off.
- **If not adopted:** safe, but each such reply costs a turn ("dedim ya" fatigue), and the stable-pattern
  words are not kept. B1 (`cp_relief_rest`) would give those words a home either way.
- **Code:** waiting: the table field, the validator, the reader branch and evals with the r6 sentence.
- **Decision:** Open: no favoured option (adopt this cue list and its semantics, adopt a changed list, or keep #67's abstention only).

### A3. Child neck stiffness: `child_stiff_neck` (new, r5 R5-M10)

- **Pack · item:** new item, placement (owner chooses): [ ] `content/packs/pediatri.yaml` (pediatri
  sessions only) [ ] `content/packs/common_cocuk.yaml` (every child session, all departments).
- **Current:** no neck item for children. The adult `enfeksiyon_hastaliklari` pack has the red flag
  `fever_stiff_neck`.
- **Problem:** r5 P5 (4-year-old, 3 days of fever to 39, ear pulling): "No ear, rash, neck or vaccine
  question (signed r3 B2a-B2h; neck and vaccines not proposed)." r6 P5: "No ear, rash, neck or vaccine
  item (B2a-h open; neck and vaccines need sign-off)." No persona reply asked for it.
- **Proposed text (tr):** "Ateşiyle birlikte çocuğunuzun ensesi sertleşti mi, yani başını öne eğmekte
  zorlanıyor mu?" Label: "Ateşle ense sertliği" (the adult label). Built on the signed adult wording
  "ense sertliği, yani başınızı öne eğerken zorlanma".
  - en: "Along with the fever, has your child's neck become stiff, so that bending the head forward is
    hard?" Label: "Fever with a stiff neck".
  - ar: "مع الحمّى، هل صارت رقبة طفلكم متيبّسة بحيث يصعب عليه ثني رأسه إلى الأمام؟" Label: "حمّى مع تيبّس
    الرقبة".
  - ru: "Вместе с температурой появилось ли у ребёнка напряжение шеи, так что ему трудно наклонить голову
    вперёд?" Label: "Температура с напряжением шеи".
- **Shape (owner chooses):** `yes_no`, T0, section `warning_signs`. Asked: [ ] when `child_fever = yes`
  (new trigger and module, like `t_fever_signs` in the adult pack) [ ] in every child session. Rule:
  [ ] RED `r_child_stiff_neck` → `s_red_child` [ ] YELLOW [ ] none. Unknown answer: [ ] a new YELLOW
  `y_child_red_flag_unknown` (common_cocuk has none today) [ ] no rule.
- **Source:** NICE NG143 Fever in under 5s (neck stiffness is a red feature in its traffic-light table);
  NICE NG240 Meningitis (bacterial) and meningococcal disease (in the enfeksiyon_hastaliklari sources).
- **Safety effect:** a new red flag; P6 covers it for every child whose trigger opens it. One more T0
  question per febrile child; more RED sessions are possible.
- **If not adopted:** a febrile child is screened for lethargy, breathing, dehydration and seizure only;
  meningism is not asked.
- **Code:** nothing beyond the pack. Red flags are never filled from the story.
- **Decision:** Open: no favoured option: placement (`pediatri.yaml` or `common_cocuk.yaml`), when it is asked (`child_fever = yes` or every child session), the rule (RED, YELLOW or none) and the unknown-answer rule.

### A4. Child non-blanching rash: `child_non_fading_rash` (new, r5 R5-M10)

- **Pack · item:** new item, same placement choice as A3: [ ] `pediatri.yaml` [ ] `common_cocuk.yaml`.
- **Current:** none for children. Adult red flag `enfeksiyon_hastaliklari` · `fever_non_fading_rash`:
  "Ateşinizle birlikte, üzerine bastırınca solmayan morumsu bir döküntü var mı?"
- **Problem:** r5 R4-M6 row: "Not in r3: … a non-blanching rash red flag". r3 B2e (plain new rash, row
  B16 here) said the child equivalent is the owner's call. r5 and r6 P5: rash not asked.
- **Proposed text (tr):** "Ateşiyle birlikte çocuğunuzda, üzerine bastırınca solmayan morumsu bir
  döküntü var mı?" Label: "Ateşle solmayan morumsu döküntü".
  - en: "Along with the fever, does your child have a purplish rash that does not fade when you press on
    it?" Label: "Fever with a purple rash that does not fade".
  - ar: "مع الحمّى، هل لدى طفلكم طفح أرجواني لا يختفي عند الضغط عليه؟" Label: "حمّى مع طفح أرجواني لا
    يختفي".
  - ru: "Вместе с температурой есть ли у ребёнка багровая сыпь, которая не бледнеет при надавливании?"
    Label: "Температура с багровой сыпью, которая не бледнеет".
  - Optional help text ([ ] add [ ] leave out): "Döküntünün üzerine bir bardağı bastırın. Bardağın altında
    renk kaybolmuyorsa, döküntü solmuyor demektir." en "Press a glass against the rash. If the colour does
    not fade under the glass, the rash does not fade." ar "اضغطوا كوبًا زجاجيًا على الطفح. إذا لم يختفِ
    اللون تحت الكوب، فهذا يعني أن الطفح لا يختفي." ru "Прижмите к сыпи стеклянный стакан. Если цвет под
    стаканом не исчезает, значит, сыпь не бледнеет." The glass test is not named in the listed sources;
    the help text is the owner's call.
- **Shape (owner chooses):** `yes_no`, T0, section `warning_signs`. Asked: [ ] when `child_fever = yes`
  [ ] in every child session [ ] only after B16 `rash = yes` (then B16 must be T0 or T1). Rule: [ ] RED
  `r_child_non_fading_rash` → `s_red_child` [ ] YELLOW.
- **Source:** NICE NG143 (non-blanching rash is a red feature); NICE NG240.
- **Safety effect:** a new red flag, covered by P6 when its trigger opens. "Only after rash = yes" makes
  the red flag depend on a non-red item and narrows coverage; the other two placements do not.
- **If not adopted:** the child pack has no petechial-rash screen; the adult pack does.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: placement, when it is asked (`child_fever = yes`, every child session, or after B16 `rash = yes`), the rule (RED or YELLOW) and whether the glass-test help text is added.

### A5. DKA/HHS screen after the new-diabetes pattern (new, r5 R5-M5)

- **Pack · item:** `content/packs/dahiliye.yaml` ([ ] also `endokrinoloji.yaml`), module
  `hyperglycaemia` proposed in B8 (r3 B5d), opened by `polyuria = yes` or `polydipsia = yes` (B6, B7).
- **Current:** none. r3 B5d: "Not proposed here: the round 2 DKA/HHS screen (vomiting, abdominal pain,
  rapid breathing, confusion) … [ ] add it as a separate proposal."
- **Problem:** r5 P7 (polyuria, polydipsia, 6 kg loss) and r6 P7 were GREEN with no staff hint. r5
  R5-M5: "**Not in r3:** a DKA/HHS screen".
- **Shape (owner chooses):**
  - [ ] (a) One combined item `hyperglycaemia_danger`: "Son günlerde kusma, hızlı hızlı nefes alma ya da
    aşırı uyku hâli oldu mu?" This repeats the two-findings-in-one shape that A1 and R5-C1 found unsafe
    (a denial of one part read as "no").
  - [ ] (b) Separate items, reusing what dahiliye already asks (`abdominal_pain`, T0; `digestive_symptoms`
    option `vomiting`, T2):
    - `rapid_breathing`: "Son günlerde hızlı hızlı ya da derin derin nefes aldığınız oldu mu?" Label:
      "Hızlı ya da derin nefes alma". en "In the last few days, have you been breathing fast or very
      deeply?" Label "Fast or deep breathing". ar "هل كنتم تتنفسون بسرعة أو بعمق شديد في الأيام
      الأخيرة؟" Label "تنفس سريع أو عميق". ru "В последние дни Вы дышали часто или очень глубоко?" Label
      "Частое или глубокое дыхание".
    - `drowsy_confused`: "Son günlerde kendinizi aşırı uykulu ya da kafanız karışık hissettiniz mi?"
      Label: "Aşırı uyku hâli ya da kafa karışıklığı". en "In the last few days, have you felt very drowsy
      or muddled?" Label "Very drowsy or muddled". ar "هل شعرتم في الأيام الأخيرة بنعاس شديد أو بتشوّش في
      التفكير؟" Label "نعاس شديد أو تشوّش". ru "В последние дни Вы чувствовали сильную сонливость или
      спутанность мыслей?" Label "Сильная сонливость или спутанность".
    - If (b), [ ] raise `digestive_symptoms` to T1 inside the module, or [ ] add `dka_vomiting` "Son bir iki
      günde kustunuz mu?" (en "In the last day or two, have you vomited?" / ar "هل تقيأتم في اليوم أو
      اليومين الأخيرين؟" / ru "Была ли у Вас рвота за последние день-два?"), because a T2 item can be dropped
      by budget.
  - Tier: [ ] T0 [ ] T1. Rule: [ ] none (record only) [ ] YELLOW [ ] RED, over a combination the owner
    writes (for example the pattern items plus any one danger item).
- **Evidence favours:** (b). Rounds 4-6 show the reader losing half of a combined item (R4-M5, R5-M1,
  R5-C1).
- **Source:** ADA Standards of Care in Diabetes 2025 (in the dahiliye and endokrinoloji sources), section on
  hyperglycaemic crises.
- **Safety effect:** with RED, new red flags behind the `hyperglycaemia` trigger; P6 covers them only when
  B6 or B7 is "yes". Depends on B6/B7: without them the screen has no trigger.
- **If not adopted:** a patient with the new-diabetes picture is screened only by A13's YELLOW (if
  adopted); signs of a crisis are not asked.
- **Code:** nothing beyond the pack.
- **Decision:** Open: (b) separate items is favoured, but the tier (T0 or T1), the rule (none, YELLOW or RED, and over which combination), the vomiting route (raise `digestive_symptoms` to T1 or add `dka_vomiting`) and the `endokrinoloji.yaml` placement are not chosen; it also needs B6/B7 as its trigger.

### A6. Back pain: `saddle_anaesthesia` (r3 B1d)

Shared for A6-A11: `content/packs/ortopedi.yaml`, module `back_pain` (opened by `pain_location = back`).
The pack has `bladder_bowel_change` (RED), `leg_weakness` (YELLOW) and `night_pain`. Sources for the whole
group: NICE NG59 Low back pain and sciatica in over 16s (screen for specific causes such as cancer,
infection and cauda equina) and the GIRFT 2023 National Suspected Cauda Equina Syndrome Pathway. Shared
r5/r6 evidence: r5 P3 (52M truck driver, sciatica, right foot numbness): "Outcome yes, screen incomplete. No
saddle, fever, weight-loss, cancer or progressive-weakness question"; r6 P3: "Night pain at 52 with no
fever, weight-loss or cancer question (B1a-c, open). Numbness merged with weakness (B1f, open)."

- **Proposed text (tr):** "Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma var mı?"
  Label: "Apış arasında uyuşma".
  - en: "Is there new numbness between your legs or in the area you sit on?" Label: "Numbness in the saddle
    area".
  - ar: "هل يوجد خدر جديد بين الفخذين أو في المنطقة التي تجلسون عليها؟" Label: "خدر في منطقة العجان".
  - ru: "Есть ли новое онемение между ног или в области, на которой Вы сидите?" Label: "Онемение в области
    промежности".
- **Tier / rule:** [ ] T0 [ ] T1 · [ ] none [ ] YELLOW [ ] RED
- **Evidence favours:** rounds 5 and 6 show the gap twice; they do not bear on tier or rule.
- **Safety effect:** a new screen next to `bladder_bowel_change`. With RED it is a new red flag in
  `back_pain`, covered by P6 whenever `pain_location = back`. The table alert cue "eyer" already points at
  `bladder_bowel_change`.
- **If not adopted:** cauda equina is screened only by the bladder/bowel question.
- **Code:** nothing beyond the pack. The cue fill maps "uyuş" to `leg_weakness` today; it must not fill
  this item (red flags are never filled from text).
- **Decision:** Open: the tier (T0 or T1) and the rule (none, YELLOW or RED); the evidence does not bear on either.

### A7. Back pain: `weakness_progressive` (r3 B1e)

- **Proposed text (tr):** "Bacağınızdaki güçsüzlük gittikçe artıyor mu?" Asked when `leg_weakness = yes`.
  Label: "Artan bacak güçsüzlüğü".
  - en: "Is the weakness in your leg getting worse?" Label: "Leg weakness getting worse".
  - ar: "هل يزداد الضعف في ساقكم سوءًا؟" Label: "ضعف متزايد في الساق".
  - ru: "Слабость в ноге постепенно усиливается?" Label: "Нарастающая слабость в ноге".
- **Tier / rule:** [ ] T0 [ ] T1 · [ ] none [ ] YELLOW [ ] RED
- **Evidence favours:** as A6. It depends on A8: the item should follow weakness, not numbness.
- **Safety effect:** with RED, a red flag behind `leg_weakness = yes` (P6 covers it once that answer opens
  it). Today P3's numbness answered `leg_weakness`, so without A8 the follow-up would be asked of
  numbness too.
- **If not adopted:** progression of a motor deficit is not recorded.
- **Code:** nothing beyond the pack.
- **Decision:** Open: the tier (T0 or T1) and the rule (none, YELLOW or RED); it also follows A8, which is open.

### A8. Back pain: split `leg_weakness` ("güçsüzlük ya da uyuşma") (r3 B1f)

- **Pack · item:** `ortopedi.yaml` · `leg_weakness`, new `leg_numbness`; rule `y_leg_weakness`.
- **Current text:** "Bacaklarınızda güçsüzlük ya da uyuşma var mı?" Label: "Bacakta güçsüzlük veya
  uyuşma".
- **Proposed text (tr):**
  - `leg_weakness`: "Bacaklarınızda güçsüzlük var mı?" Label: "Bacakta güçsüzlük". en "Do you have weakness
    in your legs?" / ar "هل تشعرون بضعف في ساقيكم؟" / ru "Есть ли у Вас слабость в ногах?"; labels "Leg
    weakness" / "ضعف في الساق" / "Слабость в ногах".
  - `leg_numbness` (new): "Bacaklarınızda ya da ayaklarınızda uyuşma var mı?" Label: "Bacakta ya da ayakta
    uyuşma". en "Do you have numbness in your legs or feet?" / ar "هل تشعرون بخدر في ساقيكم أو قدميكم؟" / ru
    "Есть ли у Вас онемение в ногах или стопах?"; labels "Numbness in the legs or feet" / "خدر في الساق أو
    القدم" / "Онемение в ногах или стопах".
- **Rule (owner chooses):** [ ] `y_leg_weakness` fires on either item (today's behaviour) [ ] on weakness
  only [ ] separate rules
- **Evidence:** r2 m2 "sag ayak uyusuyo dedim ya" (numbness read for the weakness item); r5 P3 and r6 P3:
  YELLOW came from `leg_weakness = yes` for a reported numbness; r6: "Numbness merged with weakness".
- **Evidence favours:** the split itself (both rounds show the merge). Rounds 5 and 6 do not say whether
  P3 also had weakness, so they do not bear on the rule box.
- **Safety effect:** with "either item", triage is unchanged. With "weakness only", numbness alone no
  longer gives YELLOW.
- **If not adopted:** staff cannot tell a motor deficit from a sensory one in the record.
- **Code:** waiting: `item_vocab.py` puts "uyus" under `leg_weakness`; it would move to `leg_numbness`.
- **Decision:** Open: the split is favoured, but the rule box is not chosen (`y_leg_weakness` on either item, on weakness only, or separate rules).

### A9. Back pain: `fever` (r3 B1a)

- **Proposed text (tr):** "Bel ağrınızla birlikte ateşiniz var mı, ya da son günlerde ateşlendiniz mi?"
  Label: "Bel ağrısıyla ateş". `yes_no`.
  - en: "Along with your back pain, do you have a fever, or have you had a fever in the last few days?"
    Label: "Fever with back pain".
  - ar: "هل لديكم حرارة مع ألم أسفل الظهر، أو أُصبتم بالحمى في الأيام الأخيرة؟" Label: "حمى مع ألم أسفل
    الظهر".
  - ru: "Есть ли у Вас температура вместе с болью в пояснице, или поднималась ли она в последние дни?"
    Label: "Температура при боли в пояснице".
- **Tier / rule:** [ ] T0 [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED
- **Evidence favours:** as A6.
- **Safety effect:** new screen; escalation only through the rule box. A T2 choice can be dropped by budget
  (P8).
- **If not adopted:** spinal infection is not screened in ortopedi.
- **Code:** nothing beyond the pack; "ateş mafi" is a no (#54).
- **Decision:** Open: the tier (T0, T1 or T2) and the rule (none, YELLOW or RED).

### A10. Back pain: `weight_loss` (r3 B1b)

- **Proposed text (tr):** "Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi?" (the dahiliye text,
  signed there). Label: "İstemeden kilo kaybı".
  - en/ar/ru: the dahiliye translations: "In the last few months, have you lost weight without trying?" /
    "هل فقدتم وزنًا في الأشهر القليلة الماضية دون أن تحاولوا ذلك؟" / "За последние несколько месяцев Вы
    похудели, не стараясь этого?"
- **Tier / rule:** [ ] T0 [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED
- **Evidence favours:** as A6.
- **Safety effect:** new screen; escalation only through the rule box.
- **If not adopted:** a cancer pointer is not asked in ortopedi.
- **Code:** nothing beyond the pack. Note R5-M4 (#68): the weight-loss amount must not be read as body
  weight; that guard is code and is in main.
- **Decision:** Open: the tier (T0, T1 or T2) and the rule (none, YELLOW or RED).

### A11. Back pain: `cancer_history` (r3 B1c)

- **Proposed text (tr):** "Daha önce size kanser olduğu söylendi mi?" Label: "Daha önce kanser".
  - en: "Have you ever been told that you have or had cancer?" Label: "Cancer in the past".
  - ar: "هل قيل لكم من قبل إنكم مصابون بالسرطان أو أُصبتم به؟" Label: "سرطان سابق".
  - ru: "Говорили ли Вам когда-нибудь, что у Вас есть или был рак?" Label: "Рак в прошлом".
  - Optional help ([ ] add [ ] leave out), reusing the signed `self_harm_thoughts` help: "Yanıtınızı
    yalnızca sizinle ilgilenecek sağlık ekibi görür." en "Only the care team looking after you will see
    your answer." ar "لن يرى إجابتكم إلا الفريق الصحي الذي سيعتني بكم." ru "Ваш ответ увидит только
    медицинская команда, которая будет Вами заниматься."
- **Tier / rule:** [ ] T0 [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED
- **Evidence favours:** as A6.
- **Safety effect:** new screen; a sensitive question asked aloud in a booth.
- **If not adopted:** cancer history is recorded only if the patient volunteers it, and #63 drops a
  relative's cancer by design.
- **Code:** nothing beyond the pack.
- **Decision:** Open: the tier (T0, T1 or T2), the rule (none, YELLOW or RED) and whether the help text is added.

### A12. Chest pain: `cp_crescendo` (r3 A5b)

- **Pack · item:** `content/packs/kardiyoloji.yaml` · `cp_crescendo` (new), module `chest_pain`.
- **Proposed text (tr):** "Son haftalarda göğüs ağrınız eskisinden daha sık ya da daha az zorlanınca
  gelmeye başladı mı?" Label: "Son haftalarda artan göğüs ağrısı".
  - en: "In recent weeks, has your chest pain started coming more often, or with less effort than before?"
    Label: "Chest pain getting worse in recent weeks".
  - ar: "في الأسابيع الأخيرة، هل صار ألم صدركم يأتي أكثر من قبل، أو مع جهد أقل من قبل؟" Label: "ألم صدر
    يزداد في الأسابيع الأخيرة".
  - ru: "За последние недели боль в груди стала возникать чаще или при меньшей нагрузке, чем раньше?"
    Label: "Боль в груди усиливается в последние недели".
- **Shape (owner chooses):** `yes_no`. Tier: [ ] T0 [ ] T1. Rule: [ ] none [ ] YELLOW [ ] RED (then
  `red_flag: true`, a `red_rules` entry to `s_red_cardiac`, never skippable).
- **Evidence:** r5 P1 (68M exertional angina): "No crescendo question (signed r3 A5b, not live)" (r5's
  "signed" is corrected by revision 7: the row is open). r6 P1: "Stable exertional pattern, no rest pain
  over 20 min, no syncope." No persona reply asks for it.
- **Evidence favours:** the simulated patient had a stable pattern, so rounds 5 and 6 do not bear on the
  rule box.
- **Source:** ESC 2023 ACS guideline (new-onset or worsening angina is part of the unstable presentation).
- **Safety effect:** depends on the rule box. With RED, a new red flag in `chest_pain` under P6.
- **If not adopted:** the booth cannot tell stable from worsening angina; both reach YELLOW through
  `y_chest_pain_exertion`.
- **Code:** nothing beyond the pack.
- **Decision:** Open: the tier (T0 or T1) and the rule (none, YELLOW or RED); the evidence does not bear on the rule box.

### A13. Dahiliye: YELLOW `y_hyperglycaemia_pattern` with a staff note (r3 B5f)

- **Pack · item:** `dahiliye.yaml`, new `yellow_rules` entry `y_hyperglycaemia_pattern` when `polyuria`
  (B6), `polydipsia` (B7) and `weight_loss` are all "yes" ([ ] or when two of the three are yes).
- **Staff note text (tr, staff only):** [ ] "Kapiller kan şekeri" [ ] "Çok idrar, çok su içme ve kilo
  kaybı: kapiller kan şekeri".
- **Evidence:** r5 P7 GREEN ("Under-triage by clinical judgement, but correct under today's signed
  packs"); r6 P7 GREEN again ("Not dangerous, under-triaged by design (B5f, open)"). r5: P7's weight loss
  was told in the story and asked again.
- **Owner also chooses:** `weight_loss` is T2 in dahiliye and can be dropped by budget (P8), so an
  all-three rule may not fire: [ ] raise `weight_loss` to T1 [ ] rule on polyuria and polydipsia only.
- **Evidence favours:** a rule that does not need `weight_loss` to be asked, or a T1 `weight_loss`; in r5
  the weight loss came from the story, not from the T2 item.
- **Source:** ADA Standards of Care in Diabetes 2025 (polyuria, polydipsia and weight loss are the classic
  symptoms of hyperglycaemia).
- **Safety effect:** more YELLOW sessions in dahiliye; no RED.
- **If not adopted:** the new-diabetes picture stays GREEN with no staff prompt.
- **Code:** waiting: a `yellow_rules` entry has only `id` and `when` (`dsl.py` `YellowRule`); a staff note
  needs a new field (e.g. `staff_note_tr`) and the handoff/summary to show it. Decision tables never touch
  triage, so this must be a pack rule.
- **Co-sign:** Vivax Teknoloji for the staff note wording.
- **Decision:** Open: the favoured line names two alternatives (a rule that does not need `weight_loss`, or a T1 `weight_loss`); all three vs two of three, and the staff note wording (two options), are not chosen; the `yellow_rules` staff-note field does not exist yet.

### A14. GI after RED: one haemodynamic line (r3 B6)

- **Pack · item:** `dahiliye.yaml` and `gastroenteroloji.yaml` (RED `r_blood_vomit_stool`).
- **Current:** RED moves the session to the RED screen on the same turn (P10); nothing is asked after it.
- **Proposed (owner chooses):**
  - [ ] (a) Staff only: a static handoff prompt on RED from these two packs: "Ayağa kalkınca baş dönmesi ya
    da bayılma: hastaya sorun". No patient text, Turkish only (`staff_view.handoff`).
  - [ ] (b) A patient item asked before the red flag (it cannot come after it): `orthostatic_dizziness`
    "Ayağa kalktığınızda başınız dönüyor ya da gözünüz kararıyor mu?" Label: "Ayağa kalkınca baş dönmesi".
    en "When you stand up, do you feel dizzy or does your vision go dark?" / ar "عندما تقفون، هل تشعرون
    بدوار أو يظلم نظركم؟" / ru "Когда Вы встаёте, кружится ли голова или темнеет в глазах?"; labels
    "Dizziness on standing" / "دوار عند الوقوف" / "Головокружение при вставании".
- **Evidence:** r5 P4 (74F melena, aspirin plus an NSAID): "The handoff lacks age, sex, orthostatic
  dizziness and a bleeding-risk line"; "P4 never got to tell her dizziness" (story cut at RED). r6 P4:
  "The handoff lacks age, sex and a haemodynamic line (B6)". In both rounds the RED fired on the first
  question after the story.
- **Evidence favours:** (a). Rounds 5 and 6 show the bleeding red flag firing at question 1; (b) would put
  a question in front of it.
- **Source:** ESGE 2021 Endoscopic diagnosis and management of nonvariceal upper GI hemorrhage (in the
  gastroenteroloji sources): haemodynamic status, including syncope, is part of the first assessment.
- **Safety effect:** (a) none on the patient flow; (b) one more question before the bleeding red flag for
  every patient in these departments.
- **If not adopted:** staff start the RED with no prompt about haemodynamic symptoms.
- **Code:** (a) waiting: `staff_view.handoff` adds the line; (b) nothing beyond the pack.
- **Co-sign:** Vivax Teknoloji for the wording of (a).
- **Decision:** Approve (revision 8)

### A15. `severe_bleeding`: skip after `blood_vomit_stool = no` when the complaint is not trauma (r3 A3)

- **Pack · item:** `content/packs/common.yaml` · `severe_bleeding` (red flag), applied in the two packs
  that have `blood_vomit_stool`: `dahiliye.yaml` and `gastroenteroloji.yaml`.
- **Current text:** "Şu anda vücudunuzun herhangi bir yerinde durmayan bir kanama var mı?" (unchanged).
  `why_tr` (C1a, signed): "Bu soruyu herkese soruyoruz, acil bir durumu kaçırmamak için." `order_last`
  (E1, signed) asks it last.
- **Proposed (structural):** a pack condition on the red flag, e.g. a new item field
  `ask_when: {not: {all: [{item: blood_vomit_stool, eq: "no"}, <not trauma>]}}`. "Not trauma" needs one
  of:
  - [ ] add `recent_injury` to both packs with the ortopedi wording "Bu şikâyet bir düşme, çarpma ya da
    kazadan sonra mı başladı?" (en/ar/ru reuse the ortopedi translations: "Did this start after a fall, a
    knock or an accident?" / "هل بدأت هذه الشكوى بعد سقوط أو ارتطام أو حادث؟" / "Это началось после
    падения, удара или несчастного случая?")
  - [ ] treat every dahiliye and gastroenteroloji complaint as non-trauma (no new item)
  - [ ] do not make the red flag conditional; keep E1's ordering and C1a's `why_tr` only
- **P6 amendment needed** in [docs/contracts/safety-properties.md](../contracts/safety-properties.md).
  Proposed: "… before the stop rule can fire, except a red-flag item whose pack `ask_when` condition,
  read over confirmed answers only, is false. Such an item shows as not asked, never as a negative (P9)."
- **Evidence:** r5 R4-m11: "'ne alakası' in P1, P2, P3 and P5. The why-asked path worked every time." r6
  m4: "The bleeding screen still feels irrelevant in every non-trauma persona, even with `why_tr`"; r6
  R5-m9 row: "All 7 patients still asked it or objected ('ne alakası var')."
- **Evidence favours:** keeping the screen unconditional. The objections in rounds 5 and 6 came mostly
  from kardiyoloji (P1), noroloji (P2), ortopedi (P3) and pediatri (P5). None of these packs has
  `blood_vomit_stool`, so A15 as scoped would not remove their objection. It would only change dahiliye and
  gastroenteroloji sessions. The evidence speaks to experience only; no round shows the screen catching or
  missing a bleed.
- **Safety effect:** a universal red flag is no longer asked of some dahiliye and gastroenteroloji
  patients; a patient bleeding elsewhere who answered "no" to blood in vomit or stool is not screened. P6
  must be amended.
- **If not adopted:** every patient keeps answering the bleeding screen; the objection stays.
- **Code:** waiting: `ask_when` does not exist (`dsl.py` `Item` is strict); the engine and the P6 property
  test need the condition.
- **Decision:** Keep as today (revision 8): the favoured option keeps the bleeding screen unconditional (E1's ordering and C1a's `why_tr` only); no `ask_when`, P6 unchanged.

### A16. Headache aura: `aura_present` and `aura_type` (r3 B3e)

- **Pack · item:** `content/packs/noroloji.yaml`, module `headache`.
- **Proposed text (tr):**
  - `aura_present` (`yes_no`): "Baş ağrınızdan önce ya da sırasında, gözünüzde zikzak ışıklar ya da bir
    yerinizde uyuşma gibi geçici bir şey oluyor mu?" Label: "Baş ağrısından önce geçici belirti".
    en "Before or during your headache, do you get something that passes, such as zigzag lights in your
    eyes or numbness somewhere?" / ar "قبل الصداع أو أثناءه، هل يحدث لكم شيء مؤقت، مثل أضواء متعرجة في
    العين أو خدر في مكان ما؟" / ru "Бывает ли перед головной болью или во время неё что-то временное,
    например зигзаги света перед глазами или онемение?"; labels "Passing signs before the headache" /
    "علامات مؤقتة قبل الصداع" / "Временные признаки перед головной болью".
  - `aura_type` (`multi_choice`, after "yes"): "Bunlardan hangileri oluyor? Birden fazlasını
    seçebilirsiniz." Options `gorme` "Gözümde ışıklar ya da zikzak çizgiler", `his` "Bir yerimde uyuşma ya
    da karıncalanma", `konusma` "Konuşmakta zorlanma", `diger` "Başka bir şey". Label: "Belirtinin türü".
    en "Which of these happen? You can choose more than one." Lights or zigzag lines in my eyes / Numbness
    or tingling somewhere / Trouble speaking / Something else. ar "أيٌّ من هذه يحدث لكم؟ يمكنكم اختيار أكثر
    من واحد." أضواء أو خطوط متعرجة في عيني / خدر أو تنميل في مكان ما / صعوبة في الكلام / شيء آخر. ru "Что из
    этого бывает? Можно выбрать несколько вариантов." Свет или зигзаги перед глазами / Онемение или
    покалывание / Трудно говорить / Что-то другое.
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW on `his` or `konusma`
- **Evidence:** r5 P2 (29F migraine with aura): "Aura detail, one-sided pain, photophobia and analgesic
  days are not structured." r6 P2: "'Görme değişikliği: Hayır' while the aura is described"; to
  `vision_change`, "cift gorme yok ama … zikzak isiklar simsekler oluyo" abstained, then "yeni degil ki 2
  senedir … kalici bulaniklik yok" gave no, and "The aura is gone from the record."
- **Evidence favours:** T1 over T2 if the aim is that the aura reaches the record; in r6 the T2 group
  items of P2 were re-asked or lost when the AI was down (R6-M1).
- **Source:** ICHD-3 (2018) (aura as fully reversible visual, sensory or speech symptoms).
- **Safety effect:** `his` and `konusma` overlap the red flags `sudden_one_side_weakness` and
  `sudden_speech_difficulty`. Those stay asked directly and first (P6/P9); a "yes" here never replaces them.
  Gives the aura a home so `vision_change = Hayır` no longer stands alone (S2 is the interim).
- **If not adopted:** an aura told by the patient is lost or recorded only as a "no" to a vision question.
- **Code:** nothing beyond the pack.
- **Decision:** Open: T1 is favoured, but the rule box (none, or YELLOW on `his` or `konusma`) is not chosen.

---

## B. Department question gaps

These rows add record items. None changes triage unless a rule box is ticked.

### B1. Chest pain relieved by rest: `cp_relief_rest` (new, r5 R5-M10)

- **Pack · item:** `content/packs/kardiyoloji.yaml` · `cp_relief_rest` (new), module `chest_pain`.
- **Proposed text (tr):** "Göğüs ağrınız durup dinlenince birkaç dakika içinde geçiyor mu?" Label:
  "Dinlenince geçen göğüs ağrısı".
  - en: "When you stop and rest, does your chest pain go away within a few minutes?" Label: "Chest pain that
    goes with rest".
  - ar: "عندما تتوقفون وترتاحون، هل يزول ألم صدركم خلال بضع دقائق؟" Label: "ألم صدر يزول بالراحة".
  - ru: "Когда Вы останавливаетесь и отдыхаете, боль в груди проходит за несколько минут?" Label: "Боль в
    груди проходит в покое".
- **Shape (owner chooses):** `yes_no`. Tier [ ] T1 [ ] T2. Asked [ ] always in `chest_pain` [ ] only when
  `cp_trigger` in [exertion, both]. Rule [ ] none [ ] YELLOW when "no".
- **Evidence:** r5 R4-M6 row: "**Not in r3:** `cp_relief_rest`"; r6 P1: "yok. merdivende geliyi, durunca
  geciyi bes dakkada" (the relief is told but has no item, and it caused the A2 abstention).
- **Source:** ESC 2024 CCS guideline (relief within minutes of rest is part of the description of anginal
  pain).
- **Safety effect:** none without a rule. With A2, the same words support the red-flag "no" and are kept
  here as a pending story fact (P2).
- **If not adopted:** the relief pattern that separates stable from unstable pain is told and lost.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2), when it is asked (always in `chest_pain`, or only when `cp_trigger` is exertion or both) and the rule (none, or YELLOW when "no").

### B2. Chest pain episode duration: `cp_duration` (r3 A5c)

- **Pack · item:** `kardiyoloji.yaml` · `cp_duration` (new), module `chest_pain`.
- **Proposed text (tr):** "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?" `kind: number`, unit
  `dakika`, `min: 0`, `max: 1440`. Label: "Göğüs ağrısının süresi".
  - en: "When your chest pain comes, how many minutes does it usually last?" Label: "How long the chest pain
    lasts".
  - ar: "عندما يأتي ألم الصدر، كم دقيقة يستمر عادةً؟" Label: "مدة ألم الصدر".
  - ru: "Когда начинается боль в груди, сколько минут она обычно длится?" Label: "Сколько длится боль в
    груди".
- **Shape:** tier [ ] T1 [ ] T2. Rule: [ ] none (owner sets any threshold; `cp_rest_20min` holds the
  rest-pain duration red flag).
- **Evidence:** r6 P1 "durunca geciyi bes dakkada" (an episode length the booth has no place for); r1 M4
  "no episode duration".
- **Evidence favours:** T1 if the number should survive budget; rounds 5 and 6 give one stated duration.
- **Safety effect:** none without a rule.
- **If not adopted:** a stated duration is lost.
- **Code:** nothing beyond the pack. Not verified: whether the number reader reads "yarım saat" as 30 or
  "bes dakkada" as 5.
- **Decision:** Approve (revision 8)

### B3. `cp_radiation` laterality (new, r6 R6-M7)

- **Pack · item:** `kardiyoloji.yaml` · `cp_radiation` (`single_choice`, T2, module `chest_pain`);
  `content/decision/kardiyoloji.yaml` likelihood `cp_radiation` (`outcomes: [arm, jaw, back, none]`).
- **Current text:** "Ağrı başka bir yere de vuruyor mu?" Options `arm` "Kola", `jaw` "Çeneye veya boyna",
  `back` "Sırta", `none` "Yayılmıyor".
- **Problem:** r6: "the `cp_radiation` options are arm/jaw only … so 'sol kol' cannot be stored. Left/right
  options need sign-off. The edit correctly kept 'Sol' as a note." Earlier: r3 "bogrum ile sol kol", r2
  "bogrum, bazen sol kol da".
- **Proposed (owner chooses):**
  - [ ] (a) Replace `arm` with `left_arm` "Sol kola" and `right_arm` "Sağ kola", [ ] plus `both_arms` "İki
    kola da". en "To the left arm" / "To the right arm" / "To both arms"; ar "إلى الذراع اليسرى" / "إلى
    الذراع اليمنى" / "إلى الذراعين كلتيهما"; ru "В левую руку" / "В правую руку" / "В обе руки".
  - [ ] (b) Keep "Kola" and add `cp_radiation_arm_side` after `arm`: "Hangi kolunuza?" Options "Sol koluma",
    "Sağ koluma", "İki koluma da". en "Which arm?" Left arm / Right arm / Both arms; ar "أي ذراع؟" الذراع
    اليسرى / الذراع اليمنى / الذراعان كلتاهما; ru "В какую руку?" В левую / В правую / В обе.
  - [ ] (c) Make `cp_radiation` `multi_choice` with the (a) options plus jaw, back and none, text "Ağrı
    başka bir yere de vuruyor mu? Birden fazlasını seçebilirsiniz." en "Does the pain spread anywhere else?
    You can choose more than one." ar "هل ينتشر الألم إلى مكان آخر أيضًا؟ يمكنكم اختيار أكثر من واحد." ru
    "Отдаёт ли боль куда-нибудь ещё? Можно выбрать несколько вариантов."
- **Note:** patients also name two places ("bağrım ile sol kol"); only (c) holds two.
- **Safety effect:** none on triage (no rule reads `cp_radiation`). Any option change edits the signed
  decision table (a new likelihood row; table version bump).
- **If not adopted:** the side stays in a note only.
- **Code:** `narrative_fill._radiation` maps arm/jaw; it would map the side words.
- **Decision:** Open: no favoured option among (a), (b) and (c) (and, for (a), whether `both_arms` is added); a changed outcome list also needs the clinician's likelihood numbers in `content/decision/kardiyoloji.yaml`.

### B4. Smoking pack-years: `smoking_years`, `smoking_per_day` (r3 B4a)

- **Pack · item:** `kardiyoloji.yaml`, after `smoking` in `[current, former]` (new trigger, module
  `smoking_detail`). `smoking` unchanged.
- **Proposed text (tr):**
  - `smoking_years`: "Toplam kaç yıl sigara içtiniz? Bıraktıysanız içtiğiniz yılları sayın." `number`,
    unit `yil`, `min: 0`, `max: 90`. en "In total, for how many years have you smoked? If you have stopped,
    count the years you smoked." / ar "كم سنة دخنتم في المجموع؟ إن كنتم قد أقلعتم، فاحسبوا سنوات التدخين."
    / ru "Сколько лет в общей сложности Вы курите? Если бросили, посчитайте годы, когда курили."
  - `smoking_per_day`: "Günde yaklaşık kaç sigara içiyorsunuz? Bıraktıysanız, o zamanki miktarı
    söyleyin." `number`, unit `tane`, `min: 0`, `max: 100`. en "About how many cigarettes a day do you
    smoke? If you have stopped, say how many you used to smoke." / ar "كم سيجارة تدخنون في اليوم تقريبًا؟
    إن كنتم قد أقلعتم، فاذكروا العدد الذي كنتم تدخنونه." / ru "Сколько сигарет в день Вы примерно курите?
    Если бросили, назовите, сколько курили тогда."
- **Evidence:** r5 P1 "68M Karadeniz dialect, exertional angina, 40-year smoker"; r3 "evet kirk senedur
  iciyrum" lost the years. #56's note keeps "kirk senedur" beside `smoking` meanwhile (D13).
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Evidence favours:** rounds 5 and 6 do not bear on the tier.
- **Source:** ESC 2024 CCS guideline (smoking as a risk factor).
- **Safety effect:** none on triage.
- **If not adopted:** the amount smoked stays a note.
- **Code:** waiting: the staff summary would compute pack-years from the two numbers (formula for the
  owner to confirm).
- **Decision:** Open: the tier (T2 or T1); the pack-years formula is also for the owner to confirm.

### B5. Family history of premature coronary disease (r3 B4b)

- **Proposed text (tr):** "Anne, baba ya da kardeşlerinizden birinde genç yaşta kalp krizi ya da kalp
  damarı hastalığı oldu mu?" Label: "Ailede erken yaşta kalp hastalığı". What "genç yaşta" means is the
  owner's choice; the text can carry an age once set.
  - en: "Has your mother, father, a brother or a sister had a heart attack or heart artery disease at a
    young age?" / ar: "هل أُصيب أحد والديكم أو إخوتكم بنوبة قلبية أو بمرض في شرايين القلب في سن مبكرة؟" /
    ru: "Был ли у Вашей матери, отца, брата или сестры инфаркт или болезнь сосудов сердца в молодом
    возрасте?"; labels "Early heart disease in the family" / "مرض قلب مبكر في العائلة" / "Ранние болезни
    сердца в семье".
- **Placement:** [ ] kardiyoloji item [ ] only as a B11 option
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Evidence:** finding only. Since #63 and #68 a relative's diagnosis is dropped from the patient's own
  record, correctly; it now has no home at all.
- **Evidence favours:** rounds 5 and 6 do not bear on placement.
- **Source:** ESC 2024 CCS guideline (family history of premature cardiovascular disease as a risk factor).
- **Safety effect:** none on triage.
- **If not adopted:** a told family history is dropped.
- **Code:** nothing beyond the pack.
- **Decision:** Open: the placement (kardiyoloji item or only a B11 option), the tier (T2 or T1) and the age that "genç yaşta" means.

### B6. Dahiliye: `polyuria` (r3 B5b)

Shared for B6-B10: `content/packs/dahiliye.yaml` ([ ] also `endokrinoloji.yaml`, which has only `common` and
`common_genel` today). Source: ADA Standards of Care in Diabetes 2025. Shared evidence: r5 P7 (40M, limited
Turkish, polyuria, polydipsia, 6 kg loss, father diabetic): GREEN; "ağız hep kuru olmak" and "çok yemek
yemek, yine kilo gitmek" dropped; r6 P7 GREEN, "blurred vision, dry mouth, father's diabetes" lost
(R5-M8 row).

- **Proposed text (tr):** "Son zamanlarda her zamankinden çok daha sık idrara çıkıyor musunuz?" Label:
  "Çok sık idrara çıkma".
  - en: "Lately, have you been passing urine much more often than usual?" / ar: "هل تتبولون مؤخرًا أكثر
    بكثير من المعتاد؟" / ru: "В последнее время Вы мочитесь намного чаще обычного?"; labels "Passing urine
    very often" / "كثرة التبول" / "Частое мочеиспускание".
- **Relation:** `urination_change` ("Tuvalete çıkarken yanma oluyor mu, ya da çok sık mı tuvalete
  gidiyorsunuz?") asks burning or frequency together. [ ] keep both [ ] narrow `urination_change` to
  burning.
- **Evidence favours:** narrowing, for the same two-findings reason as A1, though `urination_change` reads
  no rule.
- **Tier / rule:** [ ] T1 [ ] T2 · see A13
- **Safety effect:** see A13 and A5 (it opens the `hyperglycaemia` module).
- **If not adopted:** A13 and A5 have no trigger.
- **Code:** the story cue fill fills `urination_change` from "cok tuvalete gitmek, gece kalkmak" (#52); it
  would fill `polyuria` instead.
- **Decision:** Open: narrowing `urination_change` is favoured, but the tier (T1 or T2) and the `endokrinoloji.yaml` placement are not chosen.

### B7. Dahiliye: `polydipsia` (r3 B5c)

- **Proposed text (tr):** "Son zamanlarda her zamankinden çok daha fazla su içiyor musunuz?" Label: "Çok
  su içme".
  - en: "Lately, have you been drinking much more water than usual?" / ar: "هل تشربون مؤخرًا ماءً أكثر
    بكثير من المعتاد؟" / ru: "В последнее время Вы пьёте намного больше воды, чем обычно?"; labels
    "Drinking a lot of water" / "كثرة شرب الماء" / "Много пьёт воды".
- **Tier / rule:** [ ] T1 [ ] T2 · see A13
- **Safety effect:** see A13 and A5.
- **If not adopted:** as B6.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2) and the `endokrinoloji.yaml` placement.

### B8. Dahiliye: follow-ups after polyuria or polydipsia, module `hyperglycaemia` (r3 B5d)

- **Proposed text (tr):** "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz." `multi_choice`:
  `bulanik_gorme` "Bulanık görme", `karincalanma` "Ellerde ya da ayaklarda karıncalanma", `sik_enfeksiyon`
  "Sık sık enfeksiyon geçirme", [ ] `agiz_kurulugu` "Ağız kuruluğu" (new, r5 P7 "ağız hep kuru olmak"),
  `hicbiri` "Hiçbiri". Label: "Şekerle ilgili belirtiler".
  - en: "Which of these do you have? You can choose more than one." Blurred vision / Tingling in the hands
    or feet / Getting infections often / Dry mouth / None.
  - ar: "أيٌّ من هذه لديكم؟ يمكنكم اختيار أكثر من واحد." تشوّش الرؤية / تنميل في اليدين أو القدمين /
    التهابات متكررة / جفاف الفم / لا شيء منها.
  - ru: "Что из этого у Вас есть? Можно выбрать несколько вариантов." Нечёткое зрение / Покалывание в руках
    или ногах / Частые инфекции / Сухость во рту / Ничего из этого.
- **Tier / rule:** [ ] T1 [ ] T2 · none (the crisis screen is A5)
- **Evidence:** r6 P7 "blurred vision, dry mouth" told and lost; r3 M7 "gözüm biraz bulanık olmak bazen".
- **Safety effect:** none on triage.
- **If not adopted:** volunteered symptoms stay lost (or, with the R5-M8 code fix, a staff note only).
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2) and whether `agiz_kurulugu` is added.

### B9. Dahiliye: `known_glucose`, module `hyperglycaemia` (r3 B5e)

- **Proposed text (tr):** "Kan şekeriniz son zamanlarda ölçüldüyse, kaç çıktı?" `number`,
  `allow_skip: true`, bounds set by the owner. Label: "Bilinen kan şekeri".
  - en: "If your blood sugar was measured recently, what was the number?" / ar: "إن قيس سكر الدم لديكم
    مؤخرًا، فكم كانت النتيجة؟" / ru: "Если недавно измеряли сахар в крови, какой был результат?"; labels
    "Known blood sugar" / "سكر الدم المعروف" / "Известный уровень сахара".
- **Tier / rule:** [ ] T2 · none
- **Evidence:** r5/r6 P7: "ben bilmemek, hiç doktor gitmemek" (never tested); the item would mostly be
  skipped for this persona.
- **Safety effect:** none on triage.
- **If not adopted:** a home reading the patient knows is not recorded.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option, and the number bounds are for the clinician to set.

### B10. Family history of diabetes (r3 B5a)

- **Proposed text (tr):** "Anne, baba ya da kardeşlerinizden birinde şeker hastalığı var mı?" Label:
  "Ailede şeker hastalığı".
  - en: "Does your mother, father, a brother or a sister have diabetes?" / ar: "هل لدى أحد والديكم أو
    إخوتكم مرض السكري؟" / ru: "Есть ли сахарный диабет у Вашей матери, отца, брата или сестры?"; labels
    "Diabetes in the family" / "السكري في العائلة" / "Диабет в семье".
- **Placement:** [ ] dahiliye item [ ] only as a B11 option
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Evidence:** r6 R5-C2 row: "P7's father's diabetes is now dropped, which is correct for his own record.
  It still has no home (B5a/B7, needs sign-off)." r5 P7 "şeker babam var. ben bilmemek".
- **Evidence favours:** a home for it in some form; rounds 5 and 6 do not choose between B10 and B11.
- **Safety effect:** none on triage.
- **If not adopted:** the father's diabetes is dropped every time, by design.
- **Code:** nothing beyond the pack. Optional: fill it from a kinship clause instead of dropping it.
- **Decision:** Open: a home is favoured, but not which one (a dahiliye item or a B11 option), nor the tier (T2 or T1).

### B11. `family_history` in common (r3 B7)

- **Pack · item:** `content/packs/common.yaml` · `family_history` (new) ([ ] also `common_cocuk.yaml`).
- **Proposed text (tr):** "Anne, baba ya da kardeşlerinizde bunlardan biri var mı? Birden fazlasını
  seçebilirsiniz." `multi_choice`: `diabetes` "Şeker hastalığı", `early_heart` "Genç yaşta kalp krizi",
  `other` "Başka bir hastalık", `none` "Hiçbiri". Label: "Ailede hastalık". Further options are the
  owner's.
  - en: "Does your mother, father, a brother or a sister have any of these? You can choose more than one."
    Diabetes / Heart attack at a young age / Another illness / None. Label: "Illness in the family".
  - ar: "هل لدى أحد والديكم أو إخوتكم أيٌّ من هذه؟ يمكنكم اختيار أكثر من واحد." السكري / نوبة قلبية في سن
    مبكرة / مرض آخر / لا شيء منها. Label: "أمراض في العائلة".
  - ru: "Есть ли что-то из этого у Вашей матери, отца, брата или сестры? Можно выбрать несколько
    вариантов." Сахарный диабет / Инфаркт в молодом возрасте / Другая болезнь / Ничего из этого. Label:
    "Болезни в семье".
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Evidence:** as B10; r3: "There is no family-history item in any pack."
- **Safety effect:** none on triage. Makes B5 and B10 unnecessary if approved instead of them.
- **If not adopted:** see B5 and B10.
- **Code:** waiting (optional): a kinship clause could fill it as a pending fact.
- **Decision:** Open: no favoured option: the tier (T2 or T1), whether it is also in `common_cocuk.yaml`, and any further options.

### B12. Pediatri: `ear_pain`, opens module `ear` (r3 B2a)

Shared for B12-B19: `content/packs/pediatri.yaml` has no items today; every child question comes from
`common_cocuk.yaml`. Source for the group: NICE NG143 Fever in under 5s; WHO 2014 IMCI Chart Booklet. Shared
evidence: r5 P5 (parent of a 4-year-old: 3 days of fever to 39, URI, ear pulling): GREEN, "No ear, rash,
neck or vaccine question"; r6 P5: "cough and ear only in raw complaint text" (R5-M8 row: "P5 cough and
ear"), GREEN, "Probably yes."

- **Proposed text (tr):** "Çocuğunuzun kulağı ağrıyor mu, ya da kulağını sık sık çekiyor mu?" Label:
  "Kulak ağrısı". `yes_no`, trigger `t_ear` → module `ear`.
  - en: "Does your child have ear pain, or keep pulling at an ear?" Label: "Ear pain".
  - ar: "هل يشكو طفلكم من ألم في الأذن، أو يشدّ أذنه كثيرًا؟" Label: "ألم الأذن".
  - ru: "Болит ли у ребёнка ухо, или он часто тянет себя за ухо?" Label: "Боль в ухе".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Evidence favours:** T1; in both rounds the ear was told and lost, and a T2 item can be dropped.
- **Safety effect:** new screen; no escalation without a rule.
- **If not adopted:** the ear complaint stays in the raw complaint text.
- **Code:** nothing beyond the pack.
- **Decision:** Open: T1 is favoured, but the rule (none or YELLOW) is not chosen.

### B13. Pediatri: `ear_discharge`, module `ear` (r3 B2b)

- **Proposed text (tr):** "Kulağından akıntı geliyor mu?" Label: "Kulak akıntısı".
  - en: "Is there any discharge coming from the ear?" Label: "Ear discharge".
  - ar: "هل يخرج سائل من الأذن؟" Label: "إفرازات من الأذن".
  - ru: "Есть ли выделения из уха?" Label: "Выделения из уха".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Safety effect:** new screen.
- **If not adopted:** not recorded.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2) and the rule (none or YELLOW).

### B14. Pediatri: `ear_side`, module `ear` (r3 B2c)

- **Proposed text (tr):** "Hangi kulağı?" `single_choice`: `sag` "Sağ kulağı", `sol` "Sol kulağı", `iki`
  "İki kulağı da". Label: "Hangi kulak".
  - en: "Which ear?" Right ear / Left ear / Both ears. Label: "Which ear".
  - ar: "أي أذن؟" الأذن اليمنى / الأذن اليسرى / الأذنان كلتاهما. Label: "الأذن المصابة".
  - ru: "Какое ухо?" Правое / Левое / Оба. Label: "Какое ухо".
- **Tier / rule:** [ ] T1 [ ] T2 · none
- **Safety effect:** none on triage.
- **If not adopted:** not recorded.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2).

### B15. Pediatri: `cough` (r3 B2d)

- **Proposed text (tr):** "Çocuğunuz öksürüyor mu?" Label: "Öksürük".
  - en: "Is your child coughing?" / ar: "هل يسعل طفلكم؟" / ru: "Кашляет ли ребёнок?"; labels "Cough" /
    "السعال" / "Кашель".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Safety effect:** new screen. Breathing difficulty stays the red flag `child_breathing_difficulty`.
- **If not adopted:** cough stays in the raw complaint text (r6 P5).
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2) and the rule (none or YELLOW).

### B16. Pediatri: `rash` (r3 B2e)

- **Proposed text (tr):** "Çocuğunuzun vücudunda yeni çıkan bir döküntü var mı?" Label: "Döküntü".
  - en: "Does your child have a new rash anywhere on the body?" / ar: "هل ظهر طفح جلدي جديد على جسم طفلكم؟"
    / ru: "Появилась ли у ребёнка новая сыпь на теле?"; labels "Rash" / "طفح جلدي" / "Сыпь".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW. The red-flag question is A4.
- **Safety effect:** new screen. If A4 is placed "only after rash = yes", this item must be T0 or T1.
- **If not adopted:** a rash is recorded only if told; A4 still screens the dangerous rash if adopted.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2) and the rule (none or YELLOW).

### B17. Pediatri: `vomiting_diarrhoea` (r3 B2f)

- **Proposed text (tr):** "Çocuğunuzda bunlardan hangileri var? Birden fazlasını seçebilirsiniz."
  `multi_choice`: `kusma` "Kusma", `ishal` "İshal", `hicbiri` "Hiçbiri". Label: "Kusma ve ishal".
  - en: "Which of these does your child have? You can choose more than one." Vomiting / Diarrhoea / None.
  - ar: "أيٌّ من هذه لدى طفلكم؟ يمكنكم اختيار أكثر من واحد." القيء / الإسهال / لا شيء منها.
  - ru: "Что из этого есть у ребёнка? Можно выбрать несколько вариантов." Рвота / Жидкий стул / Ничего из
    этого.
- **Tier / rule:** [ ] T1 [ ] T2 · none (the red flag `child_dehydration` stays separate)
- **Source:** NICE CG84 Diarrhoea and vomiting caused by gastroenteritis in under 5s.
- **Safety effect:** none on triage.
- **If not adopted:** not recorded unless told.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2).

### B18. Pediatri: `child_fever_max` after `child_fever = yes` (r3 B2g)

- **Proposed text (tr):** "Ölçtüyseniz, çocuğunuzun ateşi en yüksek kaç dereceydi?" `number`, unit
  `celsius` "derece", `min: 34`, `max: 43` (the dahiliye `fever_max` bounds). Label: "En yüksek ateş".
  - en: "If you measured it, what was your child's highest temperature?" / ar: "إذا قستم الحرارة، فكم كانت
    أعلى درجة حرارة لطفلكم؟" / ru: "Если Вы измеряли, какой была самая высокая температура у ребёнка?";
    labels "Highest temperature" / "أعلى درجة حرارة" / "Самая высокая температура".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW at numbers the owner sets. NICE NG143 uses
  age-banded temperature thresholds; the dahiliye number belongs to adults.
- **Evidence:** r5/r6 P5 "fever to 39" is told and has no item.
- **Safety effect:** none without a rule.
- **If not adopted:** the measured peak is lost.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the tier (T1 or T2), the rule (none or YELLOW) and, for YELLOW, the age-banded temperatures the clinician must set.

### B19. Pediatri: vaccination status `child_vaccines` (new, r5 R5-M10)

- **Pack · item:** new, placement [ ] `pediatri.yaml` [ ] `common_cocuk.yaml`, section `history`.
- **Proposed text (tr):** "Çocuğunuzun yaşına göre yapılması gereken aşıları tam mı?" `single_choice`:
  `tam` "Evet, tam", `eksik` "Eksik aşısı var", `bilmiyorum` "Bilmiyorum" (as `blood_group` does). Label:
  "Aşı durumu".
  - en: "Has your child had all the vaccines due for their age?" Yes, all of them / Some are missing / I do
    not know. Label: "Vaccines".
  - ar: "هل أخذ طفلكم جميع اللقاحات المطلوبة لعمره؟" نعم، كلها / ينقصه بعضها / لا أعرف. Label: "حالة
    اللقاحات".
  - ru: "Сделаны ли ребёнку все прививки, положенные по возрасту?" Да, все / Некоторых не хватает / Не
    знаю. Label: "Прививки".
- **Shape:** tier [ ] T1 [ ] T2. Rule: none.
- **Evidence:** r5 R4-M6 row: "**Not in r3:** … vaccination status"; r5/r6 P5: "No … vaccine question".
- **Source:** WHO 2014 IMCI Chart Booklet (checking immunisation status is part of every sick-child visit).
- **Safety effect:** none on triage.
- **If not adopted:** staff ask it in person.
- **Code:** nothing beyond the pack.
- **Decision:** Open: no favoured option: the placement (`pediatri.yaml` or `common_cocuk.yaml`) and the tier (T1 or T2).

### B20. Headache: one-sided pain (r3 B3c)

- **Proposed text (tr), owner chooses:**
  - [ ] a new `headache_features` option `one_side` "Başımın tek tarafında oluyor" (en "It is on one side of
    my head", ar "يكون في جانب واحد من رأسي", ru "Болит одна сторона головы")
  - [ ] a T1 item `headache_side`: "Baş ağrınız başınızın tek tarafında mı oluyor?" (en "Is your headache on
    one side of your head?", ar "هل يكون الصداع في جانب واحد من رأسكم؟", ru "Голова болит с одной
    стороны?")
- **Evidence:** r5 P2: "one-sided pain … not structured"; r2 R2-C2 "bas, sol taraf" became `[bas]`.
- **Evidence favours:** the T1 item. `headache_features` is T2, and in r6 P2's T2 detail was re-asked or
  lost.
- **Safety effect:** none on triage.
- **If not adopted:** side stays a note.
- **Code:** nothing beyond the pack.
- **Decision:** Open: the T1 item `headache_side` is favoured, but the row gives no label for it in tr, en, ar or ru, so its patient-facing label is unwritten.

### B21. Headache: photophobia (r3 B3d)

- **Current:** `headache_features` option `light` "Işık beni rahatsız ediyor" (T2 group).
- **Proposed (owner chooses):**
  - [ ] keep the option and add the C3c aliases only
  - [ ] a T1 item `photophobia`: "Baş ağrınız olduğunda ışık gözünüzü rahatsız ediyor mu?" Label: "Işıktan
    rahatsızlık". en "When you have the headache, does light bother your eyes?" / ar "عندما يصيبكم الصداع،
    هل يزعج الضوء أعينكم؟" / ru "Когда болит голова, мешает ли Вам свет?"; labels "Bothered by light" /
    "الانزعاج من الضوء" / "Свет мешает".
- **Evidence:** r5 P2 photophobia not structured; r6 P2 "isiga bakamiyorum" in the story, not extracted
  (AI down, R6-M1), then re-asked.
- **Evidence favours:** a deterministic route. In r6 the story words were lost because the AI was down;
  C3c aliases or a T1 item both work without the AI.
- **Safety effect:** none on triage.
- **If not adopted:** see C3c.
- **Code:** see C3c.
- **Decision:** Open: the favoured line names two routes (the C3c aliases or a T1 `photophobia` item) without choosing one.

### B22. Headache: aura duration `aura_minutes` (r3 B3f)

- **Proposed text (tr):** "Bu belirtiler genellikle kaç dakika sürüyor?" `number`, unit `dakika`, `min: 0`,
  `max: 1440`. Asked after `aura_present = yes` (A16). Label: "Belirtinin süresi".
  - en: "How many minutes do these signs usually last?" / ar: "كم دقيقة تستمر هذه العلامات عادةً؟" / ru:
    "Сколько минут обычно длятся эти признаки?"; labels "How long the signs last" / "مدة العلامات" /
    "Сколько длятся признаки".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none (owner sets any number)
- **Evidence:** r6 R6-M2 note "zikzak ışıklar 20 dk"; r2 "agridan 20 dk once zigzag simsekler" (timing
  before the pain, not the length).
- **Source:** ICHD-3 (2018) (aura symptoms have a typical duration range).
- **Safety effect:** none without a rule.
- **If not adopted:** not recorded.
- **Code:** nothing beyond the pack; depends on A16.
- **Decision:** Open: no favoured option: the tier (T1 or T2); it also depends on A16, which is open.

---

## C. Question shape and options

### C1. Peak severity: new item `severity_peak` (r3 A1a)

- **Pack · item:** `content/packs/common.yaml` · `severity_peak` (optionally also `common_cocuk.yaml`).
- **Proposed text (tr):** "Şikâyetiniz en kötü olduğunda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz
  demek." Label: "En kötü anındaki şiddet".
  - en: "When your problem is at its worst, how strong is it? Zero means not at all, ten means unbearable."
    Label: "How strong at its worst".
  - ar: "ما مدى شدة شكواكم عندما تكون في أسوأ حالاتها؟ صفر يعني لا شيء، وعشرة تعني أنها لا تُحتمل." Label:
    "الشدة في أسوأ حالاتها".
  - ru: "Насколько сильно это бывает, когда хуже всего? Ноль значит совсем нет, десять значит невыносимо."
    Label: "Сила в худший момент".
  - common_cocuk variant (tr): "Sizce çocuğunuzun şikâyeti en kötü olduğunda ne kadar şiddetli? 0 hiç yok,
    10 ise dayanılmaz demek." en "How strong do you think your child's problem is at its worst? Zero means
    not at all, ten means unbearable." ar "برأيكم، ما مدى شدة شكوى طفلكم في أسوأ حالاتها؟ صفر يعني لا شيء،
    وعشرة تعني أنها لا تُحتمل." ru "Как Вы считаете, насколько это сильно у ребёнка, когда хуже всего? Ноль
    значит совсем нет, десять значит невыносимо."
- **Shape (owner chooses):** `kind: scale`, 0 to 10, section `complaint`, after `severity`.
  - [ ] asked, T1, every session
  - [ ] asked, T2 (can be dropped by budget or "Yoruldum, bitir")
  - [ ] `derived_from: severity`: never asked; filled only when the severity reply itself states a peak
  - Rule: [ ] none (record only) [ ] read by `y_high_severity` as well (owner sets the number)
  - [ ] also in `common_cocuk.yaml`
- **Evidence:** r5 R4-m3: probe candidates `[0, 6, 5]` (P1) and `[3, 9, 8]` (P2), one value kept; r6 m2:
  "P1 severity 0 vs 6-7, P2 3 vs 8-9"; r6 P1: "severity 0/10 (peak 6-7 lost)". In patient-web the
  candidates are offered as choices, and only one is kept.
- **Evidence favours:** the derived variant. In all four r5/r6 cases the peak was in the severity reply
  itself, so a derived item would have kept it with no new question. It needs the reader to return the
  peak as a related value.
- **Safety effect:** none unless `y_high_severity` reads it. Fact for the owner: with that box ticked at
  today's number (8), r6 P2 (peak 8-9, GREEN) would have been YELLOW.
- **If not adopted:** the attack severity stays lost; the record shows "0/10" for a patient whose pain is
  6-7 on the stairs.
- **Code:** ready: the reader binds numbers to "now" or "peak" clauses (`understand.py` `_now_first`).
  Waiting: the derived variant needs the reader to return the peak as a related value.
- **Decision:** Open: the derived variant is favoured, but the rule (none, or read by `y_high_severity` at a number) and the `common_cocuk.yaml` copy are not chosen; the reader must also return the peak as a related value.

### C2. `pain_score` for pain complaints (r3 A2)

- **Pack · item:** `content/packs/common.yaml` · `pain_score`.
- **Current text:** "Ağrınıza 0 ile 10 arasında kaç puan verirsiniz? 0 hiç ağrı yok, 10 ise dayanılmaz
  demek."
- **Proposed (structural, no new text). Owner chooses one:**
  - [ ] (a) Remove `pain_score` (and its precedence rows); `severity` (plus C1) is the only 0-10 scale.
  - [ ] (b) Keep it and add a pack-level `covered_by: {items: [severity], when: <predicate>}` over
    confirmed answers only.
  - [ ] (c) Keep the signed decision-table cover E3 (revision 7) as the only mechanism.
- **Evidence:** rounds 5 and 6 report no new double-score case; the r3 case (P1 "0/10" and "6/10") was
  before E3 was signed. The two-number problem seen in rounds 5 and 6 is the peak (C1), not `pain_score`.
- **Evidence favours:** (c), the status quo since revision 7; rounds 5 and 6 show nothing that needs more.
- **Safety effect:** no rule reads `pain_score`.
- **If not adopted:** E3 stays the mechanism.
- **Code:** (a) nothing; (b) a DSL field and compiler support; (c) nothing.
- **Decision:** Keep as today (revision 8): the favoured option (c) keeps the signed decision-table cover E3 as the only mechanism; `pain_score` is unchanged.

### C3. Where option synonyms live (shared question for C3a-C3c, r3 A6)

An `Option` in the pack DSL has only `code` and `text_tr` (`dsl.py`). A synonym the reader accepts can
live:
- [ ] in the pack, as a new optional `aliases_tr: [...]` per option (never shown or spoken, part of the
  pack hash, under sign-off), or
- [ ] in code vocabulary (`item_vocab.py`, `normalise_tr.py`), outside sign-off, as today.

- **Evidence favours:** rounds 5 and 6 do not choose between the two. They show that the mapping must be
  deterministic: in r6 the AI was unavailable for 15 minutes (R6-M1), and story words such as "isiga
  bakamiyorum" were lost. Both places are deterministic.
- **Decision:** Open: no favoured option between pack `aliases_tr` (under sign-off) and code vocabulary.

#### C3a. "bağrım", "boğrum" for `pain_sites` "Göğüs" (r3 A6a)

- **Pack · item:** `common.yaml` · `pain_sites`, option `gogus` "Göğüs".
- **Proposed:** aliases "bağrım", "boğrum", "göğsüm" (not shown or spoken; no translation).
- **Evidence:** r5 P1 (R4-M3): to_check "Ağrının yeri: Sol kol"; the patient added Göğüs at the end check;
  r6 R5-M6: "Partly fixed": the signed E5 rule implies `gogus` from `chest_pain_present = yes`, but P1's
  turn 3 was not extracted (AI down).
- **Safety effect:** none on triage; the chest site is no longer dropped.
- **If not adopted:** E5 covers kardiyoloji only; other departments still drop "boğrum".
- **Decision:** Open: depends on C3 (where the aliases live), which has no favoured option.

#### C3b. "zonkl…" for throbbing options (r3 A6b)

- **Pack · item:** `common.yaml` · `pain_qualities` option `zonklayici` "Zonklayıcı"; `noroloji.yaml` ·
  `headache_features` option `throbbing` "Zonklayarak ağrıyor".
- **Proposed:** alias stem "zonkl" ("zonkluyor", "zonkluyo") for both options.
- **Evidence:** r6 P2 "zonklayici yaa kac kere soyliycem" (asked `pain_qualities` after
  `headache_features` = throbbing; see D1).
- **Safety effect:** none on triage.
- **If not adopted:** throbbing is found only by code stems.
- **Decision:** Open: depends on C3 (where the aliases live), which has no favoured option.

#### C3c. "ışığa bakamıyorum" for `headache_features` "Işık beni rahatsız ediyor" (r3 A6c)

- **Pack · item:** `noroloji.yaml` · `headache_features`, option `light`.
- **Proposed:** aliases "ışığa bakamıyorum", "ışık rahatsız", "ışıktan rahatsız".
- **Evidence:** r5 P2 photophobia not structured; r6 P2 "isiga bakamiyorum" lost with the AI down.
- **Safety effect:** none on triage.
- **If not adopted:** see B21.
- **Decision:** Open: depends on C3 (where the aliases live), which has no favoured option.

### C4. Foot option for `pain_sites` (r3 A6d, r6 R6-M7)

- **Pack · item:** `content/packs/common.yaml` · `pain_sites`, new option(s).
- **Current:** options Baş … Sol bacak, Tüm vücut, Ameliyat yeri, Diğer; no foot. (Ortopedi's
  `pain_location` has "Ayak veya ayak bileği".)
- **Proposed text (tr), owner chooses:**
  - [ ] one option `ayak` "Ayak". en "Foot", ar "القدم", ru "Стопа".
  - [ ] two options `sag_ayak` "Sağ ayak", `sol_ayak` "Sol ayak", like the arm and leg options. en "Right
    foot" / "Left foot", ar "القدم اليمنى" / "القدم اليسرى", ru "Правая стопа" / "Левая стопа".
- **Evidence:** r6 R6-M7: "2 aydir. sag bacaga iniyo ayaga kadar" → `pain_sites` Bel only; "The foot is
  unmatchable because there is no option: A6d, needs sign-off." r5 P3 "right foot numbness"; r2 "sag ayak
  uyusuyo".
- **Evidence favours:** two options. Every persona that named the foot also named the side ("sag ayak",
  "sag bacaga … ayaga kadar").
- **Safety effect:** none on triage. #58 maps a story foot to the leg (`narrative_fill.py` `_LIMBS`); with a
  foot option that mapping should change.
- **If not adopted:** the foot is recorded as the leg or dropped.
- **Code:** waiting: `_LIMBS` and `item_vocab` map "ayak" to the new code.
- **Decision:** Approve (revision 8)

### C5. Check after a general "no": diabetes and hypertension (r3 C5)

- **Where:** before `diabetes` / `hypertension` (`common.yaml`) when an earlier general answer said no
  (`chronic_illness = no`, `chronic_conditions` / `heart_history` = "Hiçbiri", or "başka yok").
- **Current:** the pack questions are asked as they are ("Size daha önce şeker hastalığı olduğu söylendi
  mi?").
- **Proposed text (tr), owner chooses:**
  - [ ] (a) "Şeker hastalığınız da yok, değil mi?" / "Yüksek tansiyonunuz da yok, değil mi?" en "You do not
    have diabetes either, is that right?" / ar "وليس لديكم السكري أيضًا، أليس كذلك؟" / ru "Сахарного
    диабета у Вас тоже нет, верно?"
  - [ ] (b) a positive form: "Bir doktor size hiç şeker hastalığınız olduğunu söyledi mi?" en "Has a doctor
    ever told you that you have diabetes?" / ar "هل قال لكم طبيب من قبل إن لديكم مرض السكري؟" / ru
    "Говорил ли Вам когда-нибудь врач, что у Вас сахарный диабет?"
  - [ ] (c) keep asking the current questions.
- **Polarity risk of (a):** "Evet" to "… yok, değil mi?" means "right, I do not"; the readers map "evet" to
  yes, which would record diabetes = yes. (a) needs an inverted reading.
- **Evidence:** r5 R4-m2: "P1 `diabetes` after `heart_history` 'baskasi yok'"; r6 R5-m2: "HTN after
  chronic_illness=no (P3, C5 open); diabetes after heart_history (P1)"; r6 R6-M9: "These belong to C5.
  **Needs sign-off**, not a cover. Patients often do not count HTN as an illness."
- **Evidence favours:** (b) or (c) over (a). Both rounds repeat the re-ask, and the r6 challenger's point
  (HTN not counted as an illness) argues for still asking; (a) adds a polarity risk.
- **Safety effect:** none on triage (no rule reads `diabetes` or `hypertension`); (a) risks a false "yes".
- **If not adopted:** the re-ask stays ("tansiyon dedim ya").
- **Code:** waiting: a template slot (DSL or catalogue) and, for (a), an inverted reading.
- **Co-sign:** Vivax Teknoloji if the text lives in the patient-web catalogue.
- **Decision:** Open: the favoured line names two options, (b) the positive form or (c) keep asking, without choosing one.

### C6. `why_tr` for `self_harm_thoughts` (r3 C1g)

- **Pack · item:** `content/packs/common_genel.yaml` · `self_harm_thoughts` (red flag).
- **Current:** no `why_tr`; the question already opens with "Bu soruyu herkese soruyoruz."
- **Proposed, owner chooses:**
  - [ ] no `why_tr` (the reason is in the question)
  - [ ] reuse the help text as `why_tr`: "Yanıtınızı yalnızca sizinle ilgilenecek sağlık ekibi görür.
    İsterseniz bunu bir görevliyle yüz yüze de konuşabilirsiniz." en "Only the care team looking after you
    will see your answer. If you prefer, you can also talk about this face to face with a staff member." ar
    "لن يرى إجابتكم إلا الفريق الصحي الذي سيعتني بكم. ويمكنكم أيضًا التحدث عن ذلك وجهًا لوجه مع أحد
    الموظفين إن أردتم." ru "Ваш ответ увидит только медицинская команда, которая будет Вами заниматься.
    Если хотите, можете поговорить об этом с сотрудником лично."
- **Evidence:** none in rounds 5 and 6 (no persona was asked it with a "why").
- **Evidence favours:** rounds 5 and 6 do not bear on it.
- **Safety effect:** none on triage. Without `why_tr`, a "neden soruyorsunuz?" gets the generic catalogue
  line.
- **If not adopted:** the generic line stays.
- **Code:** ready (`why_tr` field since revision 7).
- **Decision:** Open: no favoured option (no `why_tr`, or the help text reused as `why_tr`).

---

## D. Decision-table dedupe

Signed tables: any change bumps the table `version` and needs a sign-off recorded in SIGNOFF.md
(content/decision/README.md). A `covers` rule never names a red flag or an item a RED/YELLOW rule reads
(`validate_table`).

### D1. Noroloji: cover `pain_qualities` by `headache_features` (new, r6 R6-M9)

- **Table:** `content/decision/noroloji.yaml` · `dedupe.covers`.
- **Problem:** r6 P2: asked "Ağrınızı en iyi hangileri anlatıyor?" after `headache_features` = throbbing:
  "zonklayici yaa kac kere soyliycem".
- **Proposed (owner chooses):**
  - [ ] (a) `- {item: pain_qualities, by: [headache_features]}`, unconditional, like the signed
    kardiyoloji rule E4 (`pain_qualities` by `cp_character`).
  - [ ] (b) the same, only when `headache_features` contains `throbbing` (r6 wrote
    `when: zonklayarak`). Covers have only `when_yes` (yes/no items) and `cues` today, so (b) needs a new
    field such as `when_option`.
  - [ ] (c) no cover.
- **Clinical assumption the owner approves:** for a headache, the headache-features list holds what the
  generic pain-quality list asks. With (a), a headache answered "Hiçbiri" loses the quality question (e.g.
  "Batıcı").
- **Safety effect:** none on triage; neither item is read by a rule.
- **If not adopted:** the re-ask stays.
- **Code:** (a) nothing; (b) a table field and validator change.
- **Decision:** Open: no favoured option among (a), (b) and (c).

### D2. Ortopedi: `pain_location` after a told `pain_sites` (new, r6 R6-M9)

- **Table / pack:** `content/decision/ortopedi.yaml` · `dedupe`; `content/packs/ortopedi.yaml` ·
  `pain_location` (T0) and trigger `t_back_pain` (`pain_location = back` → module `back_pain`).
- **Problem:** r5 P3 and r6 P3: `pain_location` asked after the story said "bel": "bel dedim ya" (Bel
  shown twice).
- **Safety finding (read in code for this proposal):** `pain_location` opens the `back_pain` module, which
  holds the RED `bladder_bowel_change` and the items A6-A8. A covered item has no value, so `t_back_pain`
  would never fire and the cauda equina red flag would never be asked. P6 would not catch it, because it
  covers red flags of *active* modules only. `validate_table` refuses covers on items a RED/YELLOW rule
  reads, but not on items a trigger reads (`decision_model._dedupe_errors`).
- **Proposed (owner chooses):**
  - [ ] (a) `covers: {item: pain_location, by: [pain_sites]}` as r6 wrote it. **Unsafe as it stands**; it
    needs a validator rule that refuses covers on trigger items, which would then refuse this rule.
  - [ ] (b) `implies: {when: pain_sites contains bel, item: pain_location, value: back}`: a pending implied
    fact checked at the end (P2). Implications accept only `eq` today (`contains` needs code, r5 R5-m2), and
    it must be shown that a pending implied value opens `t_back_pain` before the end check; otherwise it has
    the same hazard as (a).
  - [ ] (c) keep asking `pain_location` (today); the told-prefix wording (U1) softens the re-ask.
- **Safety effect:** (a) removes the cauda equina screen for told back pain; (b) depends on the trigger
  check; (c) none.
- **If not adopted:** the re-ask stays.
- **Code:** (a) validator; (b) `contains` implications and a trigger test.
- **Decision:** Not adopted, unsafe (revision 8): ortopedi `pain_location` is not covered by `pain_sites`; a covered `pain_location` would never open `t_back_pain` and the cauda equina red flag. It is still asked (today).

---

## E. Protocol questions

### E1. `yellow_review` code `red_flag_story_conflict` (r3 F1)

- **Where:** engine triage (`triage.yellow_review`), [docs/contracts/api.md](../contracts/api.md), staff
  handoff `conflicts`.
- **Current:** a red flag told in the story and then answered "Hayır" is shown to staff as a conflict (D10,
  `CONFLICT_TEXT_TR` 'Hikâyede anlattı, soruya "Hayır" dedi: kontrol edin'); triage is unchanged (P2).
- **Proposed (owner chooses):**
  - [ ] (a) Add the review code `red_flag_story_conflict` to `triage.yellow_review`. It never changes the
    level (P1), but the conflict reaches the queue view as well as the handoff.
  - [ ] (b) Keep it in the staff handoff and staff summary only (today).
  - Not offered: raising the level to YELLOW from the story mention (needs a P2 amendment).
- **Evidence:** r5 R5-C1: "if the story told the melena, the staff handoff shows a conflict (D10) …
  A patient who first mentions it in the answer gets no conflict." Since #67 the red-flag cue beats a
  denial (R5-C1 fixed live in r6), so this conflict path fires less often.
- **Evidence favours:** rounds 5 and 6 do not choose between (a) and (b); #67 made the case rarer.
- **Safety effect:** (a) staff see the conflict in more places; replay must record the code (P15).
- **If not adopted:** (b) stays.
- **Code:** ready: conflict detection in `staff_view.handoff`. Waiting: engine code and a replay test.
- **Decision:** Open: no favoured option between (a) the `yellow_review` code and (b) the handoff only.

### E2. What a correction intent ("ateş yok dedim") does to the record (r3 F2)

- **Where:** `understand(..., answered=...)` → `corrects_item`; `POST …/interpret` returns
  `correction: {item_id, value}`; patient-web ignores it.
- **Proposed (owner chooses):**
  - [ ] (a) Keep ignoring it.
  - [ ] (b) Offer the patient a confirmation, then apply it through the correction endpoint
    (`PUT answers/{item_id}`, `summary_edited` with `via: "correction"`; triage re-runs; a RED already
    raised stays latched). Booth line (tr): "Daha önce {label} için “{old}” olarak not aldım. “{new}” olarak
    düzelteyim mi?" en "Earlier I noted “{old}” for {label}. Shall I change it to “{new}”?" ar "سجّلت
    سابقًا «{old}» بخصوص {label}. هل أغيّره إلى «{new}»؟" ru "Ранее я записал(а) «{old}» для пункта
    «{label}». Исправить на «{new}»?"
  - [ ] (c) Apply it directly without a confirmation (not recommended: the reply answered a different
    question).
- **Evidence:** r3 C1 "ne ateşi? ateş yok dedim, mafi yani yok" could not correct "Ateş: Evet". r5 R5-M2:
  P5's "yok ateşi düşünce oynuyo dedim ya" was read as a correction of `child_fever` to no; r5 said the
  guard "must land before or with F2". r6: R5-M2 **FIXED** (#67): "P5 lethargy reply … → ('no',
  needs_check), corrects_item None."
- **Evidence favours:** the hazard r5 set as the precondition for (b) is fixed. Rounds 5 and 6 show no
  correct correction being lost, so they do not show (b) is needed either.
- **Safety effect:** (b) and (c) can lower triage (a YELLOW from the corrected item can drop; RED never
  clears).
- **If not adopted:** a wrong answer to a direct question cannot be fixed by the patient.
- **Code:** ready: detection, API field, correction endpoint. Waiting: patient-web flow.
- **Co-sign:** Vivax Teknoloji for the booth line.
- **Decision:** Open: no favoured option among (a), (b) and (c).

---

# Part II. Pharmacist

Medicine items and the medicine lexicon (`content/lexicon/medicines_tr.yaml`, signed by the pharmacist in
revision 7). A lexicon change bumps its `version` and needs a new sign-off.

### P1. Drug classes behind the RED bleeding-risk line (new, r5 R5-M9)

- **File:** `content/lexicon/medicines_tr.yaml` `classes` (read-only use); the line itself is S4.
- **Problem:** r5 P4 (74F melena on aspirin plus a painkiller): "The handoff lacks … a bleeding-risk line";
  r5 R5-M9: "a deterministic bleeding-risk line from lexicon classes (antiplatelet, anticoagulant, NSAID)".
- **Proposed (pharmacist chooses):** the classes that feed the line: [ ] `antiplatelet` [ ] `anticoagulant`
  [ ] `nsaid` [ ] `steroid` [ ] `analgesic` (only where the entry is an NSAID; the class mixes NSAIDs and
  paracetamol) [ ] other: ______
- **Translations:** none (staff only).
- **Safety effect:** staff see at once, on a GI RED, that the patient named a drug that raises bleeding
  risk. The line reads what the patient said; it is unverified and never a dose judgement.
- **If not adopted:** staff read the raw medicine list (P4's showed "aspirin, ağrı kesici").
- **Code:** waiting: `staff_view.handoff` reads the entry classes.
- **Decision:** Open: no favoured option: which lexicon classes feed the bleeding-risk line.

### P2. Analgesic days per month: `analgesic_days_month` (r3 B3a)

- **Pack · item:** `content/packs/noroloji.yaml`, module `headache`.
- **Proposed text (tr):** "Bir ayda kaç gün ağrı kesici alıyorsunuz?" `number`, unit `gun` "gün", `min: 0`,
  `max: 31`. Label: "Ayda ağrı kesici alınan gün".
  - en: "On how many days a month do you take a painkiller?" / ar: "في كم يومًا من الشهر تتناولون مسكّنًا
    للألم؟" / ru: "Сколько дней в месяц Вы принимаете обезболивающее?"; labels "Painkiller days a month" /
    "أيام تناول المسكّن في الشهر" / "Дней с обезболивающим в месяц".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW at a number the owner sets.
- **Evidence:** r5 P2 "near-daily Parol/Majezik": `parse_medicines` gave `frequency: None`; r6 P2
  "neredeyse hergun" frequency dropped ("hergun" missing from the normaliser), "daily NSAID use is not
  structured".
- **Evidence favours:** a direct question. Two rounds of reader fixes still lose the frequency in this
  persona's words.
- **Source:** ICHD-3 (2018) (medication-overuse headache is defined by days of use per month, with
  different thresholds for simple analgesics and other classes).
- **Safety effect:** none without a rule.
- **If not adopted:** medication overuse is visible only in free text.
- **Co-sign:** clinician for the rule box.
- **Decision:** Open: a direct question is favoured, but the tier (T1 or T2) and the rule (none, or YELLOW at a number the owner sets) are not chosen.

### P3. As-needed antipyretics in children: `antipyretic_given` (r3 B2h)

- **Pack · item:** `pediatri.yaml` or `common_cocuk.yaml` (with the B12-B19 placement).
- **Proposed text (tr):** "Bu hastalık sırasında çocuğunuza ateş düşürücü verdiniz mi?" Label: "Ateş
  düşürücü verildi".
  - en: "During this illness, have you given your child medicine to bring down a fever?" / ar: "هل أعطيتم
    طفلكم دواءً خافضًا للحرارة خلال هذا المرض؟" / ru: "Давали ли Вы ребёнку жаропонижающее во время этой
    болезни?"; labels "Fever medicine given" / "أُعطي خافض حرارة" / "Давали жаропонижающее".
  - [ ] also `antipyretic_hours_ago` after "yes": "En son kaç saat önce verdiniz?" `number`, unit `saat`,
    `min: 0`, `max: 72`. en "About how many hours ago was the last dose?" / ar "قبل كم ساعة تقريبًا أعطيتموه
    آخر مرة؟" / ru "Примерно сколько часов назад Вы дали его в последний раз?"
- **Tier / rule:** [ ] T1 [ ] T2 · none
- **Evidence:** r5 P5: "düzenli yok, sadece … şurup" now reads as a no for regular medicines (correct), so
  the syrup has no home; r6 R6-M4: an occasional medicine "then has no home and medicine_list is never
  asked".
- **Evidence favours:** the item with the hours-ago follow-up; a measured temperature (B18) taken soon
  after a dose reads differently.
- **Source:** NICE NG143 (do not use the response to an antipyretic to judge how serious the illness is;
  staff still need to know a dose was given).
- **Safety effect:** none on triage.
- **If not adopted:** the record says "no medicines" for a child given syrup today.
- **Decision:** Open: the item with the hours-ago follow-up is favoured, but the placement (`pediatri.yaml` or `common_cocuk.yaml`) and the tier (T1 or T2) are not chosen.

### P4. Hormonal contraception with aura: `hormonal_contraception` (r3 B3b)

- **Pack · item:** `noroloji.yaml`, module `headache`. Asked when `sex = kadin` and `aura_present = yes`
  (A16) and an age range the owner sets.
- **Proposed text (tr):** "Doğum kontrol hapı, bandı ya da halkası gibi hormon içeren bir ilaç kullanıyor
  musunuz?" Label: "Hormonlu doğum kontrolü".
  - en: "Do you use a hormonal contraceptive, such as the pill, a patch or a ring?" / ar: "هل تستخدمون وسيلة
    منع حمل هرمونية، مثل الحبوب أو اللصقة أو الحلقة؟" / ru: "Пользуетесь ли Вы гормональными
    контрацептивами, например таблетками, пластырем или кольцом?"; labels "Hormonal contraception" / "منع
    الحمل الهرموني" / "Гормональная контрацепция".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Evidence:** r3 P2 row "contraceptive use (with aura) … not captured"; rounds 5 and 6 did not ask it.
  The lexicon already has the phrase "doğum kontrol" (class `contraceptive`), so a told pill would appear in
  the medicine list.
- **Evidence favours:** rounds 5 and 6 do not bear on it.
- **Source:** the reason for asking (oestrogen-containing contraception with migraine with aura) is not
  stated in the noroloji `sources`; the pharmacist and clinician decide.
- **Safety effect:** none without a rule. Depends on A16.
- **If not adopted:** recorded only if the patient lists it.
- **Co-sign:** clinician for the trigger and rule.
- **Decision:** Open: no favoured option: the tier, the rule and the age range; it also depends on A16, which is open.

### P5. Lexicon phrase "ateş düşürücü" (new, r5 R5-M7)

- **File:** `content/lexicon/medicines_tr.yaml`, `phrases` (version bump from `1.0.0`).
- **Current:** no entry. r5 probe: `parse_medicines("ateş düşürücü")` → `[]`.
- **Proposed:** `- {phrase: "ateş düşürücü", class: analgesic}` ([ ] another class: ______).
- **Translations:** none (the lexicon recognises Turkish words only).
- **Safety effect:** none on triage. A told antipyretic becomes a list entry the parent can confirm.
- **If not adopted:** "ateş düşürücü şurup" is lost from the medicine list.
- **Decision:** Open: no favoured option: the class (`analgesic` or another).

---

# Part III. Vivax Teknoloji

## S. Staff-only text

Turkish only, never shown or spoken to the patient, never translated (`STAFF_KEYS` in
`apps/patient-web/src/i18n/tr.ts`). New keys are proposed in `tr.ts` (`staff.*`) or as constants in
`services/api/src/onvizit_api/staff_view.py`, like the signed D1-D14.

### S1. TIA event time in the RED handoff (new, r6 R6-M8)

- **File · key:** `staff_view.handoff` `narrative_alert` rows; new `tr.ts` key
  `staff.handoffAlertWords` (and [ ] `staff.handoffEventTime`).
- **Problem:** r6 P6 (61M, resolved right-hand weakness and slurred speech this morning): "The handoff's
  only onset is the dizziness onset 'Birkaç hafta önce', which is misleading for a TIA. … The patient said
  'bu sabah … 15 dakka … geçti'." r5 P6: "No structured event time."
- **Proposed label (owner chooses):**
  - [ ] (a) one line under D7 "Hikâyede söylenen acil belirti", with the story clause verbatim:
    `Hastanın sözleri (doğrulanmadı)`. This joins the signed D13 and D8 wordings.
  - [ ] (b) (a) plus, when the clause has a time or duration word: `Ne zaman oldu (hastanın sözleri)`.
- **Source:** ESO 2021 Guideline on intravenous thrombolysis for acute ischaemic stroke (time of onset
  decides treatment), in the noroloji sources.
- **Safety effect:** staff see the event time in the first minute; the misleading onset no longer stands
  alone. Triage and the patient summary are unchanged.
- **If not adopted:** staff must ask the time; the handoff shows "Birkaç hafta önce".
- **Code:** waiting: attach the alert clause (r6 R6-M8 [code]).
- **Co-sign:** clinician (it is the first-minute content of a neuro RED).
- **Decision:** Open: no favoured option between (a) and (b).

### S2. Verbatim note for an abstained red-flag reply (new, r6 R6-M2b)

- **File · key:** `staff_view.staff_summary`, which already renders notes with `NOTE_LABEL_TR`
  ("Hastanın sözleri", D13, signed).
- **Problem:** r6 P2: `vision_change` "cift gorme yok ama … zikzak isiklar simsekler oluyo" abstained, the
  next reply gave no, and "The aura is gone from the record"; "'Görme değişikliği: Hayır' … stand[s]
  alone." r6 fix (b): "attach the abstained reply verbatim to the item as a staff-only note".
- **Proposed (owner chooses):**
  - [ ] (a) reuse the signed D13 label as it is: `Görme değişikliği: Hayır (Hastanın sözleri: …)`. No new
    label is needed.
  - [ ] (b) a new label that says it was the first reply: `Hastanın ilk cevabı`.
- **Safety effect:** none on triage; the aura reaches the doctor without any new patient text.
- **If not adopted (no label decision):** (a) can ship under the signed D13 label; only (b) needs this row.
- **Code:** waiting (r6 R6-M2b).
- **Decision:** Open: no favoured option between (a) and (b).

### S3. Age and sex not asked before RED (new, r5 R5-M9)

- **File · key:** `staff_view.handoff` (`age`, `sex` are omitted when not answered); new `tr.ts` key
  `staff.handoffAgeSexMissing`, shown under D6 "Yaş / cinsiyet".
- **Problem:** r5 P4 and P6: "age and sex null"; r6: "Age and sex were null in both RED handoffs (R5-M9)."
- **Proposed label:** `Sorulmadı, lütfen hastaya sorun` ([ ] or r5's wording `Sorulmadı, lütfen sorun`).
- **Safety effect:** staff are prompted for age and sex at the start of a RED.
- **If not adopted:** the field is simply absent.
- **Decision:** Open: no favoured option between the two wordings.

### S4. Bleeding-risk medicine line (new, r5 R5-M9)

- **File · key:** new `tr.ts` key `staff.handoffBleedingRisk`; classes from P1.
- **Proposed label:** `Kanama riskini artırabilecek ilaç (doğrulanmadı)`, followed by the names the
  patient said.
- **Shown on (owner chooses):** [ ] every RED handoff [ ] only RED from `blood_vomit_stool` or
  `severe_bleeding`.
- **Safety effect:** staff see antiplatelet, anticoagulant or NSAID use at once on a bleeding RED.
- **If not adopted:** staff read the raw list.
- **Co-sign:** pharmacist (P1).
- **Decision:** Open: no favoured option on where it is shown; the classes come from P1, which is open.

### S5. Implied "no" from "Hiçbiri" (new, r5 R5-M5, r6 R6-M5)

- **File · key:** staff summary rendering of an implied negative (`engine._implied_facts`, shown through
  `summary.py` / `staff_view.staff_summary`).
- **Problem:** r5 P7: "The implied 'Diyabet: Hayır' came from 'Hiçbiri' after 'ben bilmemek, hiç doktor
  gitmemek' … staff read it as excluded." r6 P7: "babam seker var. ben bilmiyorum, hic doktor yok. hicbiri
  yani" → implied diabetes and hypertension = Hayır.
- **Proposed label (owner chooses), shown to staff in place of "Hayır" for an implied negative:**
  - [ ] `Bilinen tanı yok (hasta söylemedi)` (r5)
  - [ ] `Tanı konmamış ya da bilinmiyor` (r6)
- **Scope:** staff summary only. The patient's end check still shows the implied value for the patient to
  confirm (P2). Not implying a negative at all when the reply says the patient does not know is code (r6
  R6-M5) and needs no sign-off.
- **Safety effect:** staff no longer read an untested patient as "no diabetes".
- **If not adopted:** "Diyabet: Hayır" stays for an untested patient.
- **Co-sign:** clinician (meaning of the record).
- **Decision:** Open: no favoured option between the two labels.

### S6. Conflict between `cp_sweat_breath = no` and `exertional_dyspnea = yes` (new, r5 R5-M1)

- **File · key:** `staff_view.py`, a new constant beside `CONFLICT_TEXT_TR`.
- **Needed only if** A1 (b) is chosen (combined item kept). With A1 (a) the contradiction cannot arise in
  the same way.
- **Proposed label:** `Göğüs ağrısıyla nefes darlığına "Hayır", eforla nefes darlığına "Evet" dedi: kontrol edin`
- **Safety effect:** staff see the contradiction r5 P1 showed.
- **If not adopted:** the record contradicts itself silently.
- **Co-sign:** clinician.
- **Decision:** Open: no favoured option; it is needed only with A1 (b), and A1's favoured option is (a).

## U. Patient-web copy

### U1. Lead-in for a told red flag (r3 C2)

- **Where:** `apps/patient-web/src/i18n/tr.ts` · `booth2.guide.told` (and `en.ts`, `ar.ts`, `ru.ts`), used
  when `question.told` is set.
- **Current text (tr):** "Anlattıklarınızdan not aldım: {label}: {value}. Önemli olduğu için bir kez daha
  soruyorum." (then the pack question, verbatim).
- **Proposed text (tr):** "Söylediğiniz: “{label}: {value}”. Doğru mu?"
  - en: "You told me: “{label}: {value}”. Is that right?"
  - ar: "قلتم لنا: «{label}: {value}». هل هذا صحيح؟"
  - ru: "Вы сказали: «{label}: {value}». Верно?"
- **Where it lives (owner chooses):** [ ] pack-level template under sign-off (new DSL field) [ ]
  `content/phrases/ui_phrases_*.yaml` [ ] keep in the app catalogue.
- **Open point:** it replaces the question with a confirmation. "Evet" records the told value; "Hayır" or
  anything unclear asks the pack question verbatim. For a red flag the told value is always "yes", so
  "Evet" fires RED.
- **Evidence:** r5: "'dedim ya' re-asks of P1 chest pain, P2 headache, P5 fever, P4 black stool and P6
  weakness … with `question.told` sent"; r6: "The harness does not show the told prefix … (signed C2 is
  still open)" ("signed" is r6's wording; revision 7 records C2 as open). Neither round could observe the
  real lead-in.
- **Evidence favours:** rounds 5 and 6 do not bear on it (the harness hid the told prefix).
- **Safety effect:** P2 holds. The patient confirms a summary rather than answering the pack question.
- **If not adopted:** the current lead-in stays.
- **Co-sign:** clinician (red-flag handling).
- **Decision:** Open: no favoured option: where the template lives.

### U2. "Anlattıklarınızdan anladığım" read-back lead-in (r3 C3)

- **Where:** `tr.ts` · `chat.factIntro` / `chat.factCheck` (end check), or the U1 slot.
- **Current text (tr):** factIntro "Anlattıklarınızdan birkaç şeyi doğru anlamış mıyım, bir bakalım.";
  factCheck "{label}: {value}. Doğru anlamış mıyım?"
- **Proposed text (tr):** "Anlattıklarınızdan anladığım: {label}: {value}. Doğru mu?"
  - en: "From what you told me, I understood: {label}: {value}. Is that right?"
  - ar: "فهمت مما أخبرتموني به: {label}: {value}. هل هذا صحيح؟"
  - ru: "Из Вашего рассказа я понял(а): {label}: {value}. Верно?"
- **Use (owner chooses):** [ ] end-check card [ ] urgent items with a pending yes [ ] both
- **Evidence:** r6 m6: "Duplicate 'Ağrının yeri' labels and a triple onset in the readback (P3, P5)";
  earlier rounds "evet dedim ya", "bel dedim ya".
- **Evidence favours:** rounds 5 and 6 do not bear on the choice; the r6 readback problem is code.
- **Safety effect:** none on triage.
- **If not adopted:** current copy stays.
- **Decision:** Open: no favoured option: where the line is used.

### U3. Neutral acknowledgement of a fear (r3 C4)

- **Where:** new booth line, shown once when a deterministic fear cue is found ("bu tümör mü?",
  "korkuyorum").
- **Current:** nothing is said; the fear goes to staff only (`handoff.concerns`, D11/D12).
- **Proposed text (tr), owner chooses:**
  - [ ] "Endişenizi doktorunuza ileteceğiz." en "We will pass your concern on to your doctor." / ar "سننقل
    قلقكم إلى طبيبكم." / ru "Мы передадим Ваше беспокойство врачу." Only if the concern really reaches the
    doctor (revision 2 removed "Yanıtlarınız doktorunuza iletilecek.").
  - [ ] "Endişenizi not aldım." en "I have noted your concern." / ar "لقد سجّلت قلقكم." / ru "Я записал(а)
    Ваше беспокойство."
  - [ ] "Endişenizi görevliye ileteceğiz." en "We will pass your concern on to the staff." / ar "سننقل
    قلقكم إلى الموظفين." / ru "Мы передадим Ваше беспокойство сотрудникам."
- **Evidence:** r5 P2 (tumour fear): "P2's answer-turn fear was not acknowledged and caused an abstention";
  r6 m3: "Fear not acknowledged (P2, twice)", "'tümör mü?' asked twice".
- **Evidence favours:** a line that promises only what happens. Today the concern reaches the staff
  handoff and staff summary, which matches "Endişenizi not aldım." or the staff version.
- **Safety effect:** none on triage; no reassurance and no LLM text.
- **If not adopted:** the patient repeats the fear unanswered.
- **Decision:** Open: the favoured line names two wordings ("Endişenizi not aldım." or "Endişenizi görevliye ileteceğiz.") without choosing one.

---

## Not proposed here

These were raised in rounds 5 and 6 but were not in the task list for this round. Each would need its own
sign-off row later:
- Open `t_pain` on any presence item, so that E5 applies outside `pain_present` (r5 R5-M6).
- Align each pack's RED screen script with its RED triage text (r5 R5-m6).
- Reword `chronic_illness_list` so that it stands alone (r5 R5-m5).
- `contains` implications in the decision tables (r5 R5-m2), except as part of D2 (b).
- An aggravating/relieving item for musculoskeletal pain (r6 m7).
- r3 E8 is closed: revision 7 records it as not adopted (#58 kept).

Code-only fixes from rounds 5 and 6 (AI warm-up R6-M1, reader fixes R6-M3/R6-M6, medicine-list hygiene
R6-M4, story pain sites R6-M7, harness parity R5-H1) need no sign-off and are not listed.

## Cross-reference: r3 id to r4 id

| r3 | r4 | r3 | r4 | r3 | r4 |
| --- | --- | --- | --- | --- | --- |
| A1a | C1 | B2a | B12 | B4b | B5 |
| A2 | C2 | B2b | B13 | B5a | B10 |
| A3 | A15 | B2c | B14 | B5b | B6 |
| A5b | A12 | B2d | B15 | B5c | B7 |
| A5c | B2 | B2e | B16 | B5d | B8 |
| A6 (shared) | C3 | B2f | B17 | B5e | B9 |
| A6a | C3a | B2g | B18 | B5f | A13 |
| A6b | C3b | B2h | P3 | B6 | A14 |
| A6c | C3c | B3a | P2 | B7 | B11 |
| A6d | C4 | B3b | P4 | C1g | C6 |
| B1a | A9 | B3c | B20 | C2 | U1 |
| B1b | A10 | B3d | B21 | C3 | U2 |
| B1c | A11 | B3e | A16 | C4 | U3 |
| B1d | A6 | B3f | B22 | C5 | C5 |
| B1e | A7 | B4a | B4 | F1 | E1 |
| B1f | A8 | | | F2 | E2 |

New rows: A1, A2, A3, A4, A5, B1, B3, B19, D1, D2, P1, P5, S1-S6.

---

## How to sign

The steps follow [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md),
[content/decision/README.md](../../content/decision/README.md) and the packs README. Never add a signature
on someone's behalf.

1. **Decide.** Each signer ticks one box per row in their part (Approve, Change with the new wording
   written next to it, or Reject) in a copy of this file or in the PR review. Where a row offers options,
   tick one option as well. A row with no option ticked cannot be built "as proposed" and stays open, as in
   revision 7. A row with a **Co-sign** line needs both signers.
2. **Packs (Part I A-C, Part II P2-P4).** An engineer edits the approved rows into `content/packs/**`, bumps
   each changed pack's `version`, and lists every new `PackRegistry.pack_hash` under *Pending re-signoff* in
   `content/packs/SIGNOFF.md`. A new number carries the marker `"TODO: requires clinical sign-off"` until it
   is set. Rows that need a DSL or engine change (A2 `deny_cues`, A13 staff note, A15 `ask_when`, C1 derived,
   C2 (b), C3 aliases, D1 (b), D2 (b)) land with that change and its tests first.
3. **Translations.** Every changed pack's `i18n/<lang>/<pack>.yaml` gets the new texts with `draft: true`,
   `signoff: null` and the new `source_sha256`. A native-speaking clinician reviews each file and sets
   `draft: false` and `signoff: {by, role, at}`. Until then that language is not offered in production.
4. **Sign-off record.** The signer replaces each `signoff` marker with `{by, role, at}`; then the hashes
   move from *Pending re-signoff* to the signed table and a revision row (revision 8) is added describing
   the change, in the same PR. The revision row lists the rows built and the rows left open.
5. **Contracts.** A15 changes P6 in `docs/contracts/safety-properties.md`, in the same PR as the pack change
   it allows, and is named in the revision row.
6. **Decision tables (A1, A2, B3, D1, D2).** A changed table bumps its `version`; the clinician's sign-off is
   recorded in the revision row and the table's `signoff` record. D2 (a) must not ship without a validator
   rule for trigger items.
7. **Lexicon (P1, P5).** `content/lexicon/medicines_tr.yaml` bumps its `version`; the pharmacist's sign-off
   is recorded in the revision row and the file's `signoff` record.
8. **Copy and staff text (Part III).** Record the decision in the PR that changes `tr.ts`, `en.ts`, `ar.ts`,
   `ru.ts` or `staff_view.py`, and in the SIGNOFF.md revision row. Staff text stays Turkish only.
9. **Check.** `cd packages/protocols && .venv/bin/pytest tests/test_content_packs.py tests/test_decision_model.py tests/test_medicines.py tests/properties -q`,
   the API tests and `apps/patient-web/tests/unit/signoff.test.ts`; the list of values still waiting for
   sign-off (ops console) must be empty before production.
