# RB-62 notepad: new patient words to sign

Status: **NOT SIGNED.** Shown only with the presentation setting `notepad.new_words` (default off; the
settings registry gains the key when these are signed). With it off the notepad uses signed words
only: `stage.summary` (title, time left, "Sırada: …", "değiştirildi", "Yoruldum, burada bitirelim"),
`collected` ("6/12 tamamlandı", the status words Tamamlandı, Kontrol edilecek, Şimdi soruluyor, Sırada,
Atlandı), `collectedLive` ("Gerek kalmadı", "+N daha", …), the signed pack labels and section titles
in the session language, and the patient's own words.

Source: `apps/patient-web/src/stage/notepadWords.ts`. Turkish in the formal "siz" form: rows 3, 4, 5 and 6
address the patient with "siz" verb and possessive endings ("Verdiğiniz", "ekleyebilirsiniz",
"Anlattınız", "Çocuğunuz", "verdiğiniz"); rows 1 and 2 have no second-person verb. Arabic in the plural form of
address used across the signed Arabic text ("-كم"). Frames with the words on:
`notepad-loop/r3/*-6-words*.png` (phone and portrait kiosk, Turkish and Arabic, a parent answering for a
child).

| # | Key | Where | Turkish (to sign) | Arabic (draft, native review) | English (draft) | Russian (draft) | With the setting off |
|---|---|---|---|---|---|---|---|
| 1 | `gaps(n)` | Heading of the box under the section rows (shown in every mode since round 3) over the rows still missing in the sections reached so far (skipped, still to check), with their count; also the chip at the top of the page that goes to the box | Eksik kalanlar (2) | ما زال ناقصًا (2) | Still missing (2) | Ещё не заполнено (2) | The box stays, headed by the signed status words of what it holds and the count, "Atlandı · Kontrol edilecek (3)"; the chip shows the count alone |
| 2 | `toCome` | Heading over the parts of the sections still to come | Sıradaki bölümler | الأقسام التالية | Sections still to come | Следующие разделы | No heading |
| 3 | `answers` | The button under what scrolls that goes to the patient's answers (round 3: "label it as an action"), and the heading over them | Verdiğiniz yanıtlar | إجاباتكم | The answers you gave | Ваши ответы | The signed "Yanıtlarınız" (`finish.answersTitle`; its signed Arabic is "إجاباتك", singular, which a native reviewer may want in the plural "إجاباتكم" of row 3) |
| 4 | `skippedNext` | Under "Atlandı" on a skipped row: what happens next (every row can be filled in on the summary screen before signing) | Sonunda özetinizde ekleyebilirsiniz | يمكنكم إضافته في ملخصكم في النهاية | You can add it in your summary at the end | Вы сможете добавить это в сводке в конце | "Atlandı" alone |
| 5 | `toldCheck` | Tag on a row the patient told in the story, shown with their words, until the check of what was told | Anlattınız, birlikte kontrol edeceğiz | ذكرتم ذلك، وسنتحقق منه معكم | You told us this; we will check it together | Вы это рассказали, мы проверим это вместе | "Kontrol edilecek" (with the patient's words above it) |
| 6 | `proxy.child` / `proxy.other` | Under the title when someone answers for the patient: a parent for a child (`answerer` parent), or another person (`informant` proxy) | Çocuğunuz için verdiğiniz yanıtlar / Hasta adına verdiğiniz yanıtlar | إجاباتكم عن طفلكم / إجاباتكم نيابةً عن المريض | Your answers for your child / Your answers for the patient | Ваши ответы за ребёнка / Ваши ответы за пациента | No line (a paediatric visit's section titles are already the signed child pack's: "Çocuğunuzun şikâyeti", "شكوى طفلكم") |

Each row in box 1 reads "<signed label>" with the chip "Atlandı" or "Kontrol edilecek" (signed
words). Round 3 dropped the round-2 key `open` ("Eksik kaldı"): a section passed over now shows its
signed chips with counts ("Kontrol edilecek (2)", "Atlandı (1)"). Row 4 is true as written: the summary screen offers "Düzelt" on every row, a skipped one too,
before the patient signs. Nothing else is new.

Sign: ______________________ Date: __________
