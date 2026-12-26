# Draft for sign-off: story-brief templates for the 12-24 demo review (v1.0.1)

**Status: DRAFT, NOT SIGNED.** Nothing here is in `content/phrases/SIGNOFF.md`. The rows are added there
only on the clinical owner's instruction, after C-MED's review. Until then `test_every_template_is_signed_verbatim`
fails on this branch (`claude/v101-report-wording`), and the train takes part A (`claude/v101-report-text`) only.

Source: the review of the owner's 2026-12-24 test visits (fake patients; `kit/demo-1224/REPORT.md`, local only),
items 23 and 24.

## 1. Age and sex from the appointment (`from_appointment`)

The booth never asks age or sex: the appointment gives them (engine answer source `appointment`). The report
said "Hasta 61 yaşında. Cinsiyet olarak erkek belirtiyor.", as if the patient had stated them. Now they read as
one sentence, said at the first of them, only for answers whose source is the appointment. An age the patient
told ("4 yaşında") keeps the signed "Hasta {value} yaşında."; "Belirtmek istemiyorum" keeps `sex_declined`.

`{value}` is the age and/or the sex option's signed text in the booth language, lower case, joined by ", "
(Arabic "، "). Turkish: the pack's signed unit, "61 yaş, erkek". English, Arabic and Russian say the age without a
plural form: "age 61" / "العمر 61" / "возраст 61" (new words, part of this sign-off): "age 61, male",
"العمر 61، ذكر", "возраст 61, мужской".

| voice | tr | en | ar | ru |
|---|---|---|---|---|
| patient | Randevu bilginize göre: {value}. | From your appointment: {value}. | حسب بيانات موعدكم: {value}. | По данным Вашей записи: {value}. |
| patient (child packs) | Randevu bilgisine göre çocuğunuz: {value}. | From the appointment, your child: {value}. | حسب بيانات الموعد، طفلكم: {value}. | По данным записи, ребёнок: {value}. |
| staff | Randevu bilgisine göre: {value}. | From the appointment: {value}. | | |
| staff (child packs) | Randevu bilgisine göre çocuk: {value}. | From the appointment, the child: {value}. | | |

## 2. The verbal severity (`severity_verbal`)

The 0-10 answer "Bilmiyorum" is followed by the verbal question (Az / Orta / Çok). The report read it with the
pack's label: "Şikâyetin şiddeti (sözle): Orta". "(sözle)" is an internal label. Now: `{value}` is the option's
signed text in lower case ("az", "orta", "çok").

| voice | tr | en | ar | ru |
|---|---|---|---|---|
| patient | Şikâyetinizin şiddetini sözle şöyle anlattınız: {value}. | In words, you described the severity as: {value}. | وصفتم شدة الشكوى بالكلمات: {value}. | Словами Вы описали силу жалобы так: {value}. |
| patient (child packs) | Çocuğunuzun şikâyetinin şiddetini sözle şöyle anlattınız: {value}. | In words, you described the severity of your child's complaint as: {value}. | وصفتم شدة شكوى طفلكم بالكلمات: {value}. | Словами Вы описали силу жалобы ребёнка так: {value}. |
| staff | Şikâyetinin şiddetini sözle şöyle anlatıyor: {value}. | In words, the patient describes the severity as: {value}. | | |

("tanımlıyor" was avoided: it holds "tanı", which the template check reads as a diagnosis word.)

C-MED medical review (2026-12-26): from_appointment OK in all voices; severity_verbal Turkish OK; English changed to
"described the severity" (the Turkish says şiddet, not how much it bothers); Russian «силу жалобы» works,
«выраженность жалобы» may read more naturally (native review); Arabic OK pending native review.

English, Arabic and Russian were drafted by an AI, on the basis of decision 144 ("AI translation, to be reviewed by a
native speaker"), as before.

## Already in part A (no new wording)

- `severity_worst` ("En kötü anındaki şiddet (sorulan)") reads with the signed `severity_peak` sentence.
- The appointment's age and sex and the onset are template-only in the note and story lanes.
