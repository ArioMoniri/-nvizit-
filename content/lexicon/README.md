# Medicine and condition lexicons

**Status: signed (version 1.0.0).** The pharmacist signed off both files; the sign-off was recorded by
`Vivax Teknoloji` on the clinical owner's instruction on 2026-12-11 (`content/packs/SIGNOFF.md`,
revision 7). Each file carries the record as `signoff: {role, recorded_by, on_instruction_of, at,
revision}`. These files are data for the booth's medicine and condition capture. They are not packs.
Nothing under `content/packs/**` changes with them, and they put no new question in front of the
patient. The sign-off changes no matching: the same text reads the same entries as before.

| File | What it holds | Version |
|---|---|---|
| `medicines_tr.yaml` | about 220 active ingredients common in Turkish primary and secondary care (Turkish spelling, a few international spellings as aliases), their class, the very common Turkish brand names that map to them, and the lay class words patients say instead of a name ("tansiyon hapı", "ağrı kesici") | `version` in the file |
| `conditions_tr.yaml` | about 50 common chronic conditions with lay Turkish words ("şeker" → diyabet, "tansiyon" → hipertansiyon, "sara" → epilepsi) | `version` in the file |

## Source

Assembled from general knowledge of Turkish primary and secondary care practice. It is **not**
taken from a licensed drug database (İTS, SGK, a pharmacopoeia). Brand names are listed only where
the author was confident they are real and sold in Türkiye; when in doubt a brand was left out. The
pharmacist's sign-off (revision 7) took both files out of `draft`. Missing names are expected: an
unknown name is never a problem for the patient, who is then asked to type it.

## Changing a signed lexicon

Any change (a name, an alias, a brand, a class word) bumps `version`, sets `status: draft` and removes
the `signoff` record until the pharmacist signs the new version; record that sign-off in
`content/packs/SIGNOFF.md`. The loader refuses `status: signed` without a `signoff` record and a
`signoff` record on a draft. Never add a signature on someone's behalf.

## What they are for

- `onvizit_protocols.medicines.parse_medicines` and `parse_conditions` read the patient's list
  answer (`medicine_list`, `allergy_list`, `chronic_illness_list`) into entries: what was said, the
  lexicon name and ingredient, the dose, unit and frequency the patient stated, and how the name
  matched (`exact`, `fuzzy`, `unknown`) with a score.
- The booth shows each entry as a chip. A fuzzy or unknown name is never stored silently: the
  patient confirms it, corrects it (typing, with lexicon spellings to tap) or says they do not know.

## What they never do

- Never suggest a drug or a dose, never judge a dose (a "1000 mg" is kept as said, however large).
- Never fill an item, change triage or reach the signed document: the confirmed answer text stays in
  the pack's free-text item; the structured entries are for staff only.
- Never logged: drug names, doses and patient text stay out of logs and metrics (counts and reasons
  only).

## Replay (P15)

The lexicon `version` and every entry's match result are recorded in the `answer_recorded` event
(the names themselves are in the vault, referenced from the event). A replay reads them back and
never re-matches against a newer lexicon.

## Format

```yaml
schema: onvizit.lexicon.medicines/1
lexicon: medicines_tr
version: "1.0.0"           # bump on every change
status: signed             # "draft" until the pharmacist's sign-off is recorded
signoff: {role: "pharmacist", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}
language: tr
classes: [antihypertensive, ...]
class_hints:               # lay words instead of a name; cue: true needs "ilaç/hap/iğne" after it
  - {phrase: "tansiyon", class: antihypertensive, cue: true}
ingredients:
  - {name: metformin, class: antidiabetic, aliases: [], brands: [Glifor, Glucophage, Matofin]}
```

```yaml
schema: onvizit.lexicon.conditions/1
lexicon: conditions_tr
version: "1.0.0"
status: signed
signoff: {role: "pharmacist", recorded_by: "Vivax Teknoloji", on_instruction_of: "clinical owner", at: "2026-12-11", revision: 7}
language: tr
conditions:
  - {code: diabetes, name: Diyabet, synonyms: [diyabet, şeker, şeker hastalığı]}
```

The loader (`onvizit_protocols.medicines.load_lexicons`) validates both files; the schema test is
`packages/protocols/tests/test_medicines.py`.

## Medicine clarification checks (`medicine_checks_tr.yaml`)

**Status: draft (version 1.0.0)** until the pharmacist's sign-off is recorded. Behind
`ONVIZIT_MED_CLARIFY`. Small, deterministic data for `onvizit_protocols.medicine_clarify`:

| Key | What it holds |
|---|---|
| `indications` | the fixed "Ne için kullanıyorsunuz?" answer codes (tansiyon, şeker, ...) and the classes each fits |
| `prescribers` | the fixed prescribing-department codes and the classes each usually prescribes |
| `forms`, `ingredient_forms` | the usual form (oral, injection, inhaler, liquid) of a class or an ingredient |
| `max_times_per_day` | a class taken at most N times a day (statin: 1) |
| `allergy_groups` | a drug allergy group (penicillin, NSAID) and the ingredients or classes in it |
| `condition_checks` | a class against a told chronic condition (NSAID with gastritis/ulcer, kidney disease, heart failure) |

Uses: a pick the patient's answers do not fit (use, department, times a day, form) is never confirmed;
the medicine is re-offered or stored unconfirmed with a staff note ("... uyuşmuyor — doğrulayınız").
The allergy and condition rules give staff-only "Doktor dikkatine" lines in the handoff: never shown to
the patient, never used in triage, no advice. A broader interaction engine is out of scope. The loader
(`medicine_clarify.load_checks`) refuses a class, ingredient or condition the lexicons do not have, any
change to the fixed code lists, and the same status/signoff mismatch as the lexicons; the tests are
`packages/protocols/tests/test_medicine_clarify.py`.
