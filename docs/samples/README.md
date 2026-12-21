# Sample pre-visit output: Kadın Hastalıkları ve Doğum

A made-up patient ("Deneme Hasta", 29, 9 weeks pregnant, lower abdominal cramps and light spotting),
built with the product's own builder (`onvizit_api.previsit_output.build`), the signed `kadin_dogum`
pack and the signed form map `muayene-1`. It passes `previsit.problems` like a real visit does. No real
person, no real data.

| File | What it is |
| --- | --- |
| `onvizit-sample-kadin-dogum.json` | `content_json` of the pre-visit row: what the EHR filler reads |
| `onvizit-sample-kadin-dogum.html` | `previsit_record.html`: the doctor's hover card in the agenda, rendered from that JSON (carries its sha256) |
| `onvizit-sample-kadin-dogum.png` | Screenshot of the card at hover size (400 px wide, 2x) |
| `onvizit-sample-kadin-dogum.story.txt` | The patient's own story as read back and approved at the booth |

Rebuild (from a checkout of main, after `uv sync --all-packages`):
`uv run python scripts/ops/sample/make_sample.py . docs/samples` (only `_onvizit.note.run_id` and the hash change).

## JSON structure

```
schema                      "onvizit.previsit/1"
form_map_version            "muayene-1"
frmnewcomplaint             Yakınma / Öykü: complaint (patient's words), onset count/unit/date, 9900_TC story
ExaminationNoteForm         Muayene: pain yes/score/frequency/sites/qualities, diabetes, obstetric
                            (gravida, parite, abortus, D/C, ektopik, yaşayan, SAT); doctor's fields left ""
other                       Form dışı: momBlood, dadBlood (coded)
diagnosisPopup_TaniEkle     ICD version and the form's diagnosis rows (the doctor adds them)
_onvizit                    Önvizit's own block, never written into the EHR form:
  patient_questions         "Hastanın doktora soruları" (side questions + closing answer), first in the block
  red                       {value, at, sources[{rule_id, label_tr}]}: mirrors the row's red column
  icd_suggestions           ICD-10 + ICD-11 suggestions (status, tables, council, items): never a diagnosis
  unfilled_required         required form fields the doctor completes
  sources                   per form field: which booth item filled it and how (answered, told_confirmed, ...)
  followups                 follow-up questions asked, their answers, the facts they followed from
  side_replies              side questions and the booth's reply (guidance to the doctor, no medical advice)
  unanswered                skipped / not asked items
  unconfirmed_told          told in the story, not confirmed
  narrative_verbatim, respondent, approval{story_approved, approved_at, story_sha256},
  used_previous_context, written_at, pack{department, hash}, language, important[], filler{}, note{mode}
```

The card (owner decisions 115 and 119) leads with why the patient came today and what is red: the
chief complaint in the patient's words with its onset ("Başvuru nedeni"), then the red alert as a banner
across the window; then "Hastanın doktora soruları" (decision 106, the first two) and one chip per
must-know kind (blood thinner, allergy, pregnancy, child-reported), and the time it was written; no
identity line (decision 118: the appointment service's details are in the EHR). The sample session is
in Turkish; in a session in another language each question shows its Turkish machine translation, the
patient's own words small below it and "makine çevirisi" (or "Türkçe çevirisi yok" without one;
decision 118). Everything else (form parts, owed / told / unanswered lists, ICD suggestions, story, the
red-flag answers and medicines of `important`, `followups`, `side_replies`) is in the JSON and in the
admin panel's record view.
