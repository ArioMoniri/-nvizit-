# Medicine and condition lexicons (draft)

**Status: draft, not signed, awaiting pharmacist and clinical review.** These files are data for the
booth's medicine and condition capture. They are not packs. Nothing under `content/packs/**` changes
with them, and they put no new question in front of the patient.

| File | What it holds | Version |
|---|---|---|
| `medicines_tr.yaml` | about 220 active ingredients common in Turkish primary and secondary care (Turkish spelling, a few international spellings as aliases), their class, the very common Turkish brand names that map to them, and the lay class words patients say instead of a name ("tansiyon hapı", "ağrı kesici") | `version` in the file |
| `conditions_tr.yaml` | about 50 common chronic conditions with lay Turkish words ("şeker" → diyabet, "tansiyon" → hipertansiyon, "sara" → epilepsi) | `version` in the file |

## Source

Assembled from general knowledge of Turkish primary and secondary care practice. It is **not**
taken from a licensed drug database (İTS, SGK, a pharmacopoeia). Brand names are listed only where
the author was confident they are real and sold in Türkiye; when in doubt a brand was left out. A
pharmacist must review every line before the status leaves `draft`. Missing names are expected:
an unknown name is never a problem for the patient, who is then asked to type it.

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
version: "0.1.0-draft"     # bump on every change
status: draft              # must stay "draft" until the pharmacist review is recorded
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
version: "0.1.0-draft"
status: draft
language: tr
conditions:
  - {code: diabetes, name: Diyabet, synonyms: [diyabet, şeker, şeker hastalığı]}
```

The loader (`onvizit_protocols.medicines.load_lexicons`) validates both files; the schema test is
`packages/protocols/tests/test_medicines.py`.
