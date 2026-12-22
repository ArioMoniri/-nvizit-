# RB-67 "What we heard": patient-facing words

Status: **SIGNED** (owner decision 127, 2026-12-21). Line 1 is the coordinator's revision of the draft, signed
as it stands. `voice.confirm_heard` is on at install (default `true`).

## What the booth does

In the stage view, a spoken reply is not sent on the end-of-speech pause or on "Bitirdim". The transcript is put
in the answer field with the keyboard open. The patient can send it as it is, correct it and send, or tap the
microphone to say it again (the field empties). What is sent is exactly the field's content, and that is the
text the text-only model reads (`docs/contracts/onprem-v1.md` section 8, "What we heard").

## Signed lines (Turkish, formal "siz")

| # | Key | tr (signed) | Where |
| --- | --- | --- | --- |
| 1 | `stage.heardCheck` | Söylediklerinizi böyle anladık. Doğruysa gönderin, değilse düzeltin. | the line above the field while it holds a transcript |
| 2 | `stage.heardSend` | Böyle gönderin | the send key's accessible name while the field holds a transcript |
| 3 | `stage.heardAgain` | Yeniden söyleyin | the microphone key's accessible name while the field holds a transcript |

Otherwise the field keeps its usual words (`stage.field` "Yanıtınız", `stage.send` "Gönder",
`stage.speakAnswer` "Sesle yanıtla").

## Translations (DRAFT, pending native review)

| # | en | ar | ru |
| --- | --- | --- | --- |
| 1 | This is what we understood. If it is right, send it; if not, correct it. | هذا ما فهمناه. إن كان صحيحًا فأرسلوه، وإلا فصحّحوه. | Вот как мы вас поняли. Если всё верно, отправьте; если нет, исправьте. |
| 2 | Send as it is | أرسلوه كما هو | Отправить так |
| 3 | Say it again | قولوه مرة أخرى | Сказать ещё раз |

They are marked `DRAFT — needs native review` in `apps/patient-web/src/i18n/{en,ar,ru}.ts`, as the repository
does for other unreviewed translations.

For a paediatric visit in which the child answers (`answerer = child`), the same lines are used; child-specific
forms were not asked for.

## Sign-off

- [x] Line 1 (decision 127, 2026-12-21)
- [x] Line 2 (decision 127, 2026-12-21)
- [x] Line 3 (decision 127, 2026-12-21)
- [x] `voice.confirm_heard` on at install (decision 127, 2026-12-21)
- [ ] en, ar, ru native review
