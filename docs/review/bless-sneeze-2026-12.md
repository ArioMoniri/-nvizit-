# «Çok yaşayın!» on a sneeze: signed lines and how to apply them

**Status: all four lines signed by the owner, 2026-12-26 (Turkish approved the same day, English, Arabic and
Russian signed via ON-SITE, #271). Not yet applied: `content/phrases/` is unchanged on this branch.** Until the
steps below are done the booth's English, Arabic and Russian texts are empty
(`apps/patient-web/src/i18n/{en,ar,ru}.ts` `chat.phrases.bless_sneeze`) and Viva says nothing on a sneeze in those
languages. Feature: `docs/speech-adapters.md` › *Sneezes*.

## Lines

Phrase id: `bless_sneeze`.

| Language | Text | Status |
| --- | --- | --- |
| tr | Çok yaşayın! | signed, owner, 2026-12-26 |
| en | Bless you! | signed, owner, 2026-12-26 |
| ar | صحة! | signed, owner, 2026-12-26 (the neutral form, chosen over the draft «يرحمك الله!») |
| ru | Будьте здоровы! | signed, owner, 2026-12-26 |

Said over the open question, voice and caption, never part of the conversation or the visit record.

## To apply (C-MED)

The phrase files are signed as a set (`source_sha256` covers every Turkish id and text), so the id goes into all
four files in one change:

1. `content/phrases/ui_phrases_tr.yaml`: add `- id: bless_sneeze` with `text: "Çok yaşayın!"`.
2. `ui_phrases_en.yaml`, `ui_phrases_ar.yaml`, `ui_phrases_ru.yaml`: add the same id with the signed text above, then
   refresh each file's `source_sha256` (`packages/protocols` `phrases.py`).
3. `content/phrases/SIGNOFF.md`: a row for `bless_sneeze` in the four languages, citing the owner's sign-off of
   2026-12-26 (via ON-SITE, #271).
4. Fill the signed texts into `apps/patient-web/src/i18n/{en,ar,ru}.ts` (`chat.phrases.bless_sneeze`); the api's
   `GET /booth/phrases` then serves the same text.

The stored clips go to the cloud renderer's next batch, which needs step 1. Until a clip exists the booth says the
line with live speech.
