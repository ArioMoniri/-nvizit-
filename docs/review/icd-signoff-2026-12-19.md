# ICD suggestion lane: owner approval (2026-12-19)

**Status: approved.** The owner answered on 2026-12-19, in the clinician and pharmacist roles: "I approve all
clinical and pharma sittings" (owner decision 68). Recorded by roles only: the clinician and the pharmacist. No
person's name is recorded on anyone's behalf, and no review beyond this approval is claimed.

What the approval covers for the ICD suggestion lane:

| # | Item | Where it is |
| --- | --- | --- |
| 1 | The four instruction files of the lane: three seats and the verify call | `services/inference/src/onvizit_inference/prompts/icd_seat_symptom.v1.md`, `icd_seat_stated.v1.md`, `icd_seat_conservative.v1.md`, `icd_verify.v1.md` |
| 2 | The fixed scope rule: a sign or symptom code rests on a complaint fact of this visit; any other code only on a condition the patient said they have, labelled as such; a diagnosis drawn from the complaint is out of scope; a denied symptom supports nothing | `services/inference/src/onvizit_inference/lanes/icd.py` (stage 5); `docs/contracts/onprem-v1.md`, section 11 |
| 3 | The expected and forbidden codes of the ICD test set | `evals/datasets/icd_tr.yaml` |
| 4 | The two ICD editions: ICD-11 MMS release 2026-01 with the Turkish titles WHO publishes, and the ICD-10 list the hospital system accepts, imported per installation | `knowledge/codes/who-icd11-mms-2026-01/`; `knowledge/codes/SOURCES.md` |
| 5 | The draft side list, after the seven categories an earlier review found wrongly marked were taken out of tier A (G81, H52, H81, I70, M06, M10, M80) | `knowledge/codes/side/side_relevant_icd10.tsv`; `knowledge/codes/side/NOTICE.md` |

What follows from it in the product: tier A of the side list is applied to an ICD-10 list imported from the
admin panel, with this approval as the review on record (`onvizit_protocols.icd_import.SIDE_REVIEW`).

What it does not cover, and what is not claimed:

- No category-by-category clinical review of the side list was done; tier B is not applied anywhere.
- The expected codes of the test set are those of the synthetic test tables. The seat titles of the set have
  to be checked against the real titles when an ICD-10 list is imported (`knowledge/codes/SOURCES.md`).
- The licences of the code lists are a separate matter (`knowledge/codes/SOURCES.md`): this approval is not a
  permission to ship an ICD-10 list or the WHO map.
- Every suggestion stays a suggestion the doctor confirms; nothing here is a diagnosis.

The files as they were when this was recorded (sha256):

| File | sha256 |
| --- | --- |
| `services/inference/src/onvizit_inference/prompts/icd_seat_symptom.v1.md` | `08d666e161c4419f5b5e483a6cdb05a1c2efb2f1391cdea4ac04476eb6105373` |
| `services/inference/src/onvizit_inference/prompts/icd_seat_stated.v1.md` | `e76747874db2af2767fe63d40a7097306af9660a8ce962708306acf89cd2e87d` |
| `services/inference/src/onvizit_inference/prompts/icd_seat_conservative.v1.md` | `85989c730eb80da13f221cefa13ff09cd43ee6b06c393608ee9283c0a7cc036b` |
| `services/inference/src/onvizit_inference/prompts/icd_verify.v1.md` | `bfcbb054bc58c5eed8e90c9c71737a93eda71f20a41630e50a47c6852f2e012a` |
| `evals/datasets/icd_tr.yaml` | `ab3246b9180c08ca86e658d1fbfe2664afca7474258313d55726610b7592466d` |
| `knowledge/codes/side/side_relevant_icd10.tsv` | `b1939da631db6198cbbd2801dacf1605ebc611115b14c99f81f7afcbc7427f89` |
| `knowledge/codes/who-icd11-mms-2026-01/icd11.list.tsv` | `ffafb7f37653448f4c61dbcd8fee5e96f78e5504acbd0af1d4678bf87b95a731` |

A change to one of the instruction files, to the scope rule or to the side list is a new item for the owner,
not an edit under this approval.
