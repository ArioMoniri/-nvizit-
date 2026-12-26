# «Çok yaşayın!» on a sneeze: lines for sign-off (proposal only)

**Status: Turkish owner-approved 2026-12-26. English, Arabic and Russian are drafts, not signed. Nothing in
`content/phrases/` was changed.** Until they are signed the booth's English, Arabic and Russian texts are empty
(`apps/patient-web/src/i18n/{en,ar,ru}.ts` `chat.phrases.bless_sneeze`) and Viva says nothing on a sneeze in those
languages. Feature: `docs/speech-adapters.md` › *Sneezes*.

## Lines

| Language | Text | Status |
| --- | --- | --- |
| tr | Çok yaşayın! | owner-approved 2026-12-26 |
| en | Bless you! | draft |
| ar | يرحمك الله! (alternative: صحة!) | draft; primary per the owner's note |
| ru | Будьте здоровы! | draft |

Said over the open question, voice and caption, never part of the conversation or the visit record.

## To apply once signed

The phrase files are signed as a set (`source_sha256` covers every Turkish id and text), so the id goes into all
four files in one change, with the sign-off row in `content/phrases/SIGNOFF.md` written by the signer:

1. `content/phrases/ui_phrases_tr.yaml`: add `- id: bless_sneeze` with `text: "Çok yaşayın!"`.
2. `ui_phrases_en.yaml`, `ui_phrases_ar.yaml`, `ui_phrases_ru.yaml`: add the same id with the signed text, then
   refresh each file's `source_sha256` (`packages/protocols` `phrases.py`).
3. Fill the signed texts into `apps/patient-web/src/i18n/{en,ar,ru}.ts` (`chat.phrases.bless_sneeze`); the api's
   `GET /booth/phrases` then serves the same text.
4. The stored clip for the Turkish line goes to the cloud renderer's next batch (it needs step 1); until a clip
   exists the booth says it with live speech.
