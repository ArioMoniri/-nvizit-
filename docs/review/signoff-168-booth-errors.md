# Booth errors: one calm screen, the reference code: signed, owner decisions 168 and 188

On this kit (claude/kit-hotfix-3b), which predates PR #363, the outcomes are routed in `stage/halt.ts` (`lookupRoute`, `startRoute`); the decision 162 line names below are those of the main branch.

Status: **SIGNED**: Turkish by owner decision 168, English, Arabic and Russian by owner decision 188 (both
2026-12-23).

The signed T.C. messages of decision 162 stay where the patient can act: number incomplete (`tc.short`),
number looks wrong (`tc.checksum`), no appointment found (`tc.notFound`), time ran out (`tc.expired`),
appointment no longer shown (`tc.gone`). Every failure the patient cannot fix shows one calm screen
(`stage/HaltScreen.tsx`, outcome set `HALT`): too many attempts (`rateLimited`), connection (`network`),
server (`server`, also anything unknown), start failure (`startFailed`), another department (`department`),
open on another screen (`elsewhere`), kiosk not available, 401 or 403 (`kiosk`). The screen has the title,
the line, one large "Başa dön" key (back to an empty number; the lookup ticket is deleted), a small
"Kod: {kod}" line with the reference code staff find in the admin panel ("Kiosk hataları"), and returns to
the start by itself after 30 s. No staff-call button; no code, count, HTTP status or English. Viva stays calm.
The decision 162 lines of those outcomes stay signed in the dictionaries but are no longer shown.

A completed pre-visit for the same appointment (`409 previsit_exists`) shows "Bu randevu için ön
görüşmeniz tamamlandı." in place of the signed `stage.onboarding.exists` question; its "Baştan başla" and
"Vazgeç" keys are unchanged.

## Signed lines (Turkish)

| Key | tr |
| --- | --- |
| `boothErrors.halt.title` | Şu anda devam edemiyoruz. |
| `boothErrors.halt.body` | Lütfen bir görevliye başvurun. |
| `boothErrors.halt.home` | Başa dön |
| `boothErrors.halt.code` | Kod: {kod} |
| `boothErrors.completed` | Bu randevu için ön görüşmeniz tamamlandı. |

Pinned in `apps/patient-web/tests/unit/podFlow.test.tsx` (sha256 of `[["halt.title", …], ["halt.body", …],
["halt.home", …], ["halt.code", …], ["completed", …]]`, the slot as `{kod}`):

| Language | sha256 |
| --- | --- |
| tr | `2ca5de679e47d79c1a104bef85e4907cac73372e982b1d9f8549b8b7116b9788` |

## en/ar/ru: signed, owner decision 188

Decision 188 (2026-12-23) signed the English, Arabic and Russian lines exactly as drafted, on the AI-draft
basis of decision 144 (Arabic in the formal plural, Russian with polite "Вы"). Each language now shows its
own lines (`SIGNED_168_LANGS` in `apps/patient-web/src/stage/halt.ts` holds all four), and a completed
pre-visit shows the completed line in every language, never the old "start again?" question.

| Key | en | ar | ru |
| --- | --- | --- | --- |
| `boothErrors.halt.title` | We cannot continue right now. | لا يمكننا المتابعة الآن. | Сейчас мы не можем продолжить. |
| `boothErrors.halt.body` | Please ask a staff member. | يُرجى مراجعة أحد الموظفين. | Пожалуйста, обратитесь к сотруднику. |
| `boothErrors.halt.home` | Back to the start | العودة إلى البداية | В начало |
| `boothErrors.halt.code` | Code: {kod} | الرمز: {kod} | Код: {kod} |
| `boothErrors.completed` | Your pre-visit for this appointment is complete. | اكتملت مقابلتكم المسبقة لهذا الموعد. | Ваша предварительная беседа по этой записи завершена. |

Pinned in `apps/patient-web/tests/unit/podFlow.test.tsx` (the same five-line sha256 as for Turkish):

| Language | sha256 |
| --- | --- |
| en | `6534ba5c2c18b3433a914162f174f8a0e7ed1d8a2745f675048829ed6ee1fb30` |
| ar | `1bf22de835ea0028cd834734e6ee075cf5bf6abb99b470787a39f889ed4cd0cc` |
| ru | `1a7a11e8797134184a30df666e8d7da1b31ba7d364e662b5eefd8a7d47ff685d` |
