# Signed form maps

The field maps the booth writes the pre-visit row with (docs/contracts/onprem-v1.md, section 10). One
general map, used by every department, and at most one file per department
(docs/ops/department-form-maps.md). Only `.yaml` maps and this file belong here: a handed-over form is
never copied into the repository.

A map in this directory is `status: signed`; CI (`scripts/ci/check_field_map.py`) fails on a draft. A
changed map is a new `version` and a new entry below.

Awaiting sign-off: `content/forms-draft/muayene.yaml`, version `muayene-2` (draft, never loaded by the booth;
docs/review/signoff-r31-forms.md). Signing it moves it here as `muayene.yaml`, `status: signed`, with an
entry below.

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
