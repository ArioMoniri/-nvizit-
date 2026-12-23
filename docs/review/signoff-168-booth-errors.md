# Booth errors: one calm screen, the reference code: signed, owner decision 168

Status: **SIGNED for Turkish** (owner decision 168, 2026-12-23). English, Arabic and Russian are **drafts held
for the owner** (decision 168: "Turkish signed; en/ar/ru come back to the owner as drafts"); they are in the
dictionaries but never shown (`haltSigned`, `stage/tcErrors.ts`).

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

Pinned in `apps/patient-web/tests/unit/tcErrors.test.tsx` (sha256 of `[["halt.title", …], ["halt.body", …],
["halt.home", …], ["halt.code", …], ["completed", …]]`, the slot as `{kod}`):

| Language | sha256 |
| --- | --- |
| tr | `2ca5de679e47d79c1a104bef85e4907cac73372e982b1d9f8549b8b7116b9788` |

## Until the en/ar/ru drafts are signed

A patient in English, Arabic or Russian sees the calm screen in their own language with the signed decision 162
lines closest in meaning: the title `tc.kiosk.title` ("This screen is not available right now"), the line
`tc.kiosk.body` ("Please ask a staff member."), the key `tc.again` ("Enter the number again") and the code
alone. A completed pre-visit keeps the signed `stage.onboarding.exists` line. The drafts are listed for the
owner with this file's PR.
