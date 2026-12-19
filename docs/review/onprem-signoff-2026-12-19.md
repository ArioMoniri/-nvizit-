# On-prem rebuild sign-off (2026-12-19)

**Status: approved.** After seeing the items listed for the clinician sitting of the on-prem rebuild, the owner
answered on 2026-12-19: "I approve all clinical and pharma sittings" (owner decision 68). Recorded by roles only:
the clinician and the pharmacist, dated 2026-12-19. No person's name is recorded on anyone's behalf, and no review
beyond this approval is claimed.

This record covers two of the approved items. The ICD items of the same decision (the four prompts, the fixed
scope rule, the expected codes of the test set, the two editions and the side list) are recorded with the ICD
tables, not here.

| # | Item | What was approved | Where it is | Status marker |
| --- | --- | --- | --- | --- |
| 1 | Examination-form map | The neutral field map as drafted, with its three clinical choices as the map holds them: the fall-risk rule (the form's "Düşme riski var mı?" is written only as "Evet", from any of the four positive fall-risk answers; a negative is never written), the seven pain sites and the one pain type named in the sitting list | `packages/protocols/tests/fixtures/muayene_map.draft.yaml` | `status: draft` → `status: signed` |
| 2 | Grounding check, closed word lists | The three closed lists of the check that keeps model-written sentences of the doctor note and the patient story to what the patient confirmed: the who-and-when label words, the suffixes that change what a word means, and the equivalence "tek" ~ "bir" | `services/inference/src/onvizit_inference/lanes/grounding.py` (`_WHO_WHEN`, `_DERIVED`, `_SAME_WORD`) | A comment at each list; the digest below |

## What the approval does not change

- Item 1: the map's structure, its builder, its version id (`muayene-draft-1`) and its place in the repository
  are as they were. The map moves under `content/forms/` with the per-department maps (owner decision 61); the
  guard there accepts only a map marked `signed`.
- Item 2: no word was added to or removed from a list. The approval covers the lists as they stand.
- No lane is switched on by this record. Each model lane stays off until its evaluation passes on the pod.

## Digest of the approved word lists

SHA-256 over the three lists as compact JSON with sorted keys (`derived_suffixes`, `same_word`, `who_when`):

`8e8533f2959cb5e6505add7d23aa3efa7d2f81a7fed4fe86aad8a529cd5a5df4`

`services/inference/tests/test_grounding.py` fails when a list no longer matches this digest. Changing a list
means a new approval: this record and the digest change in the same commit.

## Tests

- `packages/protocols/tests/test_form_map.py`: the map loads and says it is signed; a draft copy under
  `content/forms/` is still refused by the guard.
- `services/inference/tests/test_grounding.py`: the three lists match the digest above.
