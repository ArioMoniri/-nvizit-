# Clinical sign-off proposal after simulation round 3, 2026-12-11 (proposal only)

**Status: signed in part (pack revision 7, 2026-12-11).** On 2026-12-11 the clinical owner (`ArioMoniri`)
instructed that all 82 rows are approved as proposed, signed off by `Vivax Teknoloji` with clinician review
(content/packs/SIGNOFF.md revision 7). Rows that make one proposal were built as written: A1b, A4a, A4b,
A5a, A6e, A6f, A7, A8, C1a-C1f, D1-D14, E1-E7. E8 is held: it conflicts with #58 (illness loss), awaiting the owner; the dahiliye cover stays removed. Rows that ask the owner to choose between options (or to
set a value) and tick none cannot be built "as proposed" and stay open, with the reason in the revision
row: A1a (shape and rule), A2 (a/b/c), A3 (how "not trauma" is read; P6 stays unchanged), A5b and A5c
(tier, rule), A6a-A6c (where aliases live), A6d (one or two foot options), B1a-B7 (tier and rule boxes,
placement, numbers set by the owner), C1g, C2 (where the template lives), C3 (use), C4 (which text), C5
(a or b), F1 (a or b), F2 (a, b or c). The boxes below are left as they were; this paragraph is the record.

The original status line: "Proposal. Nothing in `content/packs/`, `content/decision/`, `content/phrases/`
or the code was changed. Every row below waits for the clinical owner's decision. Each row ends with an
'Approve / Edit / Reject' line; all boxes are empty on purpose."

This document collects every open "needs sign-off" item from the three live-booth simulation reviews
([round 1](sim-review-2026-12-11.md), [round 2](sim-review-r2-2026-12-11.md),
[round 3](sim-review-r3-2026-12-11.md)), the "Needs sign-off" paragraph and the `red_flag_story_conflict`
proposal in [docs/contracts/api.md](../contracts/api.md), the CHANGELOG `[Unreleased]` entries that say
"await clinical review" or "pending clinical review", and the `dedupe` rules of the draft decision tables
(`content/decision/*.yaml`, version 0.1.1). It follows the layout of the wording proposal
[wording-proposal-2026-12.md](wording-proposal-2026-12.md) (#40), which is still open for the owner too.

## Ground rules of this proposal

- **Evidence is synthetic.** Every quote is a reply from a simulated patient in the review docs. No real
  patient data is used. Quotes are copied as the review wrote them (ASCII Turkish and dialect kept).
- **No clinical rationale is invented here.** Where a row gives a reason, it is the simulation finding (what
  the booth did with the quoted reply) or a sentence quoted from a review and marked as such. No guideline
  is cited. Thresholds, ages and rule levels are left for the owner.
- **Translations.** Every pack carries English, Arabic and Russian files (`content/packs/i18n/`), so every
  new or changed patient text has an en/ar/ru draft. They are AI drafts: per
  [content/packs/README.md](../../content/packs/README.md) each file needs a native-speaking clinician's
  review (`draft: true`, `signoff: null` until then). Staff-only text is Turkish only and is never
  translated.
- **Overlap with #40.** Some rows touch a text that #40 also rewrites (`chest_pain_present`, `severity`,
  `child_seizure`, `pain_present`). The row says so; the owner approves one wording per text.
- **Numbers.** A new rule threshold carries the packs README marker `"TODO: requires clinical sign-off"` until
  the owner sets and records it. Input bounds (`min`/`max`) may be plain numbers.

## Counts

| Group | Items | Needs a DSL or engine change |
| --- | --- | --- |
| A. Question changes in packs under sign-off | 17 | A1a (option *derived*), A2, A3, A6 (option *aliases*) |
| B. Department clinical gaps | 30 | B5f (staff note on a YELLOW rule), B6 (option *staff prompt*) |
| C. Templates and copy | 11 | C1 (`why_tr` item field) |
| D. Staff-only labels | 14 | none |
| E. Draft decision-table changes (#55) | 8 | none |
| F. Open protocol questions | 2 | both |
| **Total** | **82** | |

## Contents

- [A. Question changes in packs under sign-off](#a-question-changes-in-packs-under-sign-off)
- [B. Department clinical gaps](#b-department-clinical-gaps)
- [C. Templates and copy](#c-templates-and-copy)
- [D. Staff-only labels](#d-staff-only-labels)
- [E. Draft decision-table changes (#55)](#e-draft-decision-table-changes-55)
- [F. Open protocol questions](#f-open-protocol-questions)
- [How to sign](#how-to-sign)

Finding ids: `r1 C4` is round 1 finding C4, `r2 R2-M3` round 2, `r3 M9` round 3, `r3 verification` the
"Orchestrator verification (live, b6d40c5)" section of round 3.

---

## A. Question changes in packs under sign-off

### A1a. Peak severity: new item `severity_peak`

- **Pack · item:** `content/packs/common.yaml` · `severity_peak` (optionally also `common_cocuk.yaml`)
- **Current text:** new item.
- **Proposed text (tr):** "Şikâyetiniz en kötü olduğunda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz
  demek." Label: "En kötü anındaki şiddet". (The reviews' short form is "En kötü olduğunda ne kadar
  şiddetli?"; the subject is added as in A1b.)
  - en: "When your problem is at its worst, how strong is it? Zero means not at all, ten means unbearable."
    Label: "How strong at its worst".
  - ar: "ما مدى شدة شكواكم عندما تكون في أسوأ حالاتها؟ صفر يعني لا شيء، وعشرة تعني أنها لا تُحتمل."
    Label: "الشدة في أسوأ حالاتها".
  - ru: "Насколько сильно это бывает, когда хуже всего? Ноль значит совсем нет, десять значит невыносимо."
    Label: "Сила в худший момент".
  - common_cocuk variant (tr): "Sizce çocuğunuzun şikâyeti en kötü olduğunda ne kadar şiddetli? 0 hiç yok,
    10 ise dayanılmaz demek." en: "How strong do you think your child's problem is at its worst? Zero means
    not at all, ten means unbearable." ar: "برأيكم، ما مدى شدة شكوى طفلكم في أسوأ حالاتها؟ صفر يعني لا شيء،
    وعشرة تعني أنها لا تُحتمل." ru: "Как Вы считаете, насколько это сильно у ребёнка, когда хуже всего? Ноль
    значит совсем нет, десять значит невыносимо."
- **Shape (owner chooses):** `kind: scale`, 0 to 10, section `complaint`, after `severity` (precedence
  `{before: severity, after: severity_peak}`).
  - [ ] asked, T1, every session
  - [ ] asked, T2 (can be dropped by budget or "Yoruldum, bitir")
  - [ ] `derived_from: severity`: never asked; filled only when the severity reply itself states a peak
    ("şimdi sıfır, merdivende beş altı"). Needs no new question, but needs the reader change below.
  - Rule: [ ] none (record only) [ ] read by `y_high_severity` as well (owner sets the number)
  - [ ] also in `common_cocuk.yaml`
- **Evidence:**
  - r1 M3: "simdi sifir. merdivende olunca bes alti" was recorded 0; "su an 3 falan ama atak olunca 8-9" was
    recorded 3; "ne şiddetli? ağrı yok ki … belki 7" (the scale has no subject).
  - r2 R2-M3: "simdi yok ki. 0. merdivende olunca 5 6 olur" gave 6 for a question about now.
  - r3 R2-M3 row / M4: "su an 6 gibi ama atak olunca 8-9" kept 6 and dropped 8-9.
- **Safety impact:** none on triage unless the owner ticks the `y_high_severity` box. Today the attack
  severity the patient states is lost from the record; with the item it reaches the clinician.
- **Code:** ready: the reader binds each number to "now" or "peak" clauses and offers the now value first
  (`understand.py` `_time_cue`, `_now_first`, CHANGELOG "Severity about now", R2-M3); derived items are recorded with
  the answer (`answer_recorded.related`, `booth_service.derived_values`). Waiting: the peak value is only a
  second candidate today and is dropped; the asked variant needs no code beyond the pack, the derived
  variant needs the reader to return the peak as a related value.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A1b. Subject for the severity scale (`severity`)

- **Pack · item:** `content/packs/common.yaml` · `severity`
- **Current text:** "Şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek."
- **Proposed text (tr):** "Şikâyetiniz şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek."
  - en: "How strong is your problem right now? Zero means not at all, ten means unbearable."
  - ar: "ما مدى شدة شكواكم الآن؟ صفر يعني لا شيء، وعشرة تعني أنها لا تُحتمل."
  - ru: "Насколько сильно Вас беспокоит жалоба сейчас? Ноль значит совсем нет, десять значит невыносимо."
- **Overlap:** #40 row 9 proposes the same subject with the numbers as words ("Şikâyetiniz şu anda ne kadar
  şiddetli? Sıfır ile on arasında bir sayı söyleyin. …"). Approving that row covers this one.
- **Evidence:** r1 M3: "ne şiddetli? ağrı yok ki … belki 7" ("the severity has no subject"); r2 R2-M3:
  "ne şiddetli? ağrı yok ki. yorgunluk belki 6" was recorded as "Şikâyetin şiddeti 6/10".
- **Safety impact:** meaning unchanged (still "now"); `y_high_severity` reads the same item.
- **Code:** nothing needed; the reader already treats any question with "şu an(da)" as about now.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A2. `pain_score` for pain complaints

- **Pack · item:** `content/packs/common.yaml` · `pain_score`
- **Current text:** "Ağrınıza 0 ile 10 arasında kaç puan verirsiniz? 0 hiç ağrı yok, 10 ise dayanılmaz demek."
- **Proposed (structural, no new text). Owner chooses one:**
  - [ ] (a) Remove `pain_score` from `common.yaml` (and its precedence rows); `severity` (plus A1a) is the
    only 0-10 scale.
  - [ ] (b) Keep it and add a pack-level "covered by severity" predicate, e.g. a new optional item field
    `covered_by: {items: [severity], when: <predicate>}` with `when` over confirmed answers only
    (`pain_present`, `chest_pain_present`, `headache_present`, `abdominal_pain` = yes).
  - [ ] (c) Keep the draft decision-table rule from #55 (E3) as the only mechanism.
- **What is already in main (#55, draft):** every decision table except `pediatri` has
  `covers: {item: pain_score, by: [severity], cues: [...]}` (kardiyoloji, noroloji and dahiliye also with
  `when_yes`). It runs in every environment whatever `ONVIZIT_DECISION_MODEL` says, and it can fire on story
  cues ("agri", "sikis", …), which are unconfirmed words.
- **What the pack change would add:** the rule moves into the pack hash under sign-off instead of a draft
  table; it reads only confirmed answers (no story cues); it holds in the static order and in replay without
  any table; option (a) also removes the second number from the record entirely.
- **Evidence:** r3 M4: P1's record had "Şikâyetin şiddeti 0/10" and "Ağrı puanı 6/10" ("simdi sifir,
  merdivende 5 6"); r2 R2-M3: "su an hafif 2 falan ama agri tutunca 8 9 oluyo" gave severity 9, then
  `pain_score` 8; r2: "7 dedim ya demin".
- **Safety impact:** no rule reads `pain_score`. `severity` asks about now, so without A1a the record keeps
  only the current value for an episodic pain. Under P8 a waiver needs the item's content in the covering
  answer; "now" vs. an unqualified score is the owner's call.
- **Code:** ready: `item_covered` event and engine waiver (#55, `tests/test_dedupe.py`). Waiting: option (b)
  needs a DSL field and compiler support; option (a) needs nothing.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A3. `severe_bleeding`: skip after `blood_vomit_stool = no` when the complaint is not trauma

- **Pack · item:** `content/packs/common.yaml` · `severe_bleeding` (red flag), applied in the two packs that
  have `blood_vomit_stool`: `dahiliye.yaml` and `gastroenteroloji.yaml`.
- **Current text:** "Şu anda vücudunuzun herhangi bir yerinde durmayan bir kanama var mı?" (unchanged).
- **Proposed (structural):** a pack condition on the red flag, e.g. a new item field
  `ask_when: {not: {all: [{item: blood_vomit_stool, eq: "no"}, <not trauma>]}}`. Neither pack has an injury
  item, so "not trauma" needs one of:
  - [ ] add `recent_injury` to both packs with the existing ortopedi wording "Bu şikâyet bir düşme, çarpma ya
    da kazadan sonra mı başladı?" (en/ar/ru reuse the ortopedi translations: "Did this start after a fall, a
    knock or an accident?" / "هل بدأت هذه الشكوى بعد سقوط أو ارتطام أو حادث؟" / "Это началось после
    падения, удара или несчастного случая?")
  - [ ] treat every dahiliye and gastroenteroloji complaint as non-trauma (no new item)
  - [ ] do not make the red flag conditional; keep #55's ordering only (E1)
- **P6 amendment needed** in [docs/contracts/safety-properties.md](../contracts/safety-properties.md).
  - Current: "Red-flag coverage is 100 %: every red-flag item for the active department and complaint
    modules is answered (or the session is RED) before the stop rule can fire."
  - Proposed: "Red-flag coverage is 100 %: every red-flag item for the active department and complaint
    modules is answered (or the session is RED) before the stop rule can fire, except a red-flag item whose
    pack `ask_when` condition, read over confirmed answers only, is false. Such an item shows as not asked,
    never as a negative (P9)."
- **Evidence:** r3 m1: "neden kan sormak hep?", "yok ne kanaması, ateş öksürük kulak diyorum"; P7 was asked
  both `blood_vomit_stool` and `severe_bleeding`. r2: "yok. ne alakasi var kanamaynan".
- **Safety impact:** a universal red flag is no longer asked of some dahiliye and gastroenteroloji patients.
  A patient with bleeding elsewhere who answered "no" to blood in vomit or stool would not be screened for
  it. This is the trade-off for the owner; the round 3 challenger note says "a universal bleeding screen is
  clinically defensible".
- **Code:** ready: `order_last: [severe_bleeding]` (#55) already moves it after the department's red flags.
  Waiting: `ask_when` does not exist (`dsl.py` `Item` is strict); the engine and the P6 property test need
  the condition; the dedupe path cannot do this because the engine refuses to waive a red flag.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A4a. Onset precision from the story (`onset_amount` / `onset_unit`)

- **Pack · item:** `content/packs/README.md`, *Authoring rules*, "Derived items"; items
  `common.yaml` · `onset_unit`, `onset_amount` (`derived_from: onset`).
- **Current rule (quoted):** "Narrative and reply facts never fill it; a new answer to the source item
  clears it."
- **Proposed rule:** "Reply facts never fill it. A narrative fact fills it only together with its source
  item: when the pending story fact for the source item states the value in the same clause ("2 aydır"), that
  fact carries it, the end check shows it, and it is recorded with the source item's evidence only when the
  patient confirms that fact (never on reject, on edit, or when another story turn gives a different start).
  A new answer to the source item clears it."
- **Translations:** not applicable (the README is English).
- **Evidence:** r1 m5: "2 senedir" and "2 aydır" become the bucket "Birkaç ay önce…"; r2 m5: "2 senedir",
  "2 aydir", "3 gündür" show as buckets; `_onset_fill` "explicitly never fills derived items from the story".
- **Safety impact:** no rule reads `onset_unit` or `onset_amount`. The record shows the stated duration
  instead of a bucket; a wrong story duration is caught at the end check like any pending fact (P2).
- **Code:** ready: `narrative_fill.onset_facts_from_narrative` already returns unit and amount;
  `booth_service._onset_fill` drops them (`pack_items(..., derived=False)`); the edit path already records
  derived values (`fact_decided.related`); #56 (open, not merged) shows "2 ay önce" over the bucket.
  Waiting: lift the filter and carry the values as `facts[].related` (api.md "Needs sign-off" paragraph).
- **Note (doc inconsistency found while checking):** the api.md paragraph just above "Needs sign-off" says
  the story fill gives "`onset_unit` and `onset_amount` too (only items the department's pack has …)". In
  the code they are filtered out because they are derived, so today they are never filled from the story.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A4b. Pediatri onset: the single onset question and its derived items

- **Pack · item:** `content/packs/common_cocuk.yaml` · `onset`, new `onset_unit`, `onset_amount`
- **Current text:** "Peki, çocuğunuzun bu şikâyeti ne zaman başladı?" (no help text, no derived items;
  pack revision 6 left `pediatri` unchanged).
- **Proposed text (tr):** "Çocuğunuzun bu şikâyeti ne zamandır var?" Help: "Örneğin: dünden beri, 3 gündür,
  2 haftadır." Options unchanged. Add `onset_unit` and `onset_amount` with `derived_from: onset`, copied from
  `common.yaml` (never asked).
  - en: "How long has your child had this problem?" Help: "For example, since yesterday, three days or two
    weeks."
  - ar: "منذ متى يعاني طفلكم من هذه الشكوى؟" Help: "مثلًا منذ الأمس، أو منذ ثلاثة أيام، أو منذ أسبوعين."
  - ru: "Как давно ребёнка беспокоит эта жалоба?" Help: "Например, со вчерашнего дня, три дня или две недели."
- **Evidence:** r2 C2 row: "Paediatric '3 gün önce' maps to the same `few_days` bucket, and
  `common_cocuk.yaml` has no `onset_amount`/`onset_unit`"; r3 M3: P5 onset edit; "[needs sign-off] Add an
  `onset_detail` module to `common_cocuk.yaml`".
- **Safety impact:** no rule reads onset in `common_cocuk`. The child's stated duration reaches the record.
- **Code:** ready: the revision 6 mechanism (`derived_values`) is pack-driven; nothing pediatri-specific.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A5a. Episodic chest pain: `chest_pain_present` wording

- **Pack · item:** `content/packs/kardiyoloji.yaml` · `chest_pain_present`
- **Current text:** "Göğsünüzde ağrı, baskı ya da sıkışma gibi bir his var mı?"
- **Proposed text (tr):** "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile."
  - en: "Do you get pain, pressure or tightness in your chest? Even if you do not have it right now."
  - ar: "هل يحدث لكم ألم أو ضغط أو انقباض في الصدر؟ حتى لو لم يكن موجودًا الآن."
  - ru: "Бывает ли у Вас боль, давление или сжатие в груди? Даже если сейчас этого нет."
- **Overlap:** #40 row 1 proposes "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu?" (no second sentence).
  r2 R2-C1 proposed "Son zamanlarda … oluyor mu (şu an olmasa bile)?"; the parentheses are moved into a
  second sentence because the booth reads parentheses aloud.
- **Evidence:** r1 C4: "dedim ya merdivende sikisiyi. simdi yok" was recorded `chest_pain_present = no`,
  which closed the chest-pain module; r2 R2-C1: "dedim ya merdiven cikinca sikisiyi. su an yok" again gave
  "Göğüs ağrısı: Hayır" and GREEN; r3 R2-C1 row: "dedim ya, var. merdivende sikisiyi. simdi yok"; r3 C4
  (probe): "yok, sadece merdivende sıkışıyor" gave a confident no.
- **Safety impact:** scope widens. Patients whose pain comes and goes answer "yes", enter the `chest_pain`
  module and are asked the red flags `cp_rest_20min` and `cp_sweat_breath`; `y_chest_pain_exertion` can fire.
  More RED and YELLOW sessions are expected; no rule changes.
- **Code:** ready: reader fixes for the quoted replies (#50, #54: abstention, "yok, sadece …" as a checked
  yes); story cue fill of `chest_pain_present` (#52). The wording is the remaining layer.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A5b. Episodic chest pain: new item `cp_crescendo`

- **Pack · item:** `content/packs/kardiyoloji.yaml` · `cp_crescendo` (new), module `chest_pain`
- **Current text:** new item.
- **Proposed text (tr):** "Son haftalarda göğüs ağrınız eskisinden daha sık ya da daha az zorlanınca gelmeye
  başladı mı?" Label: "Son haftalarda artan göğüs ağrısı".
  - en: "In recent weeks, has your chest pain started coming more often, or with less effort than before?"
    Label: "Chest pain getting worse in recent weeks".
  - ar: "في الأسابيع الأخيرة، هل صار ألم صدركم يأتي أكثر من قبل، أو مع جهد أقل من قبل؟" Label: "ألم صدر
    يزداد في الأسابيع الأخيرة".
  - ru: "За последние недели боль в груди стала возникать чаще или при меньшей нагрузке, чем раньше?"
    Label: "Боль в груди усиливается в последние недели".
- **Shape (owner chooses):** `yes_no`. Tier: [ ] T0 [ ] T1. Rule: [ ] none [ ] YELLOW [ ] RED (then
  `red_flag: true`, a `red_rules` entry to `s_red_cardiac`, never skippable).
- **Evidence:** finding only, no patient reply asks for it. r2 R2-M5 (quoted from the review): "no question
  about new or worsening pattern (more frequent, less effort, rest pain in recent weeks), which separates
  stable from unstable angina and changes YELLOW to urgent." r1 M4: "no relief with rest, no episode
  duration, no rest pain". The persona's story: "merdivende sikisiyi".
- **Safety impact:** depends on the rule box. With a RED or YELLOW rule, more sessions escalate; with none,
  the answer only reaches the record.
- **Code:** nothing beyond the pack. The rest-pain part is already covered by `cp_rest_20min` and
  `cp_trigger = rest`.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A5c. Episodic chest pain: new item `cp_duration`

- **Pack · item:** `content/packs/kardiyoloji.yaml` · `cp_duration` (new), module `chest_pain`
- **Current text:** new item.
- **Proposed text (tr):** "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?" `kind: number`, unit
  `dakika`, `min: 0`, `max: 1440`. Label: "Göğüs ağrısının süresi".
  - en: "When your chest pain comes, how many minutes does it usually last?" Label: "How long the chest pain
    lasts".
  - ar: "عندما يأتي ألم الصدر، كم دقيقة يستمر عادةً؟" Label: "مدة ألم الصدر".
  - ru: "Когда начинается боль в груди, сколько минут она обычно длится?" Label: "Сколько длится боль в
    груди".
- **Shape:** tier [ ] T1 [ ] T2. Rule: [ ] none (owner sets any threshold; `cp_rest_20min` already holds
  the rest-pain duration red flag).
- **Evidence:** finding only. r1 M4: "no episode duration"; r2 R2-M5: "No effort threshold, episode duration,
  sweating/nausea or weight."
- **Safety impact:** none without a rule; the duration reaches the record.
- **Code:** nothing beyond the pack. Not verified: whether the number reader reads "yarım saat" as thirty
  minutes.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A6. Option synonyms and new options

**Shared question for A6a-A6c.** An `Option` in the pack DSL has only `code` and `text_tr`
(`dsl.py`). A synonym the reader accepts can live either:
- [ ] in the pack, as a new optional `aliases_tr: [...]` list per option (never shown or spoken, part of the
  pack hash, under sign-off), or
- [ ] in code vocabulary (`item_vocab.py`, `normalise_tr.py`), outside sign-off, as today.

#### A6a. "bağrım", "boğrum" for `pain_sites` "Göğüs"

- **Pack · item:** `content/packs/common.yaml` · `pain_sites`, option `gogus` "Göğüs"
- **Current text:** option "Göğüs"; no synonyms.
- **Proposed:** aliases "bağrım", "boğrum", "göğsüm" (not shown or spoken; no translation needed).
- **Evidence:** r2 R2-M1: edit "bogrum, bazen sol kol da" gave `Sol kol`; r3 M5: "bogrum ile sol kol" stored
  only `['sol_kol']`, confident.
- **Safety impact:** none on triage; the chest site is no longer dropped from the record.
- **Code:** ready: story cue fill maps "bagrim"/"bogrum" to `gogus` (`narrative_fill.py` `_SITES`);
  `item_vocab` has "bagr"/"bogr" for `chest_pain_present`. Waiting: #56 (open, not merged) maps "bogrum" to
  "göğsüm" before option reading, so replies and edits find "Göğüs".
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### A6b. "zonkl…" for throbbing options

- **Pack · item:** `common.yaml` · `pain_qualities` option `zonklayici` "Zonklayıcı"; `noroloji.yaml` ·
  `headache_features` option `throbbing` "Zonklayarak ağrıyor"
- **Current text:** as quoted; no synonyms.
- **Proposed:** alias stem "zonkl" ("zonkluyor", "zonkluyo") for both options.
- **Evidence:** r2 R2-M1: migraine edit "zonkluyo, midem bulaniyo, isiga bakamiyorum" turned
  `[throbbing, nausea]` into `[nausea]`.
- **Safety impact:** none on triage; detail kept.
- **Code:** waiting: #56 (open) adds verb-stem matching for derived options (its comment: "zonkluyor" →
  "Zonklayıcı"). Not verified: whether that also matches `headache_features` "Zonklayarak ağrıyor". The
  end-check union (#51) no longer drops the earlier `throbbing`.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### A6c. "ışığa bakamıyorum" for `headache_features` "Işık beni rahatsız ediyor"

- **Pack · item:** `content/packs/noroloji.yaml` · `headache_features`, option `light`
- **Current text:** "Işık beni rahatsız ediyor"; no synonyms.
- **Proposed:** aliases "ışığa bakamıyorum", "ışık rahatsız", "ışıktan rahatsız".
- **Evidence:** r2 R2-M1: "zonkluyo, midem bulaniyo, isiga bakamiyorum": "photophobia was never mapped even
  though the `light` option exists"; r3 P2 row: photophobia not captured.
- **Safety impact:** none on triage.
- **Code:** not found in main or in #56. Unverified whether any reader maps it today.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### A6d. Foot option for `pain_sites`

- **Pack · item:** `content/packs/common.yaml` · `pain_sites`, new option
- **Current text:** options Baş … Sol bacak, Tüm vücut, Ameliyat yeri, Diğer; no foot.
- **Proposed text (tr), owner chooses:**
  - [ ] one option `ayak` "Ayak" (round 3 M3). en "Foot", ar "القدم", ru "Стопа".
  - [ ] two options `sag_ayak` "Sağ ayak", `sol_ayak` "Sol ayak" (round 2 R2-M1), like the arm and leg
    options. en "Right foot" / "Left foot", ar "القدم اليمنى" / "القدم اليسرى", ru "Правая стопа" /
    "Левая стопа".
- **Evidence:** r2 R2-M1: edit "bel, sag bacak, sag ayak" gave `Bel, Sağ bacak`; r2 m2: "sag ayak uyusuyo
  dedim ya"; r3 M3: P3 pain sites, "foot dropped".
- **Safety impact:** none on triage. Note: today the story cue fill maps "sağ ayak" to `sag_bacak`
  (`narrative_fill.py` `_LIMBS`), a code-side mapping nobody reviewed; with a foot option that mapping should
  change.
- **Code:** waiting: `_LIMBS` and `item_vocab` would map "ayak" to the new code.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### A6e. "Oturmak ya da araç kullanmak" in `daily_limits`

- **Pack · item:** `content/packs/ortopedi.yaml` · `daily_limits`, new option `sitting_driving`
- **Current text:** options "Yürümek", "Merdiven çıkmak", "Giyinmek", "Bir şey kaldırmak", "Hiçbiri".
- **Proposed text (tr):** "Oturmak ya da araç kullanmak" (the reviews wrote "Oturmak / araç kullanmak"; the
  slash is read aloud, so "ya da").
  - en: "Sitting or driving"; ar: "الجلوس أو قيادة السيارة"; ru: "Сидеть или водить машину".
- **Evidence:** r1 M5 and r2 m9: "oturmak. direksiyon basinda" was rejected; r3 M9: "oturmak. tır sürüyom
  ben" was rejected.
- **Safety impact:** none on triage (no rule reads `daily_limits`).
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### A6f. "Diğer" in `daily_limits`

- **Pack · item:** `content/packs/ortopedi.yaml` · `daily_limits`, new option `other`
- **Current text:** no "other" option.
- **Proposed text (tr):** "Diğer". #40 calls "Diğer" form language; alternative "Başka bir iş".
  - en: "Other" / "Something else"; ar: "غير ذلك" / "عمل آخر"; ru: "Другое" / "Другое дело".
- **Evidence:** r3 M9: "Also add 'Oturmak/araç kullanmak' and 'Diğer' to `daily_limits` ('oturmak. tır
  sürüyom ben' was rejected)."
- **Safety impact:** none on triage. Words no option explains are already kept as a note (#51).
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A7. `pain_present` label "Şu anda ağrı"

- **Pack · item:** `content/packs/common.yaml` · `pain_present` (label only)
- **Current label:** "Ağrı" (question: "Şu anda vücudunuzun herhangi bir yerinde ağrı var mı?")
- **Proposed label (tr):** "Şu anda ağrı"
  - en: "Pain right now"; ar: "ألم الآن"; ru: "Боль сейчас".
- **Overlap:** #40 rewrites the question text of the same item; the label change is independent.
- **Evidence:** r2 M1 row: "the only `pain_present` fact was 'simdi agrim yok', giving 'Ağrı: Hayır' (the item
  asks 'Şu anda…', so the label misleads)"; r1 M1: "simdi agri yok"; r2 R2-C1 fix list.
- **Safety impact:** none on triage. The clinician reads "Şu anda ağrı: Hayır" instead of "Ağrı: Hayır" for a
  patient whose pain comes and goes. The label is also read back to the patient.
- **Code:** nothing.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### A8. `child_seizure`: "Bugün" becomes "Bu hastalık sırasında"

- **Pack · item:** `content/packs/common_cocuk.yaml` · `child_seizure` (red flag)
- **Current text:** "Bugün çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme nöbeti oldu mu?"
- **Proposed text (tr):** "Bu hastalık sırasında çocuğunuzda bilinç kaybıyla birlikte kasılma ya da titreme
  nöbeti oldu mu?"
  - en: "During this illness, has your child had a fit, with stiffening or shaking and not responding?"
  - ar: "هل أُصيب طفلكم خلال هذا المرض بنوبة تشنج أو ارتعاش مع فقدان الوعي؟"
  - ru: "Были ли у ребёнка во время этой болезни судороги с потерей сознания?"
- **Overlap:** #40 rewrites the same question ("Bugün çocuğunuz kendinden geçip kasılma ya da titreme nöbeti
  geçirdi mi?"). If both are approved, the combined text would be "Bu hastalık sırasında çocuğunuz kendinden
  geçip kasılma ya da titreme nöbeti geçirdi mi?"
- **Evidence:** r3 P5 row: "The seizure question only covers 'Bugün'"; r3 M9: "Change the `child_seizure`
  wording from 'Bugün' to 'Bu hastalık sırasında' (`common_cocuk.yaml:152`)." No patient reply is quoted.
- **Safety impact:** scope widens: a seizure on an earlier day of the same illness now answers "yes" and
  fires `r_child_seizure` (RED). Stays an explicit yes/no red flag.
- **Code:** nothing.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

---

## B. Department clinical gaps

Each new item below gives a rule box: the reviews name these as gaps, not as rules. Any RED choice means
`red_flag: true`, T0 or T1, never `multi_choice`, a `red_rules` entry and the department's existing RED
script.

### B1. Ortopedi (back pain module)

Shared evidence for B1a-B1e (finding only, no patient reply asks for them): r1 per-persona table (52M): "Red-flag
screen incomplete (fever, weight loss, saddle anaesthesia, progressive weakness)"; r2 R2-M5: "no fever,
unexplained weight loss, cancer history, saddle anaesthesia, progressive weakness or foot drop"; r3 M9:
"The pack has only `bladder_bowel_change`, `leg_weakness` and `night_pain`". All go in
`content/packs/ortopedi.yaml`, module `back_pain` (opened by `pain_location = back`).

#### B1a. `fever` (new)

- **Proposed text (tr):** "Bel ağrınızla birlikte ateşiniz var mı, ya da son günlerde ateşlendiniz mi?"
  Label: "Bel ağrısıyla ateş". `yes_no`.
  - en: "Along with your back pain, do you have a fever, or have you had a fever in the last few days?"
    Label: "Fever with back pain".
  - ar: "هل لديكم حرارة مع ألم أسفل الظهر، أو أُصبتم بالحمى في الأيام الأخيرة؟" Label: "حمى مع ألم أسفل
    الظهر".
  - ru: "Есть ли у Вас температура вместе с болью в пояснице, или поднималась ли она в последние дни?"
    Label: "Температура при боли в пояснице".
- **Tier / rule:** [ ] T0 [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED
- **Safety impact:** new screen; escalation only through the rule box.
- **Code:** nothing beyond the pack; "ateş mafi" is now a no (#54).
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B1b. `weight_loss` (new)

- **Proposed text (tr):** "Son birkaç ayda, uğraşmadığınız halde kilo verdiniz mi?" (the dahiliye text,
  already under sign-off there). Label: "İstemeden kilo kaybı".
  - en/ar/ru: the dahiliye translations: "In the last few months, have you lost weight without trying?" /
    "هل فقدتم وزنًا في الأشهر القليلة الماضية دون أن تحاولوا ذلك؟" / "За последние несколько месяцев Вы
    похудели, не стараясь этого?"
- **Tier / rule:** [ ] T0 [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED
- **Safety impact:** new screen; escalation only through the rule box.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B1c. `cancer_history` (new)

- **Proposed text (tr):** "Daha önce size kanser olduğu söylendi mi?" Label: "Daha önce kanser".
  - en: "Have you ever been told that you have or had cancer?" Label: "Cancer in the past".
  - ar: "هل قيل لكم من قبل إنكم مصابون بالسرطان أو أُصبتم به؟" Label: "سرطان سابق".
  - ru: "Говорили ли Вам когда-нибудь, что у Вас есть или был рак?" Label: "Рак в прошлом".
- **Tier / rule:** [ ] T0 [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED
- **Safety impact:** new screen; a sensitive question asked aloud in a booth (the owner may want a help text
  like `self_harm_thoughts` has).
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B1d. `saddle_anaesthesia` (new)

- **Proposed text (tr):** "Apış aranızda ya da oturduğunuz bölgede yeni başlayan bir uyuşma var mı?" Label:
  "Apış arasında uyuşma".
  - en: "Is there new numbness between your legs or in the area you sit on?" Label: "Numbness in the saddle
    area".
  - ar: "هل يوجد خدر جديد بين الفخذين أو في المنطقة التي تجلسون عليها؟" Label: "خدر في منطقة العجان".
  - ru: "Есть ли новое онемение между ног или в области, на которой Вы сидите?" Label: "Онемение в области
    промежности".
- **Tier / rule:** [ ] T0 [ ] T1 · [ ] none [ ] YELLOW [ ] RED
- **Safety impact:** new screen next to the existing RED `bladder_bowel_change`; with a RED rule, more
  sessions escalate.
- **Code:** nothing beyond the pack. The cue fill maps "uyuş" to `leg_weakness` today; it must not fill this
  item (red flags are never filled from text, if RED is chosen).
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B1e. `weakness_progressive` (new)

- **Proposed text (tr):** "Bacağınızdaki güçsüzlük gittikçe artıyor mu?" Asked when `leg_weakness = yes`
  (trigger). Label: "Artan bacak güçsüzlüğü".
  - en: "Is the weakness in your leg getting worse?" Label: "Leg weakness getting worse".
  - ar: "هل يزداد الضعف في ساقكم سوءًا؟" Label: "ضعف متزايد في الساق".
  - ru: "Слабость в ноге постепенно усиливается?" Label: "Нарастающая слабость в ноге".
- **Tier / rule:** [ ] T0 [ ] T1 · [ ] none [ ] YELLOW [ ] RED
- **Safety impact:** depends on the rule box and on B1f (it should follow the weakness item, not numbness).
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B1f. Split `leg_weakness` ("güçsüzlük veya uyuşma")

- **Pack · item:** `ortopedi.yaml` · `leg_weakness`, new `leg_numbness`; rule `y_leg_weakness`
- **Current text:** "Bacaklarınızda güçsüzlük ya da uyuşma var mı?" Label: "Bacakta güçsüzlük veya uyuşma".
- **Proposed text (tr):**
  - `leg_weakness`: "Bacaklarınızda güçsüzlük var mı?" Label: "Bacakta güçsüzlük".
    en "Do you have weakness in your legs?" / ar "هل تشعرون بضعف في ساقيكم؟" / ru "Есть ли у Вас
    слабость в ногах?"; labels "Leg weakness" / "ضعف في الساق" / "Слабость в ногах".
  - `leg_numbness` (new): "Bacaklarınızda ya da ayaklarınızda uyuşma var mı?" Label: "Bacakta ya da ayakta
    uyuşma". en "Do you have numbness in your legs or feet?" / ar "هل تشعرون بخدر في ساقيكم أو قدميكم؟" /
    ru "Есть ли у Вас онемение в ногах или стопах?"; labels "Numbness in the legs or feet" / "خدر في الساق
    أو القدم" / "Онемение в ногах или стопах".
- **Rule (owner chooses):** [ ] `y_leg_weakness` fires on either item (today's behaviour) [ ] on weakness
  only [ ] separate rules
- **Evidence:** r2 R2-M5: "`leg_weakness=yes` lumps motor and sensory together with no side or progression
  follow-up"; r2 m2: "sag ayak uyusuyo dedim ya" (numbness, read for the weakness item); r2 per-persona: P3
  YELLOW from `leg_weakness=yes`.
- **Safety impact:** with "either item", triage is unchanged; with "weakness only", numbness alone no longer
  gives YELLOW.
- **Code:** waiting: `item_vocab.py` puts "uyus" under `leg_weakness` (and its cue stems); it would move to
  `leg_numbness`.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### B2. Pediatri

`content/packs/pediatri.yaml` has no items today (19 lines: department, budget, triage texts); every child
question comes from `common_cocuk.yaml`. r3 M9: "P5 pediatri: the pack is empty."

Shared evidence (P5, 4-year-old with fever, cough and ear pulling): r3 m1: "yok ne kanaması, ateş öksürük
kulak diyorum"; r1 C9: "burnu akiyo" and "kulagini"; r2 per-persona: "Ear, rash and vaccines not asked. Cough
and ear only in raw complaint text."

#### B2a. `ear_pain` (new, opens module `ear`)

- **Proposed text (tr):** "Çocuğunuzun kulağı ağrıyor mu, ya da kulağını sık sık çekiyor mu?" Label: "Kulak
  ağrısı". `yes_no`, trigger `t_ear` → module `ear`.
  - en: "Does your child have ear pain, or keep pulling at an ear?" Label: "Ear pain".
  - ar: "هل يشكو طفلكم من ألم في الأذن، أو يشدّ أذنه كثيرًا؟" Label: "ألم الأذن".
  - ru: "Болит ли у ребёнка ухо, или он часто тянет себя за ухо?" Label: "Боль в ухе".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Safety impact:** new screen; no escalation without a rule.
- **Code:** nothing beyond the pack. r2 proposed a decision-table cue "kulağını çekiyor" for ordering (not
  in the tables yet).
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2b. `ear_discharge` (new, module `ear`)

- **Proposed text (tr):** "Kulağından akıntı geliyor mu?" Label: "Kulak akıntısı".
  - en: "Is there any discharge coming from the ear?" Label: "Ear discharge".
  - ar: "هل يخرج سائل من الأذن؟" Label: "إفرازات من الأذن".
  - ru: "Есть ли выделения из уха?" Label: "Выделения из уха".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Safety impact:** new screen.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2c. `ear_side` (new, module `ear`)

- **Proposed text (tr):** "Hangi kulağı?" `single_choice`: `sag` "Sağ kulağı", `sol` "Sol kulağı", `iki`
  "İki kulağı da". Label: "Hangi kulak".
  - en: "Which ear?" Right ear / Left ear / Both ears. Label: "Which ear".
  - ar: "أي أذن؟" الأذن اليمنى / الأذن اليسرى / الأذنان كلتاهما. Label: "الأذن المصابة".
  - ru: "Какое ухо?" Правое / Левое / Оба. Label: "Какое ухо".
- **Tier / rule:** [ ] T1 [ ] T2 · none
- **Safety impact:** none on triage.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2d. `cough` (new)

- **Proposed text (tr):** "Çocuğunuz öksürüyor mu?" Label: "Öksürük".
  - en: "Is your child coughing?" / ar: "هل يسعل طفلكم؟" / ru: "Кашляет ли ребёнок?"; labels "Cough" /
    "السعال" / "Кашель".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW
- **Safety impact:** new screen. Breathing difficulty stays the red flag `child_breathing_difficulty`.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2e. `rash` (new)

- **Proposed text (tr):** "Çocuğunuzun vücudunda yeni çıkan bir döküntü var mı?" Label: "Döküntü".
  - en: "Does your child have a new rash anywhere on the body?" / ar: "هل ظهر طفح جلدي جديد على جسم طفلكم؟"
    / ru: "Появилась ли у ребёнка новая сыпь на теле?"; labels "Rash" / "طفح جلدي" / "Сыпь".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW [ ] RED. For reference only: the adult
  `enfeksiyon_hastaliklari` pack has a red flag `fever_non_fading_rash`; whether a child equivalent is wanted
  is the owner's call.
- **Safety impact:** new screen; escalation only through the rule box.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2f. `vomiting_diarrhoea` (new)

- **Proposed text (tr):** "Çocuğunuzda bunlardan hangileri var? Birden fazlasını seçebilirsiniz."
  `multi_choice`: `kusma` "Kusma", `ishal` "İshal", `hicbiri` "Hiçbiri". Label: "Kusma ve ishal".
  - en: "Which of these does your child have? You can choose more than one." Vomiting / Diarrhoea / None.
  - ar: "أيٌّ من هذه لدى طفلكم؟ يمكنكم اختيار أكثر من واحد." القيء / الإسهال / لا شيء منها.
  - ru: "Что из этого есть у ребёнка? Можно выбрать несколько вариантов." Рвота / Жидкий стул / Ничего из
    этого.
- **Tier / rule:** [ ] T1 [ ] T2 · none (the dehydration red flag `child_dehydration` stays separate)
- **Safety impact:** none on triage.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2g. `child_fever_max` (new, after `child_fever = yes`)

- **Proposed text (tr):** "Ölçtüyseniz, çocuğunuzun ateşi en yüksek kaç dereceydi?" `number`, unit
  `celsius` "derece", `min: 34`, `max: 43` (the dahiliye `fever_max` bounds). Trigger on
  `child_fever = yes`. Label: "En yüksek ateş".
  - en: "If you measured it, what was your child's highest temperature?" / ar: "إذا قستم الحرارة، فكم كانت
    أعلى درجة حرارة لطفلكم؟" / ru: "Если Вы измеряли, какой была самая высокая температура у ребёнка?";
    labels "Highest temperature" / "أعلى درجة حرارة" / "Самая высокая температура".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW at a number the owner sets (the dahiliye number belongs
  to adults)
- **Safety impact:** none without a rule.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B2h. As-needed antipyretics: `antipyretic_given` (new)

- **Proposed text (tr):** "Bu hastalık sırasında çocuğunuza ateş düşürücü verdiniz mi?" Label: "Ateş
  düşürücü verildi".
  - en: "During this illness, have you given your child medicine to bring down a fever?" / ar: "هل أعطيتم
    طفلكم دواءً خافضًا للحرارة خلال هذا المرض؟" / ru: "Давали ли Вы ребёнку жаропонижающее во время этой
    болезни?"; labels "Fever medicine given" / "أُعطي خافض حرارة" / "Давали жаропонижающее".
  - [ ] also `antipyretic_hours_ago` after "yes": "En son kaç saat önce verdiniz?" `number`, unit `saat`,
    `min: 0`, `max: 72`. en "About how many hours ago was the last dose?" / ar "قبل كم ساعة تقريبًا أعطيتموه
    آخر مرة؟" / ru "Примерно сколько часов назад Вы дали его в последний раз?"
- **Evidence:** r1 C2: "Hayır, düzenli ilaç yok; sadece ateşlenince şurup"; r2 m9: "düzenli yok, sadece ateş
  düşürücü şurup" gave a confident `no` for `current_medicines` and the syrup was lost; r3 M9: "Record
  as-needed antipyretic use."
- **Tier / rule:** [ ] T1 [ ] T2 · none
- **Safety impact:** none on triage; the record no longer says "no medicines" for a child given syrup.
- **Code:** nothing beyond the pack. "no + sadece …" replies are now checked, not confident (#54).
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### B3. Nöroloji (headache module)

Shared evidence (P2, migraine with aura, near-daily painkillers): r1 M5: "agri kesici iciyom arada"; r2
R2-M1: "zonkluyo, midem bulaniyo, isiga bakamiyorum" and "agridan 20 dk once zigzag simsekler"; r3 P2 row:
"Medication overuse, contraceptive use (with aura) and photophobia were not captured." All go in
`content/packs/noroloji.yaml`, module `headache`.

#### B3a. `analgesic_days_month` (new)

- **Proposed text (tr):** "Bir ayda kaç gün ağrı kesici alıyorsunuz?" `number`, unit `gun` "gün", `min: 0`,
  `max: 31`. Label: "Ayda ağrı kesici alınan gün".
  - en: "On how many days a month do you take a painkiller?" / ar: "في كم يومًا من الشهر تتناولون مسكّنًا
    للألم؟" / ru: "Сколько дней в месяц Вы принимаете обезболивающее?"; labels "Painkiller days a month" /
    "أيام تناول المسكّن في الشهر" / "Дней с обезболивающим в месяц".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW at a number the owner sets. The round 2 review states
  "medication overuse at ≥15 days for simple analgesics"; not verified here.
- **Safety impact:** none without a rule.
- **Code:** nothing beyond the pack; "her gün" as a number is not verified in the reader.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B3b. `hormonal_contraception` (new, women with aura)

- **Proposed text (tr):** "Doğum kontrol hapı, bandı ya da halkası gibi hormon içeren bir ilaç kullanıyor
  musunuz?" Label: "Hormonlu doğum kontrolü". Asked when `sex = kadin` and `aura_present = yes` (B3e) and an
  age range the owner sets (the pregnancy trigger's age numbers are one option).
  - en: "Do you use a hormonal contraceptive, such as the pill, a patch or a ring?" / ar: "هل تستخدمون وسيلة
    منع حمل هرمونية، مثل الحبوب أو اللصقة أو الحلقة؟" / ru: "Пользуетесь ли Вы гормональными
    контрацептивами, например таблетками, пластырем или кольцом?"; labels "Hormonal contraception" / "منع
    الحمل الهرموني" / "Гормональная контрацепция".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW. The round 2 review states "stroke-risk
  contraindication with aura"; not verified here.
- **Safety impact:** none without a rule.
- **Code:** nothing beyond the pack; depends on B3e.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B3c. One-sided pain

- **Proposed text (tr), owner chooses:**
  - [ ] a new `headache_features` option `one_side` "Başımın tek tarafında oluyor" (en "It is on one side of
    my head", ar "يكون في جانب واحد من رأسي", ru "Болит одна сторона головы")
  - [ ] a T1 item `headache_side`: "Baş ağrınız başınızın tek tarafında mı oluyor?" (en "Is your headache on
    one side of your head?", ar "هل يكون الصداع في جانب واحد من رأسكم؟", ru "Голова болит с одной
    стороны?")
- **Evidence:** r1 m6: "one-sided headache became 'Baş'"; r2 R2-C2 row: edit "bas, sol taraf" became `[bas]`.
- **Safety impact:** none on triage. `headache_features` is T2 and can be dropped by budget; the item
  variant cannot (T1).
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B3d. Photophobia

- **Current:** an option exists: `headache_features` `light` "Işık beni rahatsız ediyor" (T2 group).
- **Proposed (owner chooses):**
  - [ ] keep the option and add the A6c aliases only
  - [ ] a T1 item `photophobia`: "Baş ağrınız olduğunda ışık gözünüzü rahatsız ediyor mu?" Label: "Işıktan
    rahatsızlık". en "When you have the headache, does light bother your eyes?" / ar "عندما يصيبكم الصداع،
    هل يزعج الضوء أعينكم؟" / ru "Когда болит голова, мешает ли Вам свет?"; labels "Bothered by light" /
    "الانزعاج من الضوء" / "Свет мешает".
- **Evidence:** r2 R2-M5: "photophobia was told but not captured"; "isiga bakamiyorum".
- **Safety impact:** none on triage.
- **Code:** see A6c.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B3e. Aura: `aura_present` and `aura_type` (new)

- **Proposed text (tr):**
  - `aura_present` (`yes_no`): "Baş ağrınızdan önce ya da sırasında, gözünüzde zikzak ışıklar ya da bir
    yerinizde uyuşma gibi geçici bir şey oluyor mu?" Label: "Baş ağrısından önce geçici belirti".
    en "Before or during your headache, do you get something that passes, such as zigzag lights in your
    eyes or numbness somewhere?" / ar "قبل الصداع أو أثناءه، هل يحدث لكم شيء مؤقت، مثل أضواء متعرجة في
    العين أو خدر في مكان ما؟" / ru "Бывает ли перед головной болью или во время неё что-то временное,
    например зигзаги света перед глазами или онемение?"; labels "Passing signs before the headache" /
    "علامات مؤقتة قبل الصداع" / "Временные признаки перед головной болью".
  - `aura_type` (`multi_choice`, after "yes"): "Bunlardan hangileri oluyor? Birden fazlasını seçebilirsiniz."
    Options `gorme` "Gözümde ışıklar ya da zikzak çizgiler", `his` "Bir yerimde uyuşma ya da karıncalanma",
    `konusma` "Konuşmakta zorlanma", `diger` "Başka bir şey". Label: "Belirtinin türü".
    en "Which of these happen? You can choose more than one." Lights or zigzag lines in my eyes / Numbness or
    tingling somewhere / Trouble speaking / Something else. ar "أيٌّ من هذه يحدث لكم؟ يمكنكم اختيار أكثر من
    واحد." أضواء أو خطوط متعرجة في عيني / خدر أو تنميل في مكان ما / صعوبة في الكلام / شيء آخر. ru "Что из
    этого бывает? Можно выбрать несколько вариантов." Свет или зигзаги перед глазами / Онемение или
    покалывание / Трудно говорить / Что-то другое.
- **Evidence:** r2 R2-M1: "agridan 20 dk once zigzag simsekler" (free text on `vision_change` gave 422 in
  round 2); r3 M3: "evet zikzak ışıklar" mapped to plain "Evet".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none [ ] YELLOW on `his` or `konusma`
- **Safety impact:** the `his` and `konusma` options overlap the red flags `sudden_one_side_weakness` and
  `sudden_speech_difficulty`. Those stay asked directly and first (P6/P9); a "yes" here never replaces them.
- **Code:** nothing beyond the pack. #56 (open) keeps "zikzak ışıklar" as a note on `vision_change`.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B3f. Aura duration: `aura_minutes` (new)

- **Proposed text (tr):** "Bu belirtiler genellikle kaç dakika sürüyor?" `number`, unit `dakika`, `min: 0`,
  `max: 1440`. Label: "Belirtinin süresi".
  - en: "How many minutes do these signs usually last?" / ar: "كم دقيقة تستمر هذه العلامات عادةً؟" / ru:
    "Сколько минут обычно длятся эти признаки?"; labels "How long the signs last" / "مدة العلامات" /
    "Сколько длятся признаки".
- **Evidence:** "agridan 20 dk once zigzag simsekler" gives the timing before the pain, not the duration;
  r3 M9: "aura type and duration".
- **Tier / rule:** [ ] T1 [ ] T2 · [ ] none (owner sets any number)
- **Safety impact:** none without a rule.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### B4. Kardiyoloji

#### B4a. Smoking pack-years: `smoking_years`, `smoking_per_day` (new)

- **Pack · item:** `kardiyoloji.yaml`, after `smoking` in `[current, former]` (new trigger, module
  `smoking_detail`). Current `smoking`: "Sigara içiyor musunuz?" (Evet, içiyorum / Eskiden içerdim / Hiç
  içmedim), unchanged.
- **Proposed text (tr):**
  - `smoking_years`: "Toplam kaç yıl sigara içtiniz? Bıraktıysanız içtiğiniz yılları sayın." `number`, unit
    `yil`, `min: 0`, `max: 90`. en "In total, for how many years have you smoked? If you have stopped, count
    the years you smoked." / ar "كم سنة دخنتم في المجموع؟ إن كنتم قد أقلعتم، فاحسبوا سنوات التدخين." / ru
    "Сколько лет в общей сложности Вы курите? Если бросили, посчитайте годы, когда курили."
  - `smoking_per_day`: "Günde yaklaşık kaç sigara içiyorsunuz? Bıraktıysanız, o zamanki miktarı söyleyin."
    `number`, unit `tane`, `min: 0`, `max: 100`. en "About how many cigarettes a day do you smoke? If you have
    stopped, say how many you used to smoke." / ar "كم سيجارة تدخنون في اليوم تقريبًا؟ إن كنتم قد أقلعتم،
    فاذكروا العدد الذي كنتم تدخنونه." / ru "Сколько сигарет в день Вы примерно курите? Если бросили,
    назовите, сколько курили тогда."
- **Evidence:** r1: "kirk senedur sigara icerum"; r2 R2-M4: "40 yildur sigara icerum"; r3 M3: end-check edit
  "evet kirk senedur iciyrum" lost the years ("smoking ('kirk senedur' lost)").
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Safety impact:** none on triage.
- **Code:** waiting: no pack-year display exists; the staff summary would compute it from the two numbers
  (formula for the owner to confirm). #56 (open) keeps "kirk senedur" as a note on `smoking` meanwhile.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B4b. Family history of premature coronary disease (department item, or via B7)

- **Proposed text (tr):** "Anne, baba ya da kardeşlerinizden birinde genç yaşta kalp krizi ya da kalp damarı
  hastalığı oldu mu?" Label: "Ailede erken yaşta kalp hastalığı". What "genç yaşta" means is the owner's
  choice; the text can carry an age once set.
  - en: "Has your mother, father, a brother or a sister had a heart attack or heart artery disease at a young
    age?" / ar: "هل أُصيب أحد والديكم أو إخوتكم بنوبة قلبية أو بمرض في شرايين القلب في سن مبكرة؟" / ru:
    "Был ли у Вашей матери, отца, брата или сестры инфаркт или болезнь сосудов сердца в молодом возрасте?";
    labels "Early heart disease in the family" / "مرض قلب مبكر في العائلة" / "Ранние болезни сердца в
    семье".
- **Placement:** [ ] kardiyoloji item [ ] only as a B7 option
- **Evidence:** finding only. r3 M9: "P1 kardiyoloji: smoking pack-years; family history of premature CAD.
  No family-history item exists in any pack."
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Safety impact:** none on triage. The extraction guard drops any fact about a relative (#47), so a told
  family history is lost today.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### B5. Dahiliye (new-diabetes pattern)

Shared evidence (P7, polyuria, polydipsia, 6 kg weight loss, father diabetic): r1 C8: "babam şeker hastası,
insülin yapmak" and "ben şeker yok, babam şeker var"; r2 C8 row: "babam şeker hastası var", "babam şeker
var"; r2 R2-M2: "tuvalet çok gitmek" (told), yet `urination_change` was pre-empted; r3 M7: "yok yok, kan
mafi. ama gözüm biraz bulanık olmak bazen" and "ağrı yok dedim. bacak bazen karıncalanmak ama" (extra
symptoms dropped). All go in `content/packs/dahiliye.yaml` ([ ] also `endokrinoloji.yaml`, which today has
only `common` and `common_genel`).

#### B5a. Family history of diabetes (department item, or via B7)

- **Proposed text (tr):** "Anne, baba ya da kardeşlerinizden birinde şeker hastalığı var mı?" Label: "Ailede
  şeker hastalığı".
  - en: "Does your mother, father, a brother or a sister have diabetes?" / ar: "هل لدى أحد والديكم أو
    إخوتكم مرض السكري؟" / ru: "Есть ли сахарный диабет у Вашей матери, отца, брата или сестры?"; labels
    "Diabetes in the family" / "السكري في العائلة" / "Диабет в семье".
- **Placement:** [ ] dahiliye item [ ] only as a B7 option
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Safety impact:** none on triage. Gives the father's diabetes a place instead of being dropped (or, before
  #47, being recorded as the patient's).
- **Code:** nothing beyond the pack. Waiting (optional): fill it from a kinship clause instead of dropping it.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B5b. `polyuria` (new)

- **Proposed text (tr):** "Son zamanlarda her zamankinden çok daha sık idrara çıkıyor musunuz?" Label: "Çok
  sık idrara çıkma".
  - en: "Lately, have you been passing urine much more often than usual?" / ar: "هل تتبولون مؤخرًا أكثر
    بكثير من المعتاد؟" / ru: "В последнее время Вы мочитесь намного чаще обычного?"; labels "Passing urine
    very often" / "كثرة التبول" / "Частое мочеиспускание".
- **Relation:** `urination_change` ("Tuvalete çıkarken yanma oluyor mu, ya da çok sık mı tuvalete
  gidiyorsunuz?") asks burning or frequency together. [ ] keep both [ ] narrow `urination_change` to burning.
- **Tier / rule:** [ ] T1 [ ] T2 · see B5f
- **Safety impact:** see B5f.
- **Code:** the story cue fill already fills `urination_change` from "cok tuvalete gitmek, gece kalkmak"
  (#52); it would fill `polyuria` instead.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B5c. `polydipsia` (new)

- **Proposed text (tr):** "Son zamanlarda her zamankinden çok daha fazla su içiyor musunuz?" Label: "Çok su
  içme".
  - en: "Lately, have you been drinking much more water than usual?" / ar: "هل تشربون مؤخرًا ماءً أكثر
    بكثير من المعتاد؟" / ru: "В последнее время Вы пьёте намного больше воды, чем обычно?"; labels
    "Drinking a lot of water" / "كثرة شرب الماء" / "Много пьёт воды".
- **Tier / rule:** [ ] T1 [ ] T2 · see B5f
- **Safety impact:** see B5f.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B5d. Follow-ups after polyuria or polydipsia (new, module `hyperglycaemia`)

- **Proposed text (tr):** "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz." (the dahiliye
  `digestive_symptoms` question text). `multi_choice`: `bulanik_gorme` "Bulanık görme", `karincalanma`
  "Ellerde ya da ayaklarda karıncalanma", `sik_enfeksiyon` "Sık sık enfeksiyon geçirme", `hicbiri`
  "Hiçbiri". Label: "Şekerle ilgili belirtiler".
  - en: "Which of these do you have? You can choose more than one." Blurred vision / Tingling in the hands or
    feet / Getting infections often / None.
  - ar: "أيٌّ من هذه لديكم؟ يمكنكم اختيار أكثر من واحد." تشوّش الرؤية / تنميل في اليدين أو القدمين /
    التهابات متكررة / لا شيء منها.
  - ru: "Что из этого у Вас есть? Можно выбрать несколько вариантов." Нечёткое зрение / Покалывание в руках
    или ногах / Частые инфекции / Ничего из этого.
- **Evidence:** r3 M9: "polyuria and polydipsia follow-ups (blurred vision, tingling, infections, known
  glucose)"; r3 M7 quotes above. Not proposed here: the round 2 DKA/HHS screen (vomiting, abdominal pain,
  rapid breathing, confusion), which the task list did not include; [ ] add it as a separate proposal.
- **Tier / rule:** [ ] T1 [ ] T2 · none
- **Safety impact:** none on triage.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B5e. Known glucose value: `known_glucose` (new, module `hyperglycaemia`)

- **Proposed text (tr):** "Kan şekeriniz son zamanlarda ölçüldüyse, kaç çıktı?" `number`, `allow_skip: true`,
  bounds set by the owner. Label: "Bilinen kan şekeri".
  - en: "If your blood sugar was measured recently, what was the number?" / ar: "إن قيس سكر الدم لديكم
    مؤخرًا، فكم كانت النتيجة؟" / ru: "Если недавно измеряли сахар в крови, какой был результат?"; labels
    "Known blood sugar" / "سكر الدم المعروف" / "Известный уровень сахара".
- **Tier / rule:** [ ] T2 · none
- **Safety impact:** none on triage.
- **Code:** nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

#### B5f. YELLOW with a staff note "kapiller kan şekeri"

- **Pack · item:** `dahiliye.yaml`, new `yellow_rules` entry `y_hyperglycaemia_pattern` when `polyuria`,
  `polydipsia` and `weight_loss` are all "yes" ([ ] or when two of the three are yes).
- **Staff note text (tr, staff only):** "Kapiller kan şekeri" (as named in r3 M9); full wording for the
  owner, e.g. "Çok idrar, çok su içme ve kilo kaybı: kapiller kan şekeri".
- **Evidence:** r3 M9: "'poliüri + polidipsi + kilo kaybı' → YELLOW with a staff note 'kapiller kan
  şekeri'"; r3 P7 row: "no flag for a same-day glucose check"; r2 R2-M5: "Nothing prompts staff for
  point-of-care glucose."
- **Safety impact:** more YELLOW sessions in dahiliye. Note: `weight_loss` is T2 in dahiliye and can be
  dropped by budget (P8), so an all-three rule may not fire: [ ] raise `weight_loss` to T1 [ ] rule on
  polyuria and polydipsia only.
- **Code:** waiting: a `yellow_rules` entry has only `id` and `when` (`dsl.py` `YellowRule`); a staff note
  needs a new field (e.g. `staff_note_tr`) and the staff handoff/summary to show it. Round 3 tags this
  "[decision-table draft]", but decision tables never touch triage (content/decision/README.md), so a YELLOW
  must be a pack rule.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### B6. GI after RED: one haemodynamic item

- **Pack · item:** `dahiliye.yaml` and `gastroenteroloji.yaml` (RED `r_blood_vomit_stool`)
- **Current:** RED moves the session to the RED screen on the same turn (P10); nothing is asked after it.
  The staff handoff (#49) already carries the trigger, the told complaint, medicines "aspirin, ağrı kesici"
  (unverified) and diabetes (r3 verification).
- **Proposed (owner chooses):**
  - [ ] (a) Staff only: a static handoff prompt on RED from these two packs, e.g. "Ayağa kalkınca baş
    dönmesi ya da bayılma: hastaya sorun". No patient text, Turkish only.
  - [ ] (b) A patient item asked before the red flag (it cannot come after it): `orthostatic_dizziness`
    "Ayağa kalktığınızda başınız dönüyor ya da gözünüz kararıyor mu?" Label: "Ayağa kalkınca baş dönmesi".
    en "When you stand up, do you feel dizzy or does your vision go dark?" / ar "عندما تقفون، هل تشعرون
    بدوار أو يظلم نظركم؟" / ru "Когда Вы встаёте, кружится ли голова или темнеет в глазах?"; labels
    "Dizziness on standing" / "دوار عند الوقوف" / "Головокружение при вставании".
- **Evidence:** r1 per-persona (74F): "Handoff is missing antithrombotic/NSAID use, haemodynamic symptoms and
  age"; r1 C5 cue table: orthostatic cues "ayaga kalkinca … goz karar"; r1 C5: "dışkım kömür gibi kapkaraydı
  … aspirin"; r3 M9: "P4 GI: after RED, one haemodynamic item (dizziness or fainting on standing) in the staff
  handoff, if clinicians agree."
- **Safety impact:** (a) none on the patient flow; (b) one more question before the bleeding red flag for
  every patient in these departments, which delays the red flag by one question unless ordered after it.
- **Code:** (a) waiting: `staff_view.handoff` would add the line; (b) nothing beyond the pack.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### B7. Family history (no pack has one)

- **Pack · item:** `content/packs/common.yaml` · `family_history` (new) ([ ] also `common_cocuk.yaml`)
- **Current text:** new item. `grep` over `content/packs/*.yaml` finds no family-history item.
- **Proposed text (tr):** "Anne, baba ya da kardeşlerinizde bunlardan biri var mı? Birden fazlasını
  seçebilirsiniz." `multi_choice`: `diabetes` "Şeker hastalığı", `early_heart` "Genç yaşta kalp krizi",
  `other` "Başka bir hastalık", `none` "Hiçbiri". Label: "Ailede hastalık". Further options are the owner's.
  - en: "Does your mother, father, a brother or a sister have any of these? You can choose more than one."
    Diabetes / Heart attack at a young age / Another illness / None. Label: "Illness in the family".
  - ar: "هل لدى أحد والديكم أو إخوتكم أيٌّ من هذه؟ يمكنكم اختيار أكثر من واحد." السكري / نوبة قلبية في سن
    مبكرة / مرض آخر / لا شيء منها. Label: "أمراض في العائلة".
  - ru: "Есть ли что-то из этого у Вашей матери, отца, брата или сестры? Можно выбрать несколько вариантов."
    Сахарный диабет / Инфаркт в молодом возрасте / Другая болезнь / Ничего из этого. Label: "Болезни в
    семье".
- **Evidence:** r1 C8 "[needs sign-off] Add a `family_history_diabetes` / `family_history` item"; r2 C8 row:
  "no `family_history` item exists, so it was lost twice"; r3 verdict: "There is no family-history item in any
  pack." Quotes as B5.
- **Tier / rule:** [ ] T2 [ ] T1 · none
- **Safety impact:** none on triage. Makes B4b and B5a unnecessary if approved instead of them.
- **Code:** waiting (optional): a kinship clause ("babam şeker hastası") could fill it as a pending fact
  instead of being dropped by the `other_person` guard.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

---

## C. Templates and copy

### C1. `why_tr` for each universal red flag

- **Mechanism:** a new optional item field `why_tr` (and `why` in the translation files), shown when the
  patient asks "neden soruyorsunuz?". Today the booth shows one generic catalogue line for every item
  (`apps/patient-web/src/i18n/tr.ts` `booth2.guide.why`: "Haklısınız, ilgisiz görünebilir. Bazı önemli
  soruları herkese soruyoruz, böylece gözden bir şey kaçmasın. Kısaca cevaplarsanız hemen devam ederiz."),
  which is app copy, not pack text under sign-off.
- **Evidence:** r1 m1 and r2 R2-C3: "Bu soruyu herkese soruyoruz; acil durumları kaçırmamak için." (the
  reviews' proposed line); r3 M2 / verification: "yok be kanama ne alakasi", "yok ne alakasi var"; r3 m1:
  "neden kan sormak hep?"; r2: "yok pek sanmam, ama bunlar tumor belirtisi mi neden soruyosunuz".
- **Safety impact:** none on triage; the answer said with the question is kept (#50, r3 verification).
- **Code:** ready: patient-web reads an optional `question.why_tr` (`chat/model.ts`, `lib/schemas.ts`) and
  falls back to the catalogue line. Waiting: the DSL field, the compiler, the translations and the API
  `Question.why_tr` (no `why_tr` in `services/` today).

| Id | Pack · item | Current | Proposed `why_tr` (tr) | en / ar / ru | Decision |
| --- | --- | --- | --- | --- | --- |
| C1a | `common` · `severe_bleeding` | none | "Bu soruyu herkese soruyoruz, acil bir durumu kaçırmamak için." | "We ask everyone this question, so that we do not miss anything urgent." / "نطرح هذا السؤال على الجميع، حتى لا يفوتنا أي أمر عاجل." / "Мы задаём этот вопрос всем, чтобы не пропустить ничего срочного." | [ ] Approve [ ] Edit [ ] Reject |
| C1b | `common_cocuk` · `severe_bleeding` | none | "Bu soruyu her çocuk için soruyoruz, acil bir durumu kaçırmamak için." | "We ask this about every child, so that we do not miss anything urgent." / "نطرح هذا السؤال عن كل طفل، حتى لا يفوتنا أي أمر عاجل." / "Мы задаём этот вопрос о каждом ребёнке, чтобы не пропустить ничего срочного." | [ ] Approve [ ] Edit [ ] Reject |
| C1c | `common_cocuk` · `child_lethargy` | none | as C1b | as C1b | [ ] Approve [ ] Edit [ ] Reject |
| C1d | `common_cocuk` · `child_breathing_difficulty` | none | as C1b | as C1b | [ ] Approve [ ] Edit [ ] Reject |
| C1e | `common_cocuk` · `child_dehydration` | none | as C1b | as C1b | [ ] Approve [ ] Edit [ ] Reject |
| C1f | `common_cocuk` · `child_seizure` | none | as C1b | as C1b | [ ] Approve [ ] Edit [ ] Reject |
| C1g | `common_genel` · `self_harm_thoughts` | none; the question already opens with "Bu soruyu herkese soruyoruz." | [ ] no `why_tr` (the reason is in the question) [ ] reuse the help text "Yanıtınızı yalnızca sizinle ilgilenecek sağlık ekibi görür. İsterseniz bunu bir görevliyle yüz yüze de konuşabilirsiniz." | existing help translations | [ ] Approve [ ] Edit [ ] Reject |

### C2. Lead-in for a told red flag

- **Where:** `apps/patient-web/src/i18n/tr.ts` · `booth2.guide.told` (and `en.ts`, `ar.ts`, `ru.ts`), used
  when `question.told` is set (#55).
- **Current text (tr):** "Anlattıklarınızdan not aldım: {label}: {value}. Önemli olduğu için bir kez daha
  soruyorum." (then the pack question, verbatim). en "You already told me: {label}: {value}. It is
  important, so I am asking once more to be sure." ar "لقد أخبرتني: {label}: {value}. لأن هذا مهم، أسأل مرة
  أخرى للتأكد." ru "Вы уже сказали: {label}: {value}. Это важно, поэтому уточню ещё раз."
- **Proposed text (tr):** "Söylediğiniz: “{label}: {value}”. Doğru mu?"
  - en: "You told me: “{label}: {value}”. Is that right?"
  - ar: "قلتم لنا: «{label}: {value}». هل هذا صحيح؟"
  - ru: "Вы сказали: «{label}: {value}». Верно?"
- **Where it would live (owner chooses):** [ ] pack-level template under sign-off (new DSL field) [ ]
  `content/phrases/ui_phrases_*.yaml` [ ] keep in the app catalogue.
- **Open points:**
  - The reviews wrote "Söylediğiniz: '…'". `question.told` carries only the pack label and the rendered value,
    never the patient's words (api.md). Quoting the patient's own words would need a contract change, and the
    booth would read them aloud.
  - It replaces the question with a confirmation. Proposed handling: "Evet" records the told value as the
    answer; "Hayır" or anything unclear asks the pack question verbatim. For a red flag the told value is
    always "yes" (text never gives a red-flag "no"), so "Evet" fires RED.
- **Evidence:** r3 M6: "[needs sign-off for the template]"; replies "dedim ya, var", "evet dedim ya"; r3
  verdict: "Patients wrote 'dedim ya' or 'kaç kere diyecum' in 6 of 7 sessions."
- **Safety impact:** P2 holds (the answer still decides). The patient confirms a summary of their words
  rather than answering the pack question; the owner decides if that is equivalent for red flags.
- **Code:** ready: `question.told` (#55). Waiting: the "Hayır → ask verbatim" branch in patient-web.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### C3. "Anlattıklarınızdan anladığım" read-back lead-in

- **Where:** `tr.ts` · `chat.factIntro` / `chat.factCheck` (end check), or the C2 slot for urgent items.
- **Current text (tr):** factIntro "Anlattıklarınızdan birkaç şeyi doğru anlamış mıyım, bir bakalım.";
  factCheck "{label}: {value}. Doğru anlamış mıyım?"
- **Proposed text (tr):** "Anlattıklarınızdan anladığım: {label}: {value}. Doğru mu?"
  - en: "From what you told me, I understood: {label}: {value}. Is that right?"
  - ar: "فهمت مما أخبرتموني به: {label}: {value}. هل هذا صحيح؟"
  - ru: "Из Вашего рассказа я понял(а): {label}: {value}. Верно?"
- **Use (owner chooses):** [ ] end-check card (replaces factCheck) [ ] urgent items with a pending yes (r1
  M2 / r2 R2-M7) [ ] both
- **Evidence:** r1 M2: "evet dedim ya", "bel dedim ya", "onu da yazmistim", "oglum dedim ya"; r2 R2-M7:
  "[needs sign-off] Add the lead-in 'Anlattıklarınızdan anladığım: …; doğru mu?'"
- **Safety impact:** none on triage (P2 unchanged).
- **Code:** ready (catalogue string).
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### C4. Neutral acknowledgement of a fear

- **Where:** new booth line, shown once when a deterministic fear cue is found ("bu tümör mü?", "korkuyorum").
- **Current:** nothing is said; #56 (open) sends the stated fear to staff only (`handoff.concerns`).
- **Proposed text (tr):** "Endişenizi doktorunuza ileteceğiz."
  - en: "We will pass your concern on to your doctor."
  - ar: "سننقل قلقكم إلى طبيبكم."
  - ru: "Мы передадим Ваше беспокойство врачу."
- **Conflict to resolve first:** pack revision 2 removed "Yanıtlarınız doktorunuza iletilecek." because
  summaries are no longer sent to doctors (content/packs/SIGNOFF.md). The proposed line promises delivery to
  the doctor; #56 shows the fear in the staff handoff and staff summary only. [ ] keep the text only if the
  concern really reaches the doctor [ ] use "Endişenizi not aldım." (en "I have noted your concern." / ar "لقد
  سجّلت قلقكم." / ru "Я записал(а) Ваше беспокойство.") [ ] "Endişenizi görevliye ileteceğiz." if staff is the
  recipient.
- **Evidence:** r2 m7: "bu tümör mü??"; r2: "bunlar tumor belirtisi mi"; r3 m4/m6: "…ben korkmak yani.
  şukran", "The patient's fear was never acknowledged (P2)".
- **Safety impact:** none on triage. No reassurance and no LLM text (r3 m6).
- **Code:** waiting: #56 (open) has the deterministic fear cue (`concerns_from_narrative`); the booth line is
  not wired.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### C5. Check after a general "no": "Şeker hastalığınız da yok, değil mi?"

- **Where:** before `diabetes` / `hypertension` (`common.yaml`) when an earlier general answer said no
  (`chronic_illness = no`, `chronic_conditions` / `heart_history` = "Hiçbiri", or "başka yok").
- **Current:** the pack question is asked as is ("Size daha önce şeker hastalığı olduğu söylendi mi?"); with
  "Hiçbiri" the items get pending "no" facts checked at the end (#51).
- **Proposed text (tr), owner chooses:**
  - [ ] (a) "Şeker hastalığınız da yok, değil mi?" / "Yüksek tansiyonunuz da yok, değil mi?" en "You do not
    have diabetes either, is that right?" / ar "وليس لديكم السكري أيضًا، أليس كذلك؟" / ru "Сахарного
    диабета у Вас тоже нет, верно?"
  - [ ] (b) a positive form: "Bir doktor size hiç şeker hastalığınız olduğunu söyledi mi?" en "Has a doctor
    ever told you that you have diabetes?" / ar "هل قال لكم طبيب من قبل إن لديكم مرض السكري؟" / ru
    "Говорил ли Вам когда-нибудь врач, что у Вас сахарный диабет?"
- **Polarity risk of (a):** "Evet" to a "… yok, değil mi?" question means "right, I do not". The readers map
  "evet" to `yes` for the item, which would record diabetes = yes. (a) needs an inverted answer mapping; #40
  already flags negative questions as risky on red flags.
- **Evidence:** r3 R2-M7 row: "Still asked after a general 'no other illness': P1 'baska yok' then DM; P2 DM;
  P3 HTN; P7 chronic illness asked twice"; r3 m2 (same finding); r1 M5:
  "tansiyon dedim ya. baska yok". Round 3 challenger: "patients often do not count DM or HTN as a 'chronic
  illness', so explicit asking is defensible."
- **Safety impact:** none on triage (no rule reads `diabetes` or `hypertension`); (a) risks a false "yes" in
  the record without the mapping.
- **Code:** waiting: a template slot (DSL or catalogue) and, for (a), an inverted reading.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

---

## D. Staff-only labels

Turkish only, never shown or spoken to the patient, never translated (`STAFF_KEYS` in `tr.ts`). Listed
exactly as in the code. #56 is open (not merged); its labels are read from its head commit
`1a640c1`.

| Id | PR | File · key | Label (exact) | Decision |
| --- | --- | --- | --- | --- |
| D1 | #49 | `apps/patient-web/src/i18n/tr.ts` · `staff.handoffTitle` | `Görevli için: hastanın anlattıkları` | [ ] Approve [ ] Edit [ ] Reject |
| D2 | #49 | `tr.ts` · `staff.handoffUnverified` | `Hikâyedeki bilgiler hasta tarafından doğrulanmadı.` | [ ] Approve [ ] Edit [ ] Reject |
| D3 | #49 | `tr.ts` · `staff.handoffTrigger` | `Acil uyarı` | [ ] Approve [ ] Edit [ ] Reject |
| D4 | #49 | `tr.ts` · `staff.handoffComplaint` | `Şikâyet` | [ ] Approve [ ] Edit [ ] Reject |
| D5 | #49 | `tr.ts` · `staff.handoffMedicines` | `İlaçlar` | [ ] Approve [ ] Edit [ ] Reject |
| D6 | #49 | `tr.ts` · `staff.handoffAgeSex` | `Yaş / cinsiyet` | [ ] Approve [ ] Edit [ ] Reject |
| D7 | #49 | `tr.ts` · `staff.handoffAlert` | `Hikâyede söylenen acil belirti` | [ ] Approve [ ] Edit [ ] Reject |
| D8 | #49 | `tr.ts` · `staff.handoffTold` | `Hastanın anlattıkları (doğrulanmadı)` | [ ] Approve [ ] Edit [ ] Reject |
| D9 | #49 | `tr.ts` · `staff.handoffConflicts` | `Çelişki` | [ ] Approve [ ] Edit [ ] Reject |
| D10 | #49 | `services/api/src/onvizit_api/staff_view.py` · `CONFLICT_TEXT_TR` | `Hikâyede anlattı, soruya "Hayır" dedi: kontrol edin` | [ ] Approve [ ] Edit [ ] Reject |
| D11 | #56 (open) | `tr.ts` · `staff.handoffConcerns` | `Hastanın endişesi` | [ ] Approve [ ] Edit [ ] Reject |
| D12 | #56 (open) | `staff_view.py` · `CONCERN_LABEL_TR` | `Hastanın endişesi` | [ ] Approve [ ] Edit [ ] Reject |
| D13 | #56 (open) | `staff_view.py` · `NOTE_LABEL_TR`, rendered as `f"{item.get('value_tr')} ({NOTE_LABEL_TR}: {item['note_tr']})"` | `Hastanın sözleri` | [ ] Approve [ ] Edit [ ] Reject |
| D14 | #45 (related, used by #49) | `packages/protocols/src/onvizit_protocols/summary.py` · `TOLD_UNCONFIRMED_TEXT["tr"]`, rendered as `f"{TOLD_UNCONFIRMED_TEXT.get(lang, …)}: {shown}"` | `Hasta anlattı (doğrulanmadı)` | [ ] Approve [ ] Edit [ ] Reject |

Evidence: r1 C3 and r2 R2-C2 (melena and TIA handoffs showed "Sorulmadı" for what the patient told, e.g.
"her gün aspirin bi de ağrı kesici içiyorum, şekerim de var metformin kullanıyom"); r3 verification: the
handoff "carries the trigger `r_blood_vomit_stool`, the told complaint, medicines 'aspirin, ağrı kesici'
(unverified), diabetes and the story alert". Safety impact: staff wording only; triage and the patient's
summary are unchanged (`document_hash` byte-identical, #49).

---

## E. Draft decision-table changes (#55)

Every `content/decision/*.yaml` header says: "Changelog: 0.1.1 (2026-12-11, sim review r3: M4, M5, m1, m2)
added the `dedupe` rules at the end. They AWAIT CLINICAL REVIEW like the rest of this draft". These rules
run in every environment, whatever `ONVIZIT_DECISION_MODEL` says (`booth_service.dedupe`). They never waive
a red flag or an item a RED/YELLOW rule reads, and implied facts are pending until the patient confirms them
(P2).

| Id | Tables | Rule (as in the YAML) | Clinical assumption the owner approves | Evidence | Decision |
| --- | --- | --- | --- | --- | --- |
| E1 | all 26 | `order_last: [severe_bleeding]` | The universal bleeding screen can come after every other item of the pick pool (still always asked, P6). | r3 m1: "neden kan sormak hep?" | [ ] Approve [ ] Edit [ ] Reject |
| E2 | dahiliye | `order_last: [severe_bleeding, chronic_illness]` | `chronic_illness` waits until the department's list `chronic_conditions` has been asked. | r3 m2 | [ ] Approve [ ] Edit [ ] Reject |
| E3 | 25 (all but pediatri, which has no `pain_score`) | `covers: {item: pain_score, by: [severity], cues: ["agri", "agriy", "sanci", "sizl", "zonk", "sikis", "batiy", "yaniy"]}`; with `when_yes: [chest_pain_present]` (kardiyoloji), `[headache_present]` (noroloji), `[abdominal_pain]` (dahiliye) | Once `severity` ("Şu anda ne kadar şiddetli?") is known and the complaint is pain, the 0-10 pain score holds no new information. The cue may come from the story (unconfirmed words). See A2. | r3 M4: "Şikâyetin şiddeti 0/10" and "Ağrı puanı 6/10" | [ ] Approve [ ] Edit [ ] Reject |
| E4 | kardiyoloji | `{item: pain_qualities, by: [cp_character]}` and `{item: cp_character, by: [pain_qualities]}` | The generic pain-quality list (12 options) and the chest-pain character list (4 options: Baskı veya sıkışma, Batma, Yanma, Başka bir his) are the same question; either answer covers the other. | r3 M5: "'hangileri anlatıyor?' … came after cp_character and cp_trigger were known" | [ ] Approve [ ] Edit [ ] Reject |
| E5 | kardiyoloji | `implies: {when: {item: chest_pain_present, eq: "yes"}, item: pain_sites, value: [gogus]}` | Chest pain "yes" means the pain site includes "Göğüs" (pending, checked at the end). | r3 M5: "bogrum ile sol kol" stored only `['sol_kol']` | [ ] Approve [ ] Edit [ ] Reject |
| E6 | kardiyoloji | `implies: {when: {item: cp_trigger, eq: "exertion"}, item: pain_frequency, value: aralikli}` | **Exertional chest pain implies a pending `pain_frequency = aralikli` ("Gelip gidiyor").** `cp_trigger = both` implies nothing. | r3 M5; r1 M3: "simdi sifir. merdivende olunca bes alti" | [ ] Approve [ ] Edit [ ] Reject |
| E7 | noroloji | `implies: {when: {item: headache_present, eq: "yes"}, item: pain_sites, value: [bas]}` | Headache "yes" means the pain site includes "Baş" (pending). | r3 M6: "Başınız ağrıyor mu?" → "evet dedim ya" | [ ] Approve [ ] Edit [ ] Reject |
| E8 | dahiliye | `covers: {item: chronic_illness, by: [chronic_conditions]}` | **Any answer to `chronic_conditions`, including "Hiçbiri", covers `chronic_illness`.** Consequence: `chronic_illness_list` (opened only by `chronic_illness = yes`) is never asked, so a long-term illness outside the four options (Şeker hastalığı, Yüksek tansiyon, Böbrek hastalığı, Karaciğer hastalığı) is not recorded in dahiliye. | r3 m2: "P7 chronic illness asked twice" | [ ] Approve [ ] Edit [ ] Reject |

Code: `onvizit_protocols.decision_model.dedupe_actions`, engine event `item_covered`, implied facts with
`origin: "implied"`; tested in `packages/protocols/tests/test_dedupe.py`. Not part of #55 and not listed
here: the draft alert cues added in #46 (melena, one-sided weakness, speech), which the CHANGELOG also marks
"pending clinical review".

---

## F. Open protocol questions

### F1. `yellow_review` code `red_flag_story_conflict` (proposed in #49)

- **Where:** engine triage (`triage.yellow_review`), [docs/contracts/api.md](../contracts/api.md), staff
  handoff `conflicts`.
- **Current:** a red flag told in the story and then answered "Hayır" is shown to staff as a conflict
  (`CONFLICT_TEXT_TR`, D10); triage is unchanged (P2); `yellow_review` is not used because it is part of the
  engine's replayed triage and adding a code there is a triage change (api.md).
- **Proposed (owner chooses):**
  - [ ] (a) Add the review code `red_flag_story_conflict` to `triage.yellow_review`. It never changes the
    level (P1), but the conflict reaches the queue view as well as the handoff.
  - [ ] (b) Keep it in the staff handoff and staff summary only (today).
  - Not offered: raising the level to YELLOW from the story mention. The mention is unconfirmed text, so
    that would need a P2 amendment.
- **Evidence:** r2 R2-M6: "If the narrative closed on an alert cue for item X and X is then answered `no`, do
  not clear it. Set `yellow_review` / staff call with the matched cue"; TIA story "Dedim ya, sabah sağ elim
  tutmadı bardağı. Ama geçti." and the probe "hayır, şimdi yok" (now an abstention, #50).
- **Safety impact:** (a) staff see the conflict in more places; replayed sessions recorded before the change
  keep their old `yellow_review` (P15 needs the code recorded, not recomputed; to be confirmed in the
  implementation).
- **Code:** ready: conflict detection in `staff_view.handoff`. Waiting: the engine code and a replay test.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

### F2. What a correction intent ("ateş yok dedim") does to the record

- **Where:** `understand(..., answered=...)` → `corrects_item`; `POST …/interpret` returns
  `correction: {item_id, value}`; patient-web ignores it.
- **Current:** detected and ignored. api.md: "It is never applied to the record: the recorded answer changes
  only through the end check (`PATCH …/facts`) or `POST /answers`." Answers to direct questions never appear
  in the end check, so P7 could not undo "Ateş: Evet".
- **Proposed (owner chooses):**
  - [ ] (a) Keep ignoring it.
  - [ ] (b) Offer the patient a confirmation, then apply it through the existing mid-interview correction
    endpoint (`PUT answers/{item_id}`, engine `summary_edited` with `via: "correction"`; triage re-runs; a RED
    already raised stays latched). Proposed booth line (tr): "Daha önce {label} için “{old}” olarak not
    aldım. “{new}” olarak düzelteyim mi?" en "Earlier I noted “{old}” for {label}. Shall I change it to
    “{new}”?" ar "سجّلت سابقًا «{old}» بخصوص {label}. هل أغيّره إلى «{new}»؟" ru "Ранее я записал(а) «{old}»
    для пункта «{label}». Исправить на «{new}»?"
  - [ ] (c) Apply it directly without a confirmation (not recommended here: the reply answered a different
    question).
- **Evidence:** r3 C1: "ateş mafi" → "Yani: Evet, doğru mu?" → fever_present = yes; the patient's protest "ne
  ateşi? ateş yok dedim, mafi yani yok" was "not understood", so the record could not be corrected (summary
  "Ateş: Evet" next to "Ateşin süresi: 0 gün").
- **Safety impact:** (b) and (c) can lower triage (a YELLOW from the corrected item can drop; RED never
  clears). A correction from "no" to "yes" can raise it.
- **Code:** ready: detection (`understand.py` `_correction`), API field (`booth_service.interpret`), the
  correction endpoint (`booth_service` `summary_edited`, metric `onvizit_api_answer_corrections`). Waiting:
  the patient-web flow and the booth line.
- **Decision:** [ ] Approve  [ ] Edit  [ ] Reject

---

## How to sign

The steps follow [content/packs/SIGNOFF.md](../../content/packs/SIGNOFF.md),
[content/interview/SIGNOFF.md](../../content/interview/SIGNOFF.md) and the packs README. Never add a
signature on someone's behalf.

1. **Decide.** The clinical owner ticks one box per row (Approve, Edit with the new wording written next to
   it, or Reject) in a copy of this file or in the PR review. Unticked rows stay open.
2. **Packs (groups A, B, C1).** An engineer edits the approved rows into `content/packs/**`, bumps each
   changed pack's `version`, and lists every new `PackRegistry.pack_hash` under *Pending re-signoff* in
   `content/packs/SIGNOFF.md`. A new number carries the packs README marker `"TODO: requires clinical sign-off"`
   until it is set. Items that need a DSL or engine change (A1a derived, A2 (b), A3, A6 aliases, B5f, C1) land with
   that change and its tests first.
3. **Translations.** Every changed pack's `i18n/<lang>/<pack>.yaml` gets the new texts with `draft: true`,
   `signoff: null` and the new `source_sha256`. A native-speaking clinician reviews each file and sets
   `draft: false` and `signoff: {by, role, at}`. Until then that language is not offered in production.
4. **Sign-off record.** The clinical owner replaces each `signoff` marker with `{by, role, at}`; then the
   hashes move from *Pending re-signoff* to the table of approved hashes and a revision row (revision 7) is added
   describing the change, in the same PR.
5. **Contracts and README.** A3 changes P6 in `docs/contracts/safety-properties.md`; A4a changes the
   "Derived items" rule in `content/packs/README.md`. Both are edited in the same PR as the pack change they
   allow, and named in the revision row.
6. **Decision tables (group E).** The tables stay `status: "draft — pending clinical review"` until the same
   reviewers approve them (content/decision/README.md); a rejected rule is removed and the table version
   bumped.
7. **Copy and staff labels (groups C2-C5, D, F).** These live outside the packs. Record the decision in the
   PR that changes them (and, if the owner wants them under the pack record, in the SIGNOFF.md revision row).
8. **Check.** `cd packages/protocols && .venv/bin/pytest tests/test_content_packs.py tests/properties -q`
   and the API tests; the list of values still waiting for sign-off (ops console) must be empty
   before production.
