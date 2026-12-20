# Sign-off revision 23: past history, family history, siblings, children, pregnancy to 60 (drafts)

Source: owner decision 84 (`pivot/decisions.md`). Constraints taken from decisions 15 (never ask what the
appointment gives: name, sex, age, department, doctor), 1 (on-prem: full interview, red column only), 75
(paediatric answerer: parent or child), 80 (Turkish lines signed by the owner), 81 and 83 (revision 22 is built
first; this sits on top of it). Base read: `origin/main` (packs as on `claude/signoff-r21`, which has the same pack
versions), the signed form map `content/forms/muayene.yaml` (`muayene-1`) on `claude/rb-wire-previsit`, the draft
fixture `packages/protocols/tests/fixtures/muayene_map.draft.yaml`, `docs/contracts/onprem-v1.md` section 10, and
`signoff-r22-drafts.md`. Nothing in the repository was changed, nothing was compiled or run: every reader list
below is **not tested**. `<date>` in a `signoff:` field is the day the owner signs.

Versions (revision 22 bumps `common` to 0.1.12 for SC9): `common` 0.1.12 → **0.1.13**, `common_cocuk` 0.1.4 →
**0.1.5**; optional: `ddx_abdominal_pain` 0.1.5 → 0.1.6, `content/ddx/weights.yaml` 0.1.1 → 0.1.2. Revision 22's
SC5 already adds "Kalp yetmezliği" to the cardiology `heart_history` list; nothing here duplicates it (the family
list below has no heart-failure option).

Translations (en/ar/ru) are **AI drafts**, unsigned. Every Turkish string is new owner-sign text.

---

## BLUF

- **The form has almost no structured place for this.** In `muayene-1` the past and family history are two
  sub-headings of the story text `9900_TC` ("Özgeçmiş", "Soygeçmiş"). The only structured history fields are
  `4552_LS` "Yaşayan Sayısı" (obstetric visits only, from `living_children`, which is never asked), `momBlood` and
  `dadBlood` (never asked), `2663_TC` last period, and the obstetric counts. There is **no sibling field and no
  children field** outside `4552_LS`. Everything drafted here lands as sentences under "Soygeçmiş" / "Özgeçmiş".
- **What is missing today:** the family-history question exists but is `doctor_completes` (never asked, in any
  department); siblings and children have no item; paediatrics has no past-history item at all (no chronic illness,
  no surgery, no family history). Pregnancy is asked of women 12 to 55 (adult packs) and from 12 (paediatrics).
- **Drafted (default set):** 9 adult items (2 sibling counts, 4 children items + 1 list, family history asked with 3
  more options, 1 family detail), the pregnancy upper bound 55 → 60, and 5 paediatric items (2 sibling counts,
  chronic illness, surgery, family history; reusing or adding their list follow-ups).
- **Questions added (adult, every department):** 3 for a patient under 18 or with no age from the appointment, 4
  for an adult with no children, **7 typical** for an adult with children (5 when the patient says the split, e.g.
  "bir kızım iki oğlum var", in the first answer), **9 worst**, **11 worst** for a woman of 56 to 60 (pregnancy and
  the periods question it opens). Paediatrics: **5 typical, 8 worst**.
- **New Turkish spoken text (default set): 1,363 characters** (adult 892, paediatric 471). Optional extras: 247.
- **I advise against:** narrowing the pregnancy lower bound from 12 to 18 (the decision text says "over 18"; the
  safe reading is "widen the top to 60, keep 12"); a per-child loop (sex and health per child; the engine has no
  repeating item, and it would make a family of five ask 10 questions); auto-filling `4552_LS` from the new children
  counts; asking family and past history of a child who answers for themself (decision 75).

---

## 1. Gap analysis

"Adult packs" = the 25 departments that include `common` (8 of them also `common_genel`); "paediatrics" = `pediatri`
(includes `common_cocuk` only). Age and sex come from the appointment (`identity_verified` in
`previsit_flow.enter_interview`); none of the items below ever asks them.

### 1.1 Form fields and story headings (muayene-1, onprem-v1 §10)

| Form place | What the form expects | Item that fills it today | Who is asked today | Gap |
|---|---|---|---|---|
| `9900_TC` › Özgeçmiş: past and chronic illness | illnesses | `chronic_illness` (T1) → `chronic_illness_list`; `diabetes`, `hypertension` (T1; last for under-40s outside kardiyoloji, endokrinoloji, nefroloji); `high_cholesterol` (T2); dahiliye `chronic_conditions` (T1); kardiyoloji `heart_history` (T2, + heart failure in r22) | adult packs, all ages, both sexes | **paediatrics: no item** |
| `9900_TC` › Özgeçmiş: surgery | operations | `previous_surgery` (T1) → `surgery_list` | adult packs | **paediatrics: no item** |
| `9900_TC` › Özgeçmiş: obstetric history | G/P/A, D&C, ectopic, living | `gravida`, `parite`, `abortus` (T2, module `obstetric`); `dc_count`, `ectopic_count`, `living_children` `doctor_completes` | women with `pregnancy` = yes (any adult dept); every woman in kadin_dogum (`t_kd_obstetric`) | living children never asked |
| `9900_TC` › Özgeçmiş: declared blood group, fall risk | | `blood_group`, `father_blood_group`, `fall_risk`: `doctor_completes` | nobody | not in scope (decision 84 does not name them) |
| `6000110_LS` Diyabet hastası mı? | `2` Evet / `1` Hayır | `diabetes` | adult packs | paediatrics: none (not in scope) |
| `201870_TC`, `201871_LS`, `8317_LS`, `5432_LS`, `8319_LS` | obstetric counts | as above | as above | — |
| `4552_LS` Yaşayan Sayısı | `0`–`15`, obstetric visits only | `living_children` (`doctor_completes`) | **nobody** | always empty; see §4 (optional, advised against) |
| `2663_TC` SAT | date | `lmp_days_ago` | obstetric module | — |
| `momBlood` / `dadBlood` | blood group lists | `blood_group` / `father_blood_group` (`doctor_completes`) | nobody | not in scope |
| `9900_TC` › Soygeçmiş: family history | family illnesses | `family_history` (multi, T2, **`doctor_completes`**): read only when the open story tells it ("annemde şeker var") | **nobody is asked** | **asked nowhere; paediatrics: no item** |
| `9900_TC` › Soygeçmiş: siblings | (no field) | none | nobody | **no item** |
| `9900_TC` › Soygeçmiş: children | (no field; `4552_LS` only in obstetric visits) | none | nobody | **no item** |
| `9900_TC` › Şikâyet ve seyir: current pregnancy | | `pregnancy` (T0, module `pregnancy`) → `pregnancy_confirmed`, `gestation_weeks` | adult packs: sex `kadin`/`belirtmek_istemiyorum` and age 12–55 or age unknown; paediatrics: girls from 12 | **56–60 not asked** |

`9900_TC` sub-headings come from `story.NOTE_HEADINGS`; `family_history` is the only item filed under "family"
(Soygeçmiş) today (`story._STEP`). The new items must be added to that map (code, §6).

### 1.2 Every reader of `pregnancy` (what widening to 60 touches)

| Where | What it does | Effect of 56–60 being asked |
|---|---|---|
| common `t_obstetric`, `t_ddx_pregnancy_detail` | "yes" opens G/P/A, `pregnancy_confirmed`, `gestation_weeks` | correct: a told pregnancy at 57 gets its detail |
| common `t_ddx_menstrual` (`pregnancy` in no/unknown, age ≥ 45) | opens `periods_stopped`, `periods_regular` | **side effect:** today a woman over 55 never reaches this module, because `pregnancy` is unanswered and a predicate on an unanswered item is false (`triage.evaluate_predicate`). After widening, 56–60 get `periods_stopped` (protected from 45: always asked) = **+1 question**, and `periods_regular` (T2) if the budget allows. Clinically wanted (post-menopausal status), but it is a change. |
| common `t_ddx_lmp_when_unsure`, `t_ddx_rh_negative` | LMP when unsure; anti-D | rare at 56–60 |
| common `y_pregnancy_possible`, `y_pregnancy_known` | cloud YELLOW | an "unknown" at 56–60 is YELLOW (cloud). On-prem: no level (decision 1) |
| common precedence `{before: sex/age_years, after: pregnancy, unless_told}` | ordering | none (age and sex are answered from the appointment) |
| kadin_dogum `t_kd_warning` → `r_preg_*` RED rules | pregnancy "yes" opens the four obstetric red flags | correct: a pregnant 57-year-old gets the red-flag questions; RED rules read the flags, not `pregnancy` |
| kadin_dogum `t_ddx_menstrual_gyn` (`pregnancy` in no/unknown) | menstrual module in gynaecology | same side effect as above for 56–60 (T1 there) |
| ddx_obgyn `t_gyn_not_pregnant` (`not pregnancy = yes`), `t_obs_pregnant` | | unchanged (the `not` form already holds for an unanswered pregnancy) |
| ddx_abdominal_pain `y_abd_possible_pregnancy` | reads `pregnancy` with `abd_period_late`, whose module `abd_ddx_gyn` is gated **12–55 by its own trigger** | cannot fire at 56–60 unless that gate also widens (optional item O-2) |
| `content/ddx/weights.yaml` `abd_f_pregnant` / `abd_f_not_pregnant` | ectopic weight ±; ordering only | `abd_f_age_over_55` (ectopic −6.0 over 55, "same gate as the signed pregnancy trigger") then contradicts a "yes" at 56–60 (optional item O-3) |
| `content/decision/kadin_dogum.yaml` likelihoods and alerts | ordering, story alerts | none |
| `red_core.RED_CORE_SLOTS` `("pregnancy",)` | cloud RED core asks it "only for the women its signed trigger selects" | cloud only: a RED session of a woman 56–60 asks it inside `RED_CORE_MAX_QUESTIONS`. On-prem has no RED core |
| `story._pregnancy_stated`, `narrative_fill` (told "hamileyim"), `understand._PREGNANCY_ITEMS`, grounding lane class `pregnancy` | told/stated pregnancy | none (age-independent) |
| form map `obstetric: when {pregnancy: [yes]}`, ehr_map "Aktif gebelik var mı?" | fills obstetric fields for a "yes" | correct |

No RED rule reads `pregnancy` directly. Widening is safe; the only interview change beyond the question itself is
the menstrual module opening for 56–60.

---

## 2. Adult items (`common.yaml` 0.1.13)

### Where they sit in the flow

After the department's own questions and the existing history block (allergies, medicines, chronic illness,
surgery, the under-40 risk screen), as one family block, before the end of the interview (on-prem: before the story
approval; cloud: never in the RED core). Pregnancy stays where it is (T0, early).

Order inside the block: sisters → brothers → has children → daughters → sons → children's health → its list →
family history → its detail. Counts first (easy to answer), conditions last.

```yaml
modules:
  # Pack revision 23 (sign-off item H3, owner decision 84): the children block for adults.
  - {id: children_core, title_tr: "Çocuklarınız"}
  - {id: children_detail, title_tr: "Çocuklarınız hakkında"}
  - {id: children_health_detail, title_tr: "Çocuklarınızın sağlığı"}
  # Pack revision 23 (sign-off item H4).
  - {id: family_detail, title_tr: "Ailede hastalık hakkında"}
```

### H1. Sisters — `siblings_sisters`

```yaml
  # Pack revision 23 (sign-off item H1, owner decision 84): siblings, every age (the decision gives no age limit).
  # Record only: no rule reads it. Story: Soygeçmiş.
  - id: siblings_sisters
    kind: number
    tier: T1
    section: history
    label_tr: "Kız kardeş sayısı"
    text_tr: "Kaç kız kardeşiniz var?"
    text_proxy_tr: "Hastanın kaç kız kardeşi var?"
    help_tr: "Ablalarınızı da sayın. Kız kardeşiniz yoksa sıfır diyebilirsiniz."
    why_tr: "Bazı hastalıklar ailede daha sık görülür, bu yüzden ailenizi de soruyoruz."
    min: 0
    max: 20
```

- Fills: `9900_TC` › Soygeçmiş ("2 kız kardeşi var"). No structured field.
- Eligibility: every patient in an adult pack (no age or sex gate).
- en: label "Number of sisters"; text "How many sisters do you have?"; proxy "How many sisters does the patient
  have?"; help "Count older sisters too. If you have none, you can say zero."
- ar: label "عدد الأخوات"; text "كم أختًا لديكم؟"; proxy "كم أختًا لدى المريض؟"; help "احسبوا الأخوات الأكبر سنًا أيضًا. إن لم يكن لديكم أخوات يمكنكم قول صفر."
- ru: label "Число сестёр"; text "Сколько у Вас сестёр?"; proxy "Сколько сестёр у пациента?"; help "Считайте и старших
  сестёр. Если сестёр нет, можно сказать «ноль»."
- Spoken: 23 + 29 = **52**.

### H2. Brothers — `siblings_brothers`

```yaml
  - id: siblings_brothers
    kind: number
    tier: T1
    section: history
    label_tr: "Erkek kardeş sayısı"
    text_tr: "Kaç erkek kardeşiniz var?"
    text_proxy_tr: "Hastanın kaç erkek kardeşi var?"
    help_tr: "Ağabeylerinizi de sayın. Erkek kardeşiniz yoksa sıfır diyebilirsiniz."
    why_tr: "Bazı hastalıklar ailede daha sık görülür, bu yüzden ailenizi de soruyoruz."
    min: 0
    max: 20
```

- en: "Number of brothers"; "How many brothers do you have?"; proxy "How many brothers does the patient have?"
- ar: "عدد الإخوة"; "كم أخًا لديكم؟"; proxy "كم أخًا لدى المريض؟"
- ru: "Число братьев"; "Сколько у Вас братьев?"; proxy "Сколько братьев у пациента?"
- Spoken: 25 + 31 = **56**.

**Replies H1/H2 must read** (reader cases to add to `answers_tr.yaml`; the kin-word parts need code, §6):

| Reply | To | Reading |
|---|---|---|
| "iki", "2", "iki tane", "2 tane var" | either | 2 |
| "yok", "hic yok", "kiz kardesim yok" | either | 0 (checked; "hiç" to a "kaç …" question is already 0, r23) |
| "bi tane", "bir ablam var" | sisters | 1 |
| "iki ablam bir abim var" | sisters | 2, and `siblings_brothers` 1 told (code: abla → sister, abi/ağabey → brother) |
| "kardesim yok", "tek cocugum ben", "hic kardesim yok" | sisters | 0, and brothers 0 told (code) |
| "bir kiz kardesim var bir de abim" | sisters | 1, brothers 1 told |
| "bilmiyom", "hatirlamiyorum" | either | unknown |

**Must not:** "3 kardesiz" ("we are three", self included) is never 3 sisters: no reading, asked as written (or a
told total of 2 siblings for the story only, if code is added); "tek cocugum" to H3 (has children) is "one child",
but "ben tek cocugum" to H1 is "only child": the reader must not carry one into the other (both checked);
"esimin iki kiz kardesi var" (the spouse's) gives no reading.

### H3. Has children — `children_any` (adults 18+)

```yaml
  # Pack revision 23 (sign-off item H3, owner decision 84): adults only; first whether there are children.
  - id: children_any
    kind: yes_no
    tier: T1
    module: children_core
    section: history
    label_tr: "Çocuk sahibi"
    text_tr: "Çocuğunuz var mı?"
    text_proxy_tr: "Hastanın çocuğu var mı?"
triggers:
  - id: t_children_core
    when: {item: age_years, gte: {value: 18, signoff: {by: "<owner, clinician role>", role: "clinician", at: "<date>"}}}
    activate_modules: [children_core]
  - id: t_children_detail
    when: {item: children_any, eq: "yes"}
    activate_modules: [children_detail]
```

- Eligibility: age from the appointment ≥ 18, both sexes. Age missing from the appointment: not asked
  (conservative; the doctor sees "Sorulmadı").
- en: "Has children"; "Do you have children?"; proxy "Does the patient have children?"
- ar: "لديه أطفال"; "هل لديكم أطفال؟"; proxy "هل لدى المريض أطفال؟"
- ru: "Есть дети"; "У Вас есть дети?"; proxy "У пациента есть дети?"
- Spoken: 17 + 23 = **40**.

### H4/H5. Daughters and sons — `children_daughters`, `children_sons`

The decision asks "how many, and their sex". The engine has no repeating item (kinds: yes/no, single, multi,
number, scale, free text), so "sex per child" is two counts. The total is their sum (story and, optionally,
§4). Two counts are as short as "how many" + "how many are girls", and need no arithmetic in the engine.

```yaml
  - id: children_daughters
    kind: number
    tier: T1
    module: children_detail
    section: history
    label_tr: "Kız çocuk sayısı"
    text_tr: "Kaç kız çocuğunuz var?"
    text_proxy_tr: "Hastanın kaç kız çocuğu var?"
    help_tr: "Kız çocuğunuz yoksa sıfır diyebilirsiniz."
    min: 0
    max: 15
  - id: children_sons
    kind: number
    tier: T1
    module: children_detail
    section: history
    label_tr: "Erkek çocuk sayısı"
    text_tr: "Kaç erkek çocuğunuz var?"
    text_proxy_tr: "Hastanın kaç erkek çocuğu var?"
    help_tr: "Erkek çocuğunuz yoksa sıfır diyebilirsiniz."
    min: 0
    max: 15
```

- en: "Number of daughters" / "How many daughters do you have?" / proxy "How many daughters does the patient have?";
  "Number of sons" / "How many sons do you have?" / proxy "How many sons does the patient have?"
- ar: "عدد البنات" / "كم بنتًا لديكم؟" / "كم بنتًا لدى المريض؟"; "عدد الأبناء" / "كم ابنًا لديكم؟" / "كم ابنًا لدى المريض؟"
- ru: "Число дочерей" / "Сколько у Вас дочерей?" / "Сколько дочерей у пациента?"; "Число сыновей" / "Сколько у Вас
  сыновей?" / "Сколько сыновей у пациента?"
- Spoken: 22 + 28 = **50**; 24 + 30 = **54**.
- Max 15 each, the form's own list for `4552_LS`; a larger family is written in the story.

### H6. Children's health — `children_health` (+ list)

```yaml
  - id: children_health
    kind: yes_no
    tier: T1
    module: children_detail
    section: history
    label_tr: "Çocuklarda süregen sağlık sorunu"
    text_tr: "Çocuklarınızdan birinin sürekli bir sağlık sorunu var mı?"
    text_proxy_tr: "Hastanın çocuklarından birinin sürekli bir sağlık sorunu var mı?"
    # One child: the singular wording (same meaning, same answers).
    text_variants:
      - when:
          any:
            - all:
                - {item: children_daughters, gte: {value: 1, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
                - {item: children_daughters, lte: {value: 1, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
                - {item: children_sons, lte: {value: 0, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
            - all:
                - {item: children_sons, gte: {value: 1, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
                - {item: children_sons, lte: {value: 1, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
                - {item: children_daughters, lte: {value: 0, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
        text_tr: "Çocuğunuzun sürekli bir sağlık sorunu var mı?"
    why_tr: "Bazı hastalıklar ailede daha sık görülür, bu yüzden soruyoruz."
  - id: children_health_list
    kind: free_text
    tier: T1
    module: children_health_detail
    section: history
    label_tr: "Çocuklardaki sağlık sorunları"
    text_tr: "Hangi sağlık sorunu var? Hangi çocuğunuzda olduğunu da söyleyebilirsiniz."
    text_proxy_tr: "Hangi sağlık sorunu var? Hastanın hangi çocuğunda olduğunu da söyleyebilirsiniz."
    allow_skip: true
triggers:
  - id: t_children_health_detail
    when: {item: children_health, eq: "yes"}
    activate_modules: [children_health_detail]
```

- **Per-child detail cap:** one yes/no for all children and one short free-text answer, never a question per
  child. The patient names the child in their own words ("büyük oğlumda astım"); the reply goes into the story
  as said. Skipping rule: asked only when `children_any` = yes (module); the list only after a "yes".
- Both counts 0 (a "yes" to H3, then 0 and 0): H6 is still asked; harmless. A code guard can skip it (§6).
- en: "Long-term health problem in a child"; "Does one of your children have an ongoing health problem?"; variant
  "Does your child have an ongoing health problem?"; proxy "Does one of the patient's children have an ongoing
  health problem?"; list "Which health problem is it? You can also say which child has it." / proxy "… which of the
  patient's children has it."
- ar: "مشكلة صحية مزمنة لدى أحد الأطفال"; "هل يعاني أحد أطفالكم من مشكلة صحية مستمرة؟"; variant "هل يعاني طفلكم من
  مشكلة صحية مستمرة؟"; proxy "هل يعاني أحد أطفال المريض من مشكلة صحية مستمرة؟"; list "ما هي هذه المشكلة الصحية؟ يمكنكم
  أيضًا ذكر أي طفل يعاني منها." / proxy "… أي طفل من أطفال المريض يعاني منها."
- ru: "Хроническая проблема со здоровьем у ребёнка"; "Есть ли у кого-то из Ваших детей постоянная проблема со
  здоровьем?"; variant "Есть ли у Вашего ребёнка постоянная проблема со здоровьем?"; proxy "Есть ли у кого-то из
  детей пациента постоянная проблема со здоровьем?"; list "Какая это проблема со здоровьем? Можете также сказать, у
  какого ребёнка." / proxy "… у какого из детей пациента."
- Spoken: 57 + 45 + 64 = **166**; list 73 + 80 = **153**.

**Replies H3–H6 must read:**

| Reply | To | Reading |
|---|---|---|
| "var", "evet var", "var iki tane", "olmaz mi" | H3 | yes (with "iki tane": a told total for the story; the counts are still asked) |
| "yok", "olmadi", "cocugum olmadi", "evlenmedim" | H3 | no ("evlenmedim" checked) |
| "bir kizim bir oglum var", "2 kiz 1 erkek" | H3 | yes, and `children_daughters` 1 / 2, `children_sons` 1 told (code) → the two count questions become a check, not a question |
| "iki oglum var" | H3 | yes, `children_sons` 2 told; daughters still asked |
| "iki", "iki tane", "2" / "yok", "hic" | H4, H5 | 2 / 0 |
| "kizim yok iki oglum var" | H4 | 0, and `children_sons` 2 told |
| "yok hepsi saglikli", "cok sukur yok" | H6 | no |
| "var buyuk oglumda astim var" | H6 | yes, and the list told "astım (büyük oğlunda)" |
| "kizim seker hastasi", "oglumda epilepsi" | H6 | yes + told list |

**Must not:** "bir cocugum vardi vefat etti" (a child who died) is never read as a yes to H3 nor as a count: it is
kept as said for the doctor (story, verbatim), the H3 answer is checked, and nothing presses further; "torunum var"
(grandchild) gives no reading; "kizim getirdi beni" (my daughter brought me) to any question gives no count;
"ben tek cocugum" to H3 is not "one child" (checked).

### H7. Family history asked — `family_history` (change of a signed item)

Today: `tier: T2`, `doctor_completes: true` (never asked; pack revision 11, "shorten the core"). Draft: asked of
every patient in an adult pack, as the last question of the family block, with three more options aligned to the
ICD-11 family-history chapter (QC64.0 diabetes, QC67 circulatory incl. high blood pressure and early heart disease,
QC69 stroke, QC61 cancer, QC6Y other) that the ICD suggestion lane already uses. The form has no option list for
Soygeçmiş (free text), so the list is ours.

```yaml
  # Pack revision 23 (sign-off item H7, owner decision 84): asked (was doctor_completes since revision 11);
  # three more options. weights.yaml (kardiyoloji ACS) still reads early_heart only.
  - id: family_history
    kind: multi_choice
    tier: T1
    section: history
    label_tr: "Ailede hastalık"
    text_tr: "Anne, baba ya da kardeşlerinizde bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    text_proxy_tr: "Hastanın anne, baba ya da kardeşlerinde bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    # No brothers and no sisters: the wording leaves the siblings out.
    text_variants:
      - when:
          all:
            - {item: siblings_sisters, lte: {value: 0, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
            - {item: siblings_brothers, lte: {value: 0, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
        text_tr: "Anne ya da babanızda bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    why_tr: "Bazı hastalıklar ailede daha sık görülür, bu yüzden soruyoruz."
    options:
      - {code: diabetes, text_tr: "Şeker hastalığı"}
      # Pack revision 23 (sign-off item H7).
      - {code: hypertension, text_tr: "Yüksek tansiyon", aliases_tr: ["tansiyon", "tansiyonu var", "tansiyon hastası"]}
      - {code: early_heart, text_tr: "Anne, baba, kardeş ya da çocuklarınızdan birinde erken yaşta kalp krizi, stent ya da bypass (erkeklerde 55, kadınlarda 65 yaşından önce)"}
      # Pack revision 23 (sign-off item H7).
      - {code: stroke, text_tr: "İnme (felç)", aliases_tr: ["felç", "felç geçirdi", "inme geçirdi", "beyin kanaması", "beyin pıhtısı"]}
      # Pack revision 23 (sign-off item H7).
      - {code: cancer, text_tr: "Kanser", aliases_tr: ["kanserdi", "kanserden", "tümör", "ur"]}
      - {code: other, text_tr: "Başka bir hastalık"}
      - {code: none, text_tr: "Hiçbiri"}
  # Pack revision 23 (sign-off item H8): what the other illness or the cancer was, and in whom.
  - id: family_history_detail
    kind: free_text
    tier: T1
    module: family_detail
    section: history
    label_tr: "Ailedeki hastalık (ayrıntı)"
    text_tr: "Hangi hastalık? Ailenizde kimde olduğunu da söyleyebilirsiniz."
    text_proxy_tr: "Hangi hastalık? Hastanın ailesinde kimde olduğunu da söyleyebilirsiniz."
    allow_skip: true
triggers:
  - id: t_family_detail
    when:
      any:
        - {item: family_history, contains: other}
        - {item: family_history, contains: cancer}
    activate_modules: [family_detail]
```

- Fills: `9900_TC` › Soygeçmiş ("Babada şeker hastalığı, annede meme kanseri"). ICD suggestions may add a QC6x
  family-history code as a suggestion (section 11), never a diagnosis.
- Eligibility: every patient in an adult pack. Option "early_heart" keeps its signed text.
- en: proxy "Does the patient's mother, father, a brother or a sister have any of these? You can choose more than
  one."; variant "Does your mother or father have any of these? You can choose more than one."; options
  hypertension "High blood pressure", stroke "Stroke", cancer "Cancer"; detail label "Illness in the family
  (details)", text "Which illness? You can also say who in your family has it.", proxy "… who in the patient's
  family has it."
- ar: proxy "هل لدى والدة المريض أو والده أو أحد إخوته أو أخواته أيٌّ من هذه؟ يمكنكم اختيار أكثر من واحد."; variant
  "هل لدى والدتكم أو والدكم أيٌّ من هذه؟ يمكنكم اختيار أكثر من واحد."; options "ارتفاع ضغط الدم"، "سكتة دماغية"، "سرطان";
  detail "ما هو المرض؟ يمكنكم أيضًا ذكر من في عائلتكم مصاب به." / proxy "… من في عائلة المريض مصاب به."
- ru: proxy "Есть ли что-то из этого у матери, отца, брата или сестры пациента? Можно выбрать несколько вариантов.";
  variant "Есть ли что-то из этого у Вашей матери или отца? Можно выбрать несколько вариантов."; options "Высокое
  давление", "Инсульт", "Рак"; detail "Какое это заболевание? Можете также сказать, у кого в семье." / proxy "… у
  кого в семье пациента."
- Spoken (the question, "Şeker hastalığı", "Yüksek tansiyon", "Başka bir hastalık", "Hiçbiri" and "early_heart"
  already have clips): proxy 95 + variant 76 + "İnme (felç)" 11 + "Kanser" 6 = **188**; detail 62 + 71 = **133**.

**Replies must read:**

| Reply | Reading |
|---|---|
| "annemde seker babamda tansiyon var" | diabetes, hypertension |
| "babam kanserden oldu", "annemde meme kanseri vardi" | cancer (+ detail told "meme kanseri, annede") |
| "babam felc gecirdi", "amcam degil babam inme gecirdi" | stroke |
| "abim 45 yasinda bypass oldu" | early_heart (signed reading, r19 M3) |
| "babam 70inde kalp krizi gecirdi" | other (signed: not early), detail asked |
| "yok", "yok galiba", "bilmem yok" | none (existing cases s8-06..08) |
| "bilmiyorum babami tanimadim" | unknown |

**Must not:** "esimde seker var" (spouse), "dedemde felc" / "teyzemde kanser" (not parent or sibling: the
signed question names parents and siblings; existing `narrative_fill` F8/F10 kin rule) give no option, at most
"other" with the words kept, checked; "bende tansiyon var" (the patient) is never family history; "kanser
degil" gives no cancer; "kalp yetmezligi" in a parent is "other" (heart failure is not an option here; r22 SC5 is
the patient's own history).

### H9. Pregnancy possibility to 60 (change of a signed number)

Current bound: `common.t_pregnancy`: sex `kadin`/`belirtmek_istemiyorum` and (age 12 ≤ age ≤ 55, or age
unknown). `common_cocuk.t_pregnancy`: girls from 12 (no upper bound; the pack ends at 17).

```yaml
  - id: t_pregnancy
    when:
      all:
        - {item: sex, in: [kadin, belirtmek_istemiyorum]}
        - any:
            - all:
                - {item: age_years, gte: {value: 12, signoff: {by: "ArioMoniri", role: "clinician", at: "2026-12-10"}}}
                # Pack revision 23 (sign-off item H9, owner decision 84): to 60 (was 55).
                - {item: age_years, lte: {value: 60, signoff: {by: "<owner>", role: "clinician", at: "<date>"}}}
            - {item: age_years, eq: "unknown"}
    activate_modules: [pregnancy]
```

- The question text is unchanged ("Şu anda hamile olma ihtimaliniz var mı?"), no new characters.
- **Lower bound kept at 12, on purpose.** Decision 84 says "for adults (over 18) who are women, … up to age 60".
  Read literally, that would stop asking 12–17-year-olds seen in adult departments, which removes a safety
  question (imaging and drugs). I read it as "widen the top to 60" and keep 12. If the owner wants 18, it is a
  one-number change, but I advise against it.
- Fills: story › Şikâyet ve seyir, obstetric fields for a "yes" (form map `obstetric`), unchanged.
- **Replies a 56–60-year-old gives that must read:** "yok canim bu yasta", "menopozdayim", "adetten kesildim
  coktan", "rahmim alindi" → no (checked; "menopozdayım" also a told `periods_stopped` = yes if code reads it, which
  then saves the periods question); "yok" → no; "bilmem" → unknown (cloud YELLOW, on-prem nothing).
- **Must not:** "kizim hamile" (her daughter) is never a yes (existing kin rule); "hamile degilim" never yes.
- Side effect, see §1.2: the menstrual module opens for 56–60 (+1 question: `periods_stopped`).
- **Gap left open (finding, not drafted as default):** a woman over 60 (and today over 55) never gets
  `periods_stopped`, even in gynaecology, because both menstrual triggers require a pregnancy answer. Fix: change
  `t_ddx_menstrual` and `t_ddx_menstrual_gyn` to `{not: {item: pregnancy, eq: "yes"}}` (the form ddx_obgyn already
  uses). That is a separate clinical decision (more questions for every older woman), so it is listed for the
  owner, not built here.
- Sex missing from the appointment (`sex` null): the pregnancy question is not asked today and stays not asked
  (decision 15 forbids asking sex). If the owner wants it asked, the on-prem flow should record a missing sex as
  `belirtmek_istemiyorum` (code; owner call).

### Precedence and order for the adult block

```yaml
precedence:
  # Pack revision 23 (sign-off items H1-H8): the family block in this order.
  - {before: siblings_sisters, after: siblings_brothers}
  - {before: siblings_brothers, after: children_any}
  - {before: children_any, after: children_daughters}
  - {before: children_daughters, after: children_sons}
  - {before: children_sons, after: children_health}
  - {before: children_health, after: children_health_list}
  - {before: siblings_brothers, after: family_history}
  - {before: children_health, after: family_history}
  - {before: family_history, after: family_history_detail}
order_last:
  # Pack revision 23: the family block after every other question of the department.
  - id: ol_family_block
    items: [siblings_sisters, siblings_brothers, children_any, children_daughters, children_sons, children_health,
            children_health_list, family_history, family_history_detail]
    when: {item: age_years, answered: true}
```

(`when` on an answered age means "always" on-prem, where age comes from the appointment; with no age the block is
still asked, only not forced last.)

---

## 3. Paediatric items (`common_cocuk.yaml` 0.1.5)

The parent answers about the child (all wording "çocuğunuz"). The child's own children are never asked. The
child's siblings are relevant and asked. Same item ids as the adult pack, so the story and form code need one
mapping.

```yaml
items:
  # Pack revision 23 (sign-off item P1, owner decision 84): the child's sisters and brothers.
  - id: siblings_sisters
    kind: number
    tier: T1
    section: history
    label_tr: "Kız kardeş sayısı"
    text_tr: "Çocuğunuzun kaç kız kardeşi var?"
    help_tr: "Ablalarını da sayın. Yoksa sıfır diyebilirsiniz."
    min: 0
    max: 20
  - id: siblings_brothers
    kind: number
    tier: T1
    section: history
    label_tr: "Erkek kardeş sayısı"
    text_tr: "Çocuğunuzun kaç erkek kardeşi var?"
    help_tr: "Ağabeylerini de sayın. Yoksa sıfır diyebilirsiniz."
    min: 0
    max: 20
  # Pack revision 23 (sign-off item P2): past history, which this pack did not have.
  - id: chronic_illness
    kind: yes_no
    tier: T1
    section: history
    label_tr: "Bilinen uzun süreli hastalık"
    text_tr: "Daha önce bir doktorun çocuğunuza söylediği, uzun süredir devam eden bir sağlık sorunu var mı?"
  - id: chronic_illness_list
    kind: free_text
    tier: T1
    module: chronic_detail
    section: history
    label_tr: "Uzun süreli hastalıklar"
    text_tr: "Bu sağlık sorunlarının adını söyleyebilir misiniz? Hatırladığınız kadarı yeterli."
    allow_skip: true
  - id: previous_surgery
    kind: yes_no
    tier: T1
    section: history
    label_tr: "Geçirilmiş ameliyat"
    text_tr: "Çocuğunuz daha önce ameliyat oldu mu?"
  - id: surgery_list
    kind: free_text
    tier: T1
    module: surgery_detail
    section: history
    label_tr: "Geçirilen ameliyatlar"
    text_tr: "Hangi ameliyatları oldu? Hatırladığınız kadarını söylemeniz yeterli."
    allow_skip: true
  # Pack revision 23 (sign-off item P3): family history of the child's parents and siblings.
  - id: family_history
    kind: multi_choice
    tier: T1
    section: history
    label_tr: "Ailede hastalık"
    text_tr: "Çocuğunuzun anne, baba ya da kardeşlerinde bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    why_tr: "Bazı hastalıklar ailede daha sık görülür, bu yüzden soruyoruz."
    options:
      - {code: diabetes, text_tr: "Şeker hastalığı"}
      - {code: hypertension, text_tr: "Yüksek tansiyon", aliases_tr: ["tansiyon", "tansiyonu var", "tansiyon hastası"]}
      # A child's parent is almost always under 55/65, so the age limits of the adult option are left out.
      - {code: early_heart, text_tr: "Annesinde ya da babasında kalp krizi, stent ya da bypass"}
      - {code: stroke, text_tr: "İnme (felç)", aliases_tr: ["felç", "felç geçirdi", "inme geçirdi", "beyin kanaması", "beyin pıhtısı"]}
      - {code: cancer, text_tr: "Kanser", aliases_tr: ["kanserdi", "kanserden", "tümör", "ur"]}
      - {code: other, text_tr: "Başka bir hastalık"}
      - {code: none, text_tr: "Hiçbiri"}
  - id: family_history_detail
    kind: free_text
    tier: T1
    module: family_detail
    section: history
    label_tr: "Ailedeki hastalık (ayrıntı)"
    text_tr: "Hangi hastalık? Kimde olduğunu da söyleyebilirsiniz."
    allow_skip: true
modules:
  - {id: chronic_detail, title_tr: "Uzun süreli hastalıkları"}
  - {id: surgery_detail, title_tr: "Geçirdiği ameliyatlar"}
  - {id: family_detail, title_tr: "Ailede hastalık hakkında"}
triggers:
  - {id: t_chronic_detail, when: {item: chronic_illness, eq: "yes"}, activate_modules: [chronic_detail]}
  - {id: t_surgery_detail, when: {item: previous_surgery, eq: "yes"}, activate_modules: [surgery_detail]}
  - id: t_family_detail
    when: {any: [{item: family_history, contains: other}, {item: family_history, contains: cancer}]}
    activate_modules: [family_detail]
precedence:
  - {before: chronic_illness, after: chronic_illness_list}
  - {before: previous_surgery, after: surgery_list}
  - {before: siblings_sisters, after: siblings_brothers}
  - {before: siblings_brothers, after: family_history}
  - {before: family_history, after: family_history_detail}
order_last:
  - id: ol_child_history_block
    items: [chronic_illness, chronic_illness_list, previous_surgery, surgery_list, siblings_sisters,
            siblings_brothers, family_history, family_history_detail]
    when: {item: age_years, answered: true}
```

- Where: after the child's red flags and complaint questions, last. The red flags of this pack stay first.
- Fills: Özgeçmiş (chronic, surgery), Soygeçmiş (siblings, family).
- **Child as the answerer (decision 75):** the DSL has no child wording field yet. When the child-answerer mode is
  built, I recommend: ask the siblings in the child's words ("Kaç kız kardeşin var?", "Kaç erkek kardeşin var?",
  44 characters, optional set) and **skip** chronic illness, surgery and family history (a child often does not
  know them; the doctor asks the parent). That needs a respondent-aware "doctor completes" in code.
- Translations (drafts):
  - siblings: en "How many sisters does your child have?" / "How many brothers does your child have?"; ar "كم أختًا
    لدى طفلكم؟" / "كم أخًا لدى طفلكم؟"; ru "Сколько сестёр у Вашего ребёнка?" / "Сколько братьев у Вашего ребёнка?"
  - chronic: en "Has a doctor ever told you that your child has a long-term health problem?"; ar "هل أخبركم طبيب من
    قبل أن لدى طفلكم مشكلة صحية طويلة الأمد؟"; ru "Говорил ли Вам когда-нибудь врач, что у Вашего ребёнка есть
    длительная проблема со здоровьем?" (the list reuses the adult translation)
  - surgery: en "Has your child had an operation before?" / "Which operations did your child have? Just tell us the
    ones you remember."; ar "هل خضع طفلكم لعملية جراحية من قبل؟" / "ما العمليات التي خضع لها؟ يكفي أن تذكروا ما
    تتذكرونه."; ru "Делали ли Вашему ребёнку операцию раньше?" / "Какие операции ему делали? Достаточно назвать те,
    что Вы помните."
  - family: en "Does your child's mother, father, a brother or a sister have any of these? You can choose more than
    one."; early heart "A heart attack, a stent or a bypass in the mother or father"; detail "Which illness? You can
    also say who has it."; ar "هل لدى والدة طفلكم أو والده أو إخوته أو أخواته أيٌّ من هذه؟ يمكنكم اختيار أكثر من
    واحد." / "نوبة قلبية أو دعامة أو عملية مجازة لدى الأم أو الأب" / "ما هو المرض؟ يمكنكم أيضًا ذكر من المصاب به.";
    ru "Есть ли что-то из этого у матери, отца, брата или сестры Вашего ребёнка? Можно выбрать несколько вариантов." /
    "Инфаркт, стент или шунтирование у матери или отца" / "Какое это заболевание? Можете также сказать, у кого."
- Spoken: siblings 32 + 34; chronic 94 (list reused, 0); surgery 37 + 68; family 98 + 56 + 52 ("İnme (felç)" and
  "Kanser" counted once, in §2) = **471**.
- **Replies must read:** "bir ablasi var" → sisters 1; "kardesi yok", "tek cocuk" → 0 / brothers 0 told;
  "astimi var", "dogustan kalp delik" → chronic yes + told list; "sunnet oldu" → surgery yes, list "sünnet";
  "babasinda seker var", "annesinde de bende de yok" → diabetes / none. **Must not:** "ben seker hastasiyim"
  said by the mother is the mother's (= family `diabetes`), never the child's chronic illness (code: in a parent's
  session, first person is the parent; existing `proxy` rule reversed for paediatrics needs checking);
  "kardesi hasta" (sibling has a cold now) is no family history.
- **Optional, not default (O-4): parents' consanguinity** ("Çocuğunuzun annesi ile babası arasında akrabalık var
  mı?", 56 characters; ICD-11 QC68). Common and relevant in Turkish paediatrics; one more question; owner's call.

---

## 4. Optional items (not in the default set)

| Id | What | Spoken | Advice |
|---|---|---|---|
| O-1 | Bridge line before the family block (ui phrase): "Son olarak ailenizle ilgili birkaç kısa soru soracağım." | 55 | recommended if the block stays at 4–9 questions; it explains the change of topic |
| O-2 | `ddx_abdominal_pain.t_abd_ddx_gyn` 12–55 → 12–60 (late period and vaginal bleeding with abdominal pain) | 0 | recommended with H9, so `y_abd_possible_pregnancy` can fire at 56–60; +1–2 questions for a woman 56–60 with abdominal pain |
| O-3 | `weights.yaml` `abd_f_age_over_55` → `gt 60` (ectopic exclusion; its source note says "same gate as the signed pregnancy trigger") | 0 | recommended with H9 for consistency; ordering only, no triage |
| O-4 | Paediatric consanguinity item | 56 | owner's call |
| O-5 | A softer pregnancy wording from 50 (`text_variants`): "Bu soruyu belli bir yaşa kadar her kadına soruyoruz. Şu anda hamile olma ihtimaliniz var mı?" | 92 | optional; the signed help text already says why |
| O-6 | Child-answerer sibling wording ("Kaç kız kardeşin var?", "Kaç erkek kardeşin var?") | 44 | only when decision 75's child mode is built |
| O-7 | Form map `muayene-2`: fill `4552_LS` "Yaşayan Sayısı" (obstetric visits) from `children_daughters + children_sons` when `living_children` is empty | 0 | **advise against**: the field means live births of this woman; a declared total can include step or adopted children, and a number field cannot carry "(beyan)". Keep it in the story; the doctor fills `4552_LS` |

Optional spoken total: 55 + 56 + 92 + 44 = **247** (O-2, O-3, O-7: 0).

---

## 5. Interview length

| Patient | Items asked (new) | Count |
|---|---|---|
| Adult pack, under 18 or no age from the appointment | sisters, brothers, family history | 3 (4 with a detail) |
| Adult, no children | + has children | 4 |
| Adult with children, typical | + daughters, sons, children's health | **7** (5 when the split is told in the "has children" answer; 6 when only one sex is told) |
| Adult, worst | + children's list, family detail | **9** |
| Woman 56–60 | + pregnancy, + `periods_stopped` (protected), `periods_regular` (T2, if budget) | **11** (12) |
| Paediatrics, typical | sisters, brothers, chronic, surgery, family | **5** |
| Paediatrics, worst | + chronic list, surgery list, family detail | **8** (9 with O-4) |

At about 10–15 s for a short count or yes/no, the typical adult cost is about 1.5 minutes. All are T1 (never cut by
the question budget), because the owner asked for them explicitly; on-prem every patient gets the full interview
anyway (decision 1).

**Skipping rules (default):**
1. Children only from 18 (appointment age); counts and health only after "yes"; the list only after "yes".
2. Told counts in an earlier answer or the opening story ("iki kızım var", "kardeşim yok") fill the items as told
   facts and are confirmed in the end check, never asked again (code, §6).
3. Family detail only for "Başka bir hastalık" or "Kanser".
4. Never in the cloud RED core (not listed in `RED_CORE_SLOTS`).
5. Previous-visit context (decision 73): if the owner's context already holds siblings, children or family history,
   the colleague's context questions confirm them and the signed items are filled as told facts (code).
6. Not proposed: asking siblings "only where the form has the field" would mean never: the form has no sibling field.
   If the owner wants the shortest form, the alternative is a single total "Kaç kardeşiniz var?" (1 question
   instead of 2), which does not meet "sisters and brothers".

---

## 6. Code it needs (not content; no sign-off of wording, but tests)

- `story.py`: file `siblings_*`, `children_*`, `family_history_detail` under "family" (Soygeçmiş) and the
  paediatric `chronic_illness`/`previous_surgery` under "past"; new template sentences (staff and patient voice,
  en/ar/ru), e.g. staff: "2 kız, 1 erkek kardeşi var.", "1 kız, 2 erkek çocuğu var; çocuklarından birinde:
  {liste}.", "Ailede: {seçenekler}; {ayrıntı}." Template phrases are spoken with on-demand TTS, no clips.
- `narrative_fill.py` / `understand.py`: kin-word counts ("iki ablam", "bir oğlum"), "kardeşim yok" → both 0,
  "3 kardeşiz" → no sister/brother reading, the deceased-child phrasing kept verbatim and never counted; extend the
  family-history codes the story reader can put (today only `diabetes`, `early_heart`, `other`) to the three new
  codes; paediatric first person = the parent.
- Guard: skip `children_health` when both counts are 0.
- `staff_view` / handoff: remove `family_history` from "Doktor tamamlar".
- Grounding lane (`lanes/grounding.py`) already has a `family_history` fact class; add the new ids to it.

---

## 7. Existing tests and evals that change

- `packages/protocols/tests/test_content_packs.py` and compiler checks: new items, modules, triggers, order rows,
  pack versions; `family_history` no longer `doctor_completes`.
- i18n `source_sha256` of `common` and `common_cocuk` (en, ar, ru) and `test_i18n.py`.
- `content/packs/SIGNOFF.md` text table (rows for every new string) and its revision-11 note that lists
  `family_history` under "Doktor tamamlar".
- Engine flow tests that count or list the questions of an adult or paediatric session (e.g. `test_departments.py`,
  `test_implied_facts.py` answers `family_history=["none"]` already, so it should pass; `test_engine.py` summary
  asserts on not-asked items; any "all questions answered" fixture gains the new items).
- `test_red_core.py`: unchanged (age 30; the family block is not in the core). Add: a woman of 58 in dahiliye is
  asked `pregnancy`; a woman of 61 is not; a 17-year-old in an adult pack is not asked `children_any`.
- `evals/decision/cases.yaml` `noroloji` dizziness case (woman, 60): pregnancy now eligible, re-run the expected list.
- `evals/datasets/answers_tr.yaml`: new rows from the reply tables above; `s8-06..08`, `s9-11/12` keep their
  readings ("babamda şeker" diabetes; "annemde migren" other).
- Story tests `test_r8_story.py`, `test_r19_story.py` (family codes ⊆ options: still true), `test_story_sentences.py`
  (heading "Soygeçmiş" now has more sentences), form-map tests (`test_form_map.py`: `9900_TC` content).
- Simulation transcripts (`sim/`) get longer: re-baseline.

---

## 8. Risks

1. **Length:** +7 questions for a typical adult (+11 worst) is the biggest cost; the bridge line (O-1) and told-fact
   skipping (§6) soften it. Dentistry and eye clinics pay it too; an `except_departments`-style T2 there is possible
   if the owner wants.
2. **Sensitivity:** children and pregnancy at 56–60 can touch loss and infertility. Wording is neutral ("var mı"),
   no question asks about deceased children, a decline is recorded without pressure (decision 17), and the why-text
   is plain.
3. **Misreadings of counts** ("3 kardeşiz", "tek çocuğum") — must-not cases above; counts are confirmed in the end
   check.
4. **Pregnancy widening:** opens the menstrual module for 56–60 (+1); cloud RED core may ask pregnancy for 56–60.
   No RED rule changes. Not widening the abdominal gyn gate (O-2) leaves `y_abd_possible_pregnancy` blind at 56–60.
5. **Family history now asked everywhere** feeds the kardiyoloji ACS weight (`early_heart`) from confirmed answers
   instead of only told ones: ordering only, no triage.
6. **Sex missing from the appointment** keeps pregnancy unasked (unchanged; decision 15).

---

## 9. Totals

| Item | File | New Turkish spoken characters |
|---|---|---|
| H1 Sisters | common | 52 |
| H2 Brothers | common | 56 |
| H3 Has children | common | 40 |
| H4 Daughters | common | 50 |
| H5 Sons | common | 54 |
| H6 Children's health (+ one-child variant, proxy) | common | 166 |
| H6 list | common | 153 |
| H7 Family history asked (+3 options, proxy, no-sibling variant) | common | 188 |
| H8 Family detail | common | 133 |
| H9 Pregnancy to 60 | common | 0 |
| P1 Child's sisters / brothers | common_cocuk | 66 |
| P2 Child's chronic illness (+ reused list) / surgery (+ list) | common_cocuk | 199 |
| P3 Child's family history (+ option, detail) | common_cocuk | 206 |
| **Default total** | | **1,363** |
| Optional O-1, O-4, O-5, O-6 | | 247 |

Counted as every new `text_tr` (questions, options, variants) and `text_proxy_tr`, the fields `clipbuild` renders;
strings that already have a clip (same exact text) count 0. `help_tr` and `why_tr` are not rendered as clips.
