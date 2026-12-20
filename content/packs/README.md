# Protocol packs (DSL v2)

> **Signed.** Every shipped pack hash is in the signed table of [SIGNOFF.md](SIGNOFF.md) (revision 7,
> 2026-12-11, `Vivax Teknoloji` on the clinical owner's instruction), including the en/ar/ru
> translations. Any change to a pack changes its hash and needs a new sign-off.

The packs are compiled and validated by `onvizit_protocols` (`packages/protocols`). The API loads
them with `PackRegistry.load(Path("content/packs"))`; a pack that fails validation stops the service
from starting.

## Files

| File | Kind | Content |
|---|---|---|
| `common.yaml` | `common` | Adult core every adult department includes: main complaint, onset (and how long ago), severity, pain (score, frequency, sites, qualities), age, sex, pregnancy (age/sex gated) with obstetric history, past history (long-term conditions, diabetes, high blood pressure, operations), fall risk, blood group, height and weight, allergies, current medicines, and the severe-bleeding red flag |
| `common_genel.yaml` | `common` | Generic content of Genel: self-harm screening (red flag), fever, general complaints. Included by `genel`, `psikiyatri` and the departments without department-specific questions |
| `common_cocuk.yaml` | `common` | Child core for `pediatri`, asked to the companion about "çocuğunuz", with child red flags (fever under three months, very sleepy, breathing difficulty, dehydration, seizure) |
| `kardiyoloji.yaml` | `department` | Chest pain at rest > 20 min, chest pain with sweating or breathlessness, fainting |
| `dahiliye.yaml` | `department` | Blood in vomit or stool, sudden severe abdominal pain |
| `noroloji.yaml` | `department` | Sudden one-sided weakness, sudden speech difficulty, worst/sudden headache |
| `gogus_hastaliklari.yaml` | `department` | Severe breathlessness at rest, coughing blood |
| `ortopedi.yaml` | `department` | Cold/numb injured limb, new bladder/bowel control problem with back pain |
| `genel.yaml` | `department` | General fallback (unknown department codes resolve here); `common` + `common_genel` |
| 20 more department packs | `department` | The standard outpatient list (Kadın Hastalıkları ve Doğum, surgical and medical departments, Pediatri). Which have department-specific red flags and which carry only the generic content is listed in `docs/review/pack-wording-2026-12.md` |

The file name must equal `pack_id`. Department packs list the common packs they use in `includes`.

## Authoring rules

- **Language.** Turkish, B1 level, `siz` form, one question per screen (at most one `?`), open and
  easy wording. No diagnosis or treatment language: the patient is asked, never told what they have
  or what to do medically. Tests in `packages/protocols/tests/test_content_packs.py` check these.
- **Verbatim text.** Questions and RED scripts are shown and spoken exactly as written. The compiler
  expands numbers and units to words (`20 dakika` → `yirmi dakika`) only for the TTS clip and hashes
  that normalised form; the screen shows `text_tr` byte for byte.
- **Tiers.** `T0` core, always asked. `T1` important, always asked once active. `T2` detail, asked
  while the time budget, fatigue cap and T2 coverage target allow. Budget and "Yoruldum, bitir" only
  ever drop T2.
- **Red flags.** `red_flag: true` items must be `T0` or `T1`, never `multi_choice`, never in a
  `multi_select` group, never skippable. Each needs a `red_rules` entry pointing at a `red_scripts`
  text that says the staff have been told ("Görevliye haber verildi.", pack revision 13; before it, "Lütfen
  hemen görevliye haber verin").
- **Modules and triggers.** Items with `module:` are asked only after a trigger activates the module
  (for example, chest-pain details after "Göğsünüzde ağrı ... var mı?" = Evet).
- **Precedence.** `{before: a, after: b}` means `b` waits until `a` is answered or can no longer be
  asked. Cycles are rejected. Optional `unless_told: [c, …]` (yes/no items only; pack revision 10,
  F18) lifts the hold as soon as any listed item was told in the story or answered "yes": the universal
  bleeding screen waits behind a department's own red flags unless the story told bleeding (or, in
  ortopedi, an injury). A held item is still asked (P6).
- **Protected items.** `protected: [{id, items, when}]` (any pack; pack revision 12). While `when` holds on
  confirmed answers (a told value never protects, P2), the listed items count as required: the question
  budget, the time cap, fatigue and the adaptive stops never cut them (P8). An item still needs its own module
  open to be asked. Row ids are unique; the items must exist and be askable (not derived, not
  `doctor_completes`); a number in `when` is a signed value.
- **Staff notes.** `staff_note_tr` on a `red_rules` or `yellow_rules` entry is a Turkish staff-only line
  on the handoff when that rule fired (a RED rule's only on a RED). Never shown or spoken to the patient,
  never changes triage. Pack revision 16: a YELLOW note may hold `{yanitlar}`, filled on the handoff with the
  signed labels of the confirmed answers that made the rule fire (an option's text after a colon,
  "(bilinmiyor)" for an unknown; `triage.matched_items`).
- **Staff lines.** `staff_lines: [{id, when, line_tr, qualifier_label_tr?, qualifiers?: [{when, word_tr}]}]`
  (any pack; pack revision 18): a Turkish staff-only "Doktor dikkatine: <line_tr>" on the handoff while `when`
  holds on confirmed answers, with ", <qualifier_label_tr>: a, b" for the qualifiers that hold
  (`onvizit_protocols.staff_lines`). Never shown or spoken to the patient (no clip), never translated, never
  triage. Row ids are unique; a number in `when` is a signed value.
- **Relative's wording.** `text_proxy_tr` on an item (pack revision 19): the signed third-person wording of the
  same question for a relative who types for the patient ("Hastanın yaşı kaç?"), translated as `proxy` (clip key
  `item:<id>:proxy`). Same meaning, answers and rules. Not on a derived item. Pack revision 20 (sign-off item 7):
  shown and spoken in a relative's session for every item that has one (the API marks the story turn,
  `narrative_submitted.informant: proxy`; the engine picks the wording); the other questions keep the "siz"
  wording, and a "not understood" still gives the signed plain or clarify wording. The clip build and the
  manifest gate read `text_proxy_tr` like `text_tr`.
- **RED-core only items.** `red_core_anything_else` (pack revision 20, sign-off item 6): the open closing question
  of the RED core. An item named in `onvizit_protocols.red_core.RED_CORE_ONLY_ITEMS` is never asked, planned,
  filled from the story or shown as "not asked" outside the RED core; no rule reads it. The RED core asks it
  once, as its last question (`red_core_started.closing_item`), and the reply is stored and shown to staff word
  for word. Pack revision 21 (owner decision of 2026-12-19): it is always asked last and may be a seventh
  question after six slot questions (`red_core_started.closing_beyond_max`).
- **Derived items.** `derived_from: <item>` marks an item that is never asked: it is never active,
  eligible, planned or shown as "not asked", and is filled only from the values an answer to the source
  item states in the patient's own words (`onset_unit`/`onset_amount` from "6 gündür" on `onset`; the
  API reads them deterministically and records them with that answer as `answer_recorded.related`).
  Reply facts never fill it. A narrative fact fills it only together with its source item: when the
  pending story fact for the source item states the value in the same clause ("2 aydır"), that fact
  carries it, the end check shows it, and it is recorded with the source item's evidence only when the
  patient confirms that fact (never on reject, on edit, or when another story turn gives a different
  start). A new answer to the source item clears it (pack revision 7, A4a). It may not sit in a
  module or group, be a red flag, be activated by a trigger or appear in precedence.
- **Why it is asked.** `why_tr` (optional; `why` in the translations) is shown and spoken when the
  patient asks why a question is asked ("neden soruyorsunuz?"); without it the booth says its generic
  line. Same verbatim rules as the question (pack revision 7, C1).
- **Clarify templates.** Shown after the patient taps "Anlamadım". Same verbatim rules.
- **Predicates.** `all`, `any`, `not`, or `item` with one operator: `eq`, `ne`, `in` (string values,
  quoted: write `"yes"`, not bare `yes`), `contains` (multi-choice), `answered`, and the numeric
  `gte`/`gt`/`lte`/`lt`. Unknown items or option codes are compile errors.

## Translations (`i18n/<lang>/<pack>.yaml`)

Every pack has an English, Arabic and Russian translation for patients who do not speak Turkish. The
Turkish pack stays the source of truth: ids, option codes, rules and numbers come only from it, so
triage is identical in every language (a property test replays sessions in all four languages).

- **Drafts.** The translations were drafted by an AI and signed off in revision 5 (`draft: false`,
  `signoff: {by, role, at}`). A new or edited translation starts as `draft: true`, `signoff: null`. A language with any unsigned
  file is offered only with `ONVIZIT_ALLOW_UNREVIEWED_TRANSLATIONS=true`, which production refuses.
- **Freshness.** `source_sha256` is the hash of the Turkish pack the file translates. Any edit to the
  Turkish pack makes the translation stale; a stale or incomplete language is never offered and the
  API refuses to start if `ONVIZIT_BOOTH_LANGUAGES` lists it.
- **Rules.** Same as Turkish: B1 level, formal address (English polite form, Arabic plural `أنتم`
  forms, Russian `Вы`), at most one question mark per screen, no diagnosis or treatment wording, no
  digits (numbers are written as words). RED scripts and the RED triage text start with the fixed
  opening of the language (`RED_OPENING` in `onvizit_protocols.i18n`). Tests in
  `packages/protocols/tests/test_content_packs.py` check all of this.
- **Review and sign-off.** A native-speaking clinician reads the file against the Turkish pack, fixes
  it, then replaces the header comment and sets `draft: false` and
  `signoff: {by: "<clinician id>", role: "<speciality>", at: "<date>"}`.
  Never sign on someone's behalf. A file edited after sign-off needs a new sign-off.
- **Clips.** Each language has its own TTS clips; the clip key includes the language. A missing clip
  falls back to on-demand TTS.

## Numbers and sign-off

Every cap, weight and threshold is a signed value:

```yaml
time_cap_s: {value: 600, signoff: "TODO: requires clinical sign-off"}
```

That exact `signoff` string is the only TODO form allowed in the repository
(`scripts/ci/no_placeholders.sh`). When a physician signs a value, replace the string with a record:

```yaml
time_cap_s: {value: 600, signoff: {by: "<physician id>", role: "<speciality>", at: "2027-01-15"}}
```

`PackRegistry.unsigned_values()` lists every value still waiting for sign-off (pack, path, value);
the ops console shows that list. Only `min`/`max` input bounds and `dsl_version` may be plain numbers.

## Checking a change

```bash
cd packages/protocols
.venv/bin/pytest tests/test_content_packs.py tests/properties -q
```

Any edit changes the compiled pack hash (`registry.pack_hash(department)`), which is recorded with
every session and every signed document.
