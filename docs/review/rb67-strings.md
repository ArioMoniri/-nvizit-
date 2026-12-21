# RB-67 "What we heard": patient-facing words for sign-off

Status: **UNSIGNED**. The setting `voice.confirm_heard` stays `false` (the default) until the owner signs the
lines below. Nothing here is in the booth's catalogue (`apps/patient-web/src/i18n`) yet.

## What the booth does with the setting on

In the stage view, a spoken reply is not sent on the end-of-speech pause or on "Bitirdim". The transcript is put
in the answer field with the keyboard open. The patient can send it as it is, correct it and send, or tap the
microphone to say it again (the field empties). What is sent is exactly the field's content, and that is the
text the text-only model reads (`docs/contracts/onprem-v1.md` section 8, "What we heard").

## Words it uses today (already in the catalogue, no new text)

| Key | tr | en | Where |
| --- | --- | --- | --- |
| `stage.heard` | Söyledikleriniz | What you said | the quiet line above the field |
| `stage.field` | Yanıtınız | Your answer | the field's accessible name |
| `stage.send` | Gönder | Send | the send key |
| `stage.speakAnswer` | Sesle yanıtla | Answer by voice | the microphone key (say it again) |

## Proposed lines (unsigned; formal "siz"; for the owner to accept, change or refuse)

Turkish drafts are a starting point only. They have not been reviewed and must not ship as they stand.

| # | Meaning (en) | tr draft (UNSIGNED) | Where |
| --- | --- | --- | --- |
| 1 | What we heard. If it is right, send it; if not, correct it. | Sizi böyle duyduk. Doğruysa gönderin, değilse düzeltin. | the line above the field, in place of `stage.heard` |
| 2 | Send as it is | Böyle gönderin | the send key's accessible name while the field holds a transcript |
| 3 | Say it again | Yeniden söyleyin | the microphone key's accessible name while the field holds a transcript |

For a paediatric visit in which the patient answers (`answerer = child`), the same lines would need the child
wording's own forms; none is proposed here.

Arabic and Russian follow once the Turkish is signed, through the usual translation review.

## Sign-off

- [ ] Line 1
- [ ] Line 2
- [ ] Line 3
- [ ] `voice.confirm_heard` may be switched on in the admin panel (Settings › Voice)
