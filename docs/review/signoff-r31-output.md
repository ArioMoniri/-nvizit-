# Sign-off draft: the query answer `onvizit.previsit/2` (round 31, output)

**Status: DRAFT, awaiting the owner (clinician role).** Nothing below is applied. The story `9900_TC` and the
template lines are signed wording: the query answer passes them on exactly as the row holds them. The changes
proposed here are owner drafts, each the exact text today and the text proposed; each needs the owner's
sign-off and then a pack or template revision of its own.

The answer itself (contract section 17.1, owner decision 139) is built from the row: the hospital's form blocks
unchanged, an identity block, a short `summary` for the doctor and the ICD suggestions. The committed example
`services/api/tests/fixtures/previsit_query_v2_example.json` is the owner's record of 2026-12-22 (made-up values)
passed through the real builder.

## Pending sign-off in the example (claude/form-fill, form map `muayene-2`)

The example shows these as they will be once `muayene-2` is signed (see `docs/review/signoff-r31-forms.md` on
that branch). A row written today with `muayene-1` does not have them.

| Field | Today (`muayene-1`) | In the example |
| --- | --- | --- |
| `ExaminationNoteForm.281008_LS` (Düşme riski var mı?) | `""` (only `1` Evet was ever written) | `"2"` (Hayır), from "Düşme riski olmadığını belirtiyor." |
| `ExaminationNoteForm.4231_LM` (Ağrı yeri) | `["7"]` with words in `4231_LM_D` | `["7", "999"]`: words in `4231_LM_D` tick Diğer |
| `summary.history` (allergies, medicines, surgeries, smoking, alcohol) | absent | the story's sentences of each topic, copied (`_onvizit.history` of the row) |
| `summary.missingFields` | Düşme riski var mı?, Muayene Notu | Muayene Notu (Fizik muayene) only |

## Wording drafts (exact old → new)

| # | Where | Old (signed) | Proposed | Why |
| --- | --- | --- | --- | --- |
| W1 | `story.py` third-person template `sex` | "Cinsiyet olarak {value} belirtiyor." | "Cinsiyeti (randevu kaydı): {value}." | The sex comes from the appointment service and is never asked (section 5.4); "belirtiyor" says the patient stated it. |
| W2 | `common.yaml` `lmp_days_ago` `label_tr` | "Son adet kanamasından bu yana" (reads "…bu yana: 9 hafta, 0 gün önce.") | "Son adet kanaması" (reads "Son adet kanaması: 9 hafta, 0 gün önce.") | "bu yana" and "önce" say the same thing twice. |
| W3 | `common.yaml` `alcohol_use` option `hic` `text_tr`, as it is written into the note | "Alkol kullanımı: Hiç kullanmıyorum." | "Alkol kullanmadığını belirtiyor." | A first-person option label inside the third-person note. Only the note sentence changes; the button the patient taps keeps "Hiç kullanmıyorum". |
| W4 | `common.yaml` `severity_worst` `label_tr` | "En kötü anındaki şiddet (sorulan)" | "En kötü anındaki şiddet" | "(sorulan)" is an internal mark; every line of the note was asked. |
| W5 | `common.yaml` `weight_kg` with the declared BMI (the BMI suffix of the declared block) | "Kilo (beyan): 62 kilogram (VKİ 22,8, beyan)." | "Kilo (beyan): 62 kilogram (VKİ 22,8)." | "beyan" twice in one sentence; the BMI is computed from the declared values. |
| W6 | `common.yaml` `family_history_detail` `label_tr` | "Ailedeki hastalık (ayrıntı): annemde şeker hastalığı." | "Ailedeki hastalık, hastanın sözleriyle: \"annemde şeker hastalığı\"." | The patient's own first-person words, marked as a quote. |
| W7 | `common.yaml` `allergy_more` with the "nothing more" reply | "Alerjiler: Başka alerjiler: Ek bilgim yok." | "Alerjiler: Başka alerjisi olmadığını belirtiyor." | The heading twice and a first-person reply in the note. |
| W8 | the group of negative pregnancy red flags | "Durmayan kanama olmadığını belirtiyor. Gebelikte şiddetli karın ağrısı olmadığını belirtiyor. Gebelikte su gelmesi olmadığını belirtiyor. …" (six sentences) | "Olmadığını belirttikleri: durmayan kanama, gebelikte şiddetli karın ağrısı, su gelmesi, şiddetli baş ağrısı ya da görme bozukluğu, mide üstünde ya da sağ üstte ağrı, yüzde, elde ya da ayakta ani şişlik." | The doctor reads one line instead of six; the same facts, the same words. |

## Found while running the example (not wording; for the owner to decide)

- **F-a** The must-know chips (`_onvizit.important`) file the reply to `allergy_more` ("Başka alerjiler: Ek bilgim
  yok.") as kind `medicine` ("İlaç"), most likely because the item sits in the `medications` section of
  `common.yaml`. In the answer it shows as `{"type": "İlaç", "label": "Başka alerjiler", "value": "Ek bilgim
  yok."}`. Proposed: `allergy_more` counts as an allergy, and a "nothing more" reply is not a chip.
- **F-b** `summary.triage` is a display priority (`KIRMIZI` a signed red rule held; `SARI` a blood thinner, an
  allergy, a pregnancy, a child's own answer, or a visit stopped before its end; `YEŞİL` otherwise). The owner
  decides whether an allergy alone should make a record `SARI`.
- **F-c** The answer keeps `important` entries whose value is only "Evet" next to the entry with the details
  ("Alerji: Evet" and "Alerjiler: penisilin …"). Proposed: leave out a yes-only chip when a chip of the same
  kind with the details follows it.
