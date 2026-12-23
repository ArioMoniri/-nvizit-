# Signed form maps

The field maps the booth writes the pre-visit row with (docs/contracts/onprem-v1.md, section 10). One
general map, used by every department, and at most one file per department
(docs/ops/department-form-maps.md). Only `.yaml` maps and this file belong here: a handed-over form is
never copied into the repository.

A map in this directory is `status: signed`; CI (`scripts/ci/check_field_map.py`) fails on a draft. A
changed map is a new `version` and a new entry below.

The next version of a map, while it awaits the owner, is kept under `content/forms-draft/` (never loaded).

## Sign-off record

Recorded by role only, as for the question packs (`content/packs/SIGNOFF.md`).

### `muayene.yaml`, version `muayene-1` (2026-12-19)

Clinician and pharmacist sign-off recorded by Vivax Teknoloji on the clinical owner's explicit instruction
(roles only, 2026-12-19: "I approve all clinical and pharma sittings"). Signed, as listed for the clinician
sitting:

- the general map as drafted (`muayene-draft-1`): which fields the booth fills, which it never fills, and
  from which signed pack item each filled field comes. The signed file differs from the draft in its
  version and status only; a test keeps the two equal (`packages/protocols/tests/test_signed_form_map.py`).
- the fall-risk rule: `281008_LS` takes only "Evet"; a negative is never written.
- the seven pain sites and the one pain type of the pack that have an option on the form; a site or type
  with no option goes to "Diğer" with the patient's words, and into the story text.
- the diagnosis block stays empty: the booth never writes a diagnosis row. ICD-10 and ICD-11 suggestions
  are kept under `_onvizit.icd_suggestions` and on the page, marked as suggestions.

Not signed here: the department extension kept as a test fixture
(`muayene_map.gogus_hastaliklari.draft.yaml`) is an example and stays a draft.

Changing anything above needs a new version and a new sign-off recorded here.

### `muayene.yaml`, version `muayene-2` (2026-12-22)

Signed by the clinical owner in the clinician role (roles only, owner decision 140), recorded by Vivax
Teknoloji: the rules F1 to F5 of docs/review/signoff-r31-forms.md, on top of `muayene-1`, as listed there:

- F1: the allergies, medicines, operations, smoking and alcohol as values of their own
  (`_onvizit.history`; the general form has no field for them) from the story's sentences of their items,
  the story keeping them; a department form's own field for a topic filled on import (rule `facts`).
- F2: "Diğer" (`999`) ticked whenever `4231_LM_D` holds words, and the body-map region table (RB-59).
- F3: `281008_LS` `1` for a listed problem, `2` Hayır for "Hiçbiri", empty for unknown, skipped or a
  contradiction (this replaces the muayene-1 rule "a negative is never written").
- F4: each answered follow-up question is the sentence "Ek soru: <question> <answer>." of `9900_TC`, under
  the heading of the fact it followed from.
- F5: on import, a general field takes the department page's own option values for the same labels.

Paediatrics: no smoking, alcohol or fall-risk question is asked of children (decision 140), so those values
stay empty for children. Rows written with `muayene-1` keep that version. Changing anything above needs a
new version and a new sign-off recorded here.
