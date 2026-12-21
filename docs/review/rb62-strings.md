# RB-62 notepad: new patient words to sign

Status: **NOT SIGNED.** Shown only with the presentation setting `notepad.new_words` (default off; the
settings registry gains the key when these are signed). With it off the notepad uses signed words
only: `stage.summary` (title, time left, "Sırada: …", "değiştirildi"), `collected` ("6/12
tamamlandı", the status words Tamamlandı, Kontrol edilecek, Şimdi soruluyor, Sırada, Atlandı) and
`collectedLive` ("Gerek kalmadı", "+N daha", …), and the patient's own words.

Source: `apps/patient-web/src/stage/notepadWords.ts`. Turkish in the formal "siz" form (neither line
addresses the patient directly; no verb in the second person).

| # | Key | Where | Turkish (to sign) | Arabic (draft, native review) | English (draft) | Russian (draft) |
|---|---|---|---|---|---|---|
| 1 | `gaps(n)` | Heading at the top of the notepad over the rows still missing in the sections reached so far (skipped, still to check), with their count | Eksik kalanlar (2) | ما زال ناقصًا (2) | Still missing (2) | Ещё не заполнено (2) |
| 2 | `toCome` | Heading over the sections still to come | Sıradaki bölümler | الأقسام التالية | Sections still to come | Следующие разделы |

Each row under heading 1 reads "<signed label> · Atlandı" or "<signed label> · Kontrol edilecek"
(signed words). Nothing else is new.

Sign: ______________________ Date: __________
