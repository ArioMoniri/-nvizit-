# Clinical sign-off: booth UI phrases

The booth phrases signed before 2026-12-12 (and `told_confirm`, pack revision 10) are recorded in
`content/packs/SIGNOFF.md` ("Lexicons, decision tables and UI phrases" and the revision table). Phrase
sign-offs made outside a pack revision are recorded here.

| Field | Value |
| --- | --- |
| Scope | `ui_phrases_tr.yaml` texts and their English, Arabic and Russian translations, by phrase id |
| Record | This table; each translation file is `draft: false` with `signoff: {by, role, at}` and the `source_sha256` of the Turkish phrases |

Never add a signature on someone's behalf: a row is added only on the clinical owner's instruction.

## Revisions

| Date | Phrases | Change | Approved by |
| --- | --- | --- | --- |
| 2026-12-12 | `correction_ack`, `correction_noted` (template), `correction_skip`, `correction_still_ask` | Sign-off of the correction-of-premise phrases (live booth, intent `premise_denied`) in Turkish, English, Arabic and Russian, as worded below; `review: pending` removed from the translations and from the template. In Turkish the three phrases spoken as clips keep `review: pending` (as every other signed UI phrase does) until their clips are rendered, so the clip gate (`verify_manifest.py`) waits for them. `correction_noted` is a template (`{said}` takes only signed item labels), spoken by on-demand TTS and never pre-rendered | `Vivax Teknoloji` (clinical sign-off, organisation), 2026-12-12, on the clinical owner's instruction |

### 2026-12-12 wording

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `correction_ack` | Haklısınız, kusura bakmayın. | You are right, I am sorry. | معك حق، أعتذر. | Вы правы, извините. |
| `correction_noted` | {said} olarak not aldım. | I have noted {said}. | سجّلت: {said}. | Записано: {said}. |
| `correction_skip` | Bu soruyu geçiyorum. | I will skip this question. | سأتجاوز هذا السؤال. | Пропускаю этот вопрос. |
| `correction_still_ask` | Yine de güvenliğiniz için bu soruyu yanıtlamanızı rica ediyorum. | Still, for your safety, please answer this question. | ومع ذلك، أرجو أن تجيب عن هذا السؤال حفاظًا على سلامتك. | И всё же ради Вашей безопасности прошу ответить на этот вопрос. |

Clips to render (next batch): the three non-template phrases in all four languages (12 clips);
`correction_noted` is never pre-rendered.
