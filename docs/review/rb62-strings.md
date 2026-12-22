# RB-62 notepad: new patient words to sign

Status: **NOT SIGNED.** Shown only with the presentation setting `notepad.new_words` (default off; the
settings registry gains the key when these are signed). With it off the notepad uses signed words
only: `stage.summary` (title, time left, "Sırada: …", "değiştirildi", "Yoruldum, burada bitirelim"),
`collected` ("6/12 tamamlandı", the status words Tamamlandı, Kontrol edilecek, Şimdi soruluyor, Sırada,
Atlandı), `collectedLive` ("Gerek kalmadı", "+N daha", …), the signed pack labels and section titles
in the session language, and the patient's own words.

Source: `apps/patient-web/src/stage/notepadWords.ts`. Turkish in the formal "siz" form: rows 4, 5 and 6
address the patient with "siz" verb and possessive endings ("ekleyebilirsiniz", "Anlattınız",
"Çocuğunuz", "verdiğiniz"). Arabic in the plural form of address used across the signed Arabic text
("-كم").

Round 5 (the page re-skinned to the earlier summary sheet's design, owner feedback "similar to the one
available before"): rows 1 to 3 (`gaps(n)` "Eksik kalanlar (2)", `toCome` "Sıradaki bölümler", `answers`
"Verdiğiniz yanıtlar") and the round-4 draft `again` ("Tekrar sorulacak") are no longer used and were
removed: the page has no missing box, no heading over the sections to come and no answers button. What is
missing is named in its own section in the signed status words ("Atlandı", "Kontrol edilecek"), what comes
next is the signed "Sırada: …", and the way on is a round arrow named with the signed "Devam". No new
word was added in round 5. Frames with the words on:
`notepad-loop/v4/*-6-words*.png` (phone and portrait kiosk, Turkish and Arabic, a parent answering for a
child).

| # | Key | Where | Turkish (to sign) | Arabic (draft, native review) | English (draft) | Russian (draft) | With the setting off |
|---|---|---|---|---|---|---|---|
| 4 | `skippedNext` | Under "Atlandı" on a skipped row: what happens next (every row can be filled in on the summary screen before signing) | Sonunda özetinizde ekleyebilirsiniz | يمكنكم إضافته في ملخصكم في النهاية | You can add it in your summary at the end | Вы сможете добавить это в сводке в конце | "Atlandı" alone |
| 5 | `toldCheck` | Tag on a row the patient told in the story, shown with their words, until the check of what was told | Anlattınız, birlikte kontrol edeceğiz | ذكرتم ذلك، وسنتحقق منه معكم | You told us this; we will check it together | Вы это рассказали, мы проверим это вместе | "Kontrol edilecek" (with the patient's words above it) |
| 6 | `proxy.child` / `proxy.other` | Under the title when someone answers for the patient: a parent for a child (`answerer` parent), or another person (`informant` proxy) | Çocuğunuz için verdiğiniz yanıtlar / Hasta adına verdiğiniz yanıtlar | إجاباتكم عن طفلكم / إجاباتكم نيابةً عن المريض | Your answers for your child / Your answers for the patient | Ваши ответы за ребёнка / Ваши ответы за пациента | No line (a paediatric visit's section titles are already the signed child pack's: "Çocuğunuzun şikâyeti", "شكوى طفلكم") |

Round 3 dropped the round-2 key `open` ("Eksik kaldı"). Row 4 is true as written: the summary screen offers "Düzelt" on every row, a skipped one too,
before the patient signs. Nothing else is new.

Sign: ______________________ Date: __________
