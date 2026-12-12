# Clinical sign-off: booth UI phrases

The booth phrases signed before 2026-12-12 (and `told_confirm`, pack revision 10) are recorded in
`content/packs/SIGNOFF.md` ("Lexicons, decision tables and UI phrases" and the revision table). Phrase
sign-offs made outside a pack revision are recorded here.

| Field | Value |
| --- | --- |
| Scope | `ui_phrases_tr.yaml` texts and their English, Arabic and Russian translations, by phrase id; the story-brief templates of `onvizit_protocols.story` (patient-facing text kept in code, not in a pack) |
| Record | This table; each translation file is `draft: false` with `signoff: {by, role, at}` and the `source_sha256` of the Turkish phrases |

Never add a signature on someone's behalf: a row is added only on the clinical owner's instruction.

## Revisions

| Date | Phrases | Change | Approved by |
| --- | --- | --- | --- |
| 2026-12-12 | `correction_ack`, `correction_noted` (template), `correction_skip`, `correction_still_ask` | Sign-off of the correction-of-premise phrases (live booth, intent `premise_denied`) in Turkish, English, Arabic and Russian, as worded below; `review: pending` removed from the translations and from the template. In Turkish the three phrases spoken as clips keep `review: pending` (as every other signed UI phrase does) until their clips are rendered, so the clip gate (`verify_manifest.py`) waits for them. `correction_noted` is a template (`{said}` takes only signed item labels), spoken by on-demand TTS and never pre-rendered | `Vivax Teknoloji` (clinical sign-off, organisation), 2026-12-12, on the clinical owner's instruction |
| 2026-12-12 | Story brief templates (`onvizit_protocols.story`: `TEMPLATES`, `CHILD_TEMPLATES`) | Sign-off of the story-brief sentence templates (the read-back written as an anamnez) in Turkish, English, Arabic and Russian (patient voice, child-pack overrides) and of the Turkish staff voice, as worded in "Story brief templates" below. The owner answered "Sign as before" for these templates | Clinician (clinical sign-off); recorded by `Vivax Teknoloji` (organisation), 2026-12-12, on the clinical owner's instruction |

### 2026-12-12 wording

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `correction_ack` | Haklısınız, kusura bakmayın. | You are right, I am sorry. | معك حق، أعتذر. | Вы правы, извините. |
| `correction_noted` | {said} olarak not aldım. | I have noted {said}. | سجّلت: {said}. | Записано: {said}. |
| `correction_skip` | Bu soruyu geçiyorum. | I will skip this question. | سأتجاوز هذا السؤال. | Пропускаю этот вопрос. |
| `correction_still_ask` | Yine de güvenliğiniz için bu soruyu yanıtlamanızı rica ediyorum. | Still, for your safety, please answer this question. | ومع ذلك، أرجو أن تجيب عن هذا السؤال حفاظًا على سلامتك. | И всё же ради Вашей безопасности прошу ответить на этот вопрос. |

Clips to render (next batch): the three non-template phrases in all four languages (12 clips);
`correction_noted` is never pre-rendered.

## Story brief templates (2026-12-12)

Signed by the clinician; recorded by Vivax Teknoloji on the clinical owner's instruction (roles only), 2026-12-12.
The owner answered "Sign as before" for these templates: the English, Arabic and Russian texts were drafted by
an AI and are signed on the owner's instruction, as in pack revisions 5 and 7–10; review by a native speaker is
welcome. No pack, pack hash, triage rule, red flag or number changed.

What is signed: the read-back (`readback_text_tr`, what the patient reads, hears through "Dinle" and signs) is
built only from these sentences, filled with the patient's confirmed answers in signed pack (or pack
translation) text and the patient's own words (`{value}`: an answer; `{label}`: the signed item label; `{max}`:
the scale's signed maximum). No model writes any of it, and the same answers give the same text and document
hash. Rules kept: only confirmed answers are stated (P2); a negative is stated only for a question asked and
answered "no", grouped in one sentence (P9); a skipped or unasked item is never stated; told facts never reach
the patient's brief and are read only in the staff voice, last, marked "doğrulanmadı"; no template names a
diagnosis or a differential; the spoken form spells out every number (P12, `to_spoken`). Order: complaint,
accompanying symptoms, pertinent negatives (then "bilmiyorum" answers), past history, medicines, allergies,
family history, social history, other. Any item no template covers reads `fact` ("<label>: <value>.").

#### Patient voice (second person; what the patient reads, hears and signs)

| key | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `complaint` | Şikâyetinizi kendi sözlerinizle şöyle anlattınız: {value}. | In your own words, you described your complaint like this: {value}. | وصفتم شكواكم بكلماتكم هكذا: {value}. | Своими словами Вы описали жалобу так: {value}. |
| `onset` | Şikâyetiniz {value} başladı. | It started {value}. | بدأت الشكوى {value}. | Жалоба появилась {value}. |
| `severity` | Şikâyetinizin şiddetini {max} üzerinden {value} olarak verdiniz. | You rated how much it bothers you as {value} out of {max}. | قيّمتم شدة الشكوى بـ {value} من {max}. | Вы оценили выраженность жалобы на {value} из {max}. |
| `severity_peak` | En kötü anında şiddetini {max} üzerinden {value} olarak verdiniz. | At its worst, you rated it {value} out of {max}. | وفي أسوأ حالاتها قيّمتموها بـ {value} من {max}. | В худший момент Вы оценили её на {value} из {max}. |
| `pain_score` | Ağrınızı {max} üzerinden {value} olarak puanladınız. | You scored your pain {value} out of {max}. | قيّمتم ألمكم بـ {value} من {max}. | Вы оценили боль на {value} из {max}. |
| `pain_now` | Şu anda ağrınız var. | You have pain right now. | لديكم ألم الآن. | Сейчас у Вас есть боль. |
| `pain_sites` | Ağrının yeri olarak şunları gösterdiniz: {value}. | You showed where the pain is: {value}. | أشرتم إلى مكان الألم: {value}. | Вы показали, где болит: {value}. |
| `pain_qualities` | Ağrınızı şöyle tarif ettiniz: {value}. | You described your pain like this: {value}. | وصفتم ألمكم هكذا: {value}. | Вы описали боль так: {value}. |
| `pain_frequency` | Ağrınız {value}. | How often the pain comes: {value}. | عن تكرار الألم: {value}. | Как часто бывает боль: {value}. |
| `medicines` | Düzenli olarak şu ilaçları kullanıyorsunuz: {value}. | You take these medicines regularly: {value}. | تستخدمون هذه الأدوية بانتظام: {value}. | Вы регулярно принимаете эти лекарства: {value}. |
| `allergies` | Şunlara alerjiniz olduğunu söylediniz: {value}. | You said you are allergic to: {value}. | ذكرتم أن لديكم حساسية من: {value}. | Вы сказали, что у Вас аллергия на: {value}. |
| `chronic_list` | Uzun süreli hastalık olarak şunları belirttiniz: {value}. | You listed these long-term conditions: {value}. | ذكرتم هذه الحالات المزمنة: {value}. | Вы назвали эти хронические заболевания: {value}. |
| `surgery_list` | Daha önce şu ameliyatları geçirdiğinizi belirttiniz: {value}. | You said you have had these operations: {value}. | ذكرتم أنكم أجريتم هذه العمليات: {value}. | Вы сказали, что перенесли эти операции: {value}. |
| `family` | Ailenizde şunlar olduğunu belirttiniz: {value}. | You said your family has had: {value}. | ذكرتم أن في عائلتكم: {value}. | Вы сказали, что в семье были: {value}. |
| `age` | {value} yaşındasınız. | You are {value} years old. | عمركم {value} سنة. | Ваш возраст: {value}. |
| `antipyretic_yes` | Ateş düşürücü verdiğinizi belirttiniz. | You said a fever reducer was given. | ذكرتم أنه أُعطي خافض للحرارة. | Вы сказали, что жаропонижающее давали. |
| `antipyretic_no` | Ateş düşürücü vermediğinizi belirttiniz. | You said no fever reducer was given. | ذكرتم أنه لم يُعطَ خافض للحرارة. | Вы сказали, что жаропонижающее не давали. |
| `contraception_yes` | Hormonlu doğum kontrolü kullandığınızı belirttiniz. | You said you use hormonal contraception. | ذكرتم أنكم تستخدمون وسيلة منع حمل هرمونية. | Вы сказали, что используете гормональную контрацепцию. |
| `contraception_no` | Hormonlu doğum kontrolü kullanmadığınızı belirttiniz. | You said you do not use hormonal contraception. | ذكرتم أنكم لا تستخدمون وسيلة منع حمل هرمونية. | Вы сказали, что не используете гормональную контрацепцию. |
| `chemo_yes` | Son bir ayda kemoterapi aldığınızı belirttiniz. | You said you have had chemotherapy in the last month. | ذكرتم أنكم تلقيتم علاجًا كيميائيًا خلال الشهر الماضي. | Вы сказали, что в последний месяц получали химиотерапию. |
| `chemo_no` | Son bir ayda kemoterapi almadığınızı belirttiniz. | You said you have not had chemotherapy in the last month. | ذكرتم أنكم لم تتلقوا علاجًا كيميائيًا خلال الشهر الماضي. | Вы сказали, что в последний месяц не получали химиотерапию. |
| `yes` | {value} olduğunu belirttiniz. | You mentioned: {value}. | ذكرتم: {value}. | Вы отметили: {value}. |
| `yes_also` | Ayrıca {value} olduğunu belirttiniz. | You also mentioned: {value}. | وذكرتم أيضًا: {value}. | Вы также отметили: {value}. |
| `no` | {value} olmadığını belirttiniz. | You said you do not have: {value}. | ذكرتم عدم وجود: {value}. | Вы указали, что отсутствуют: {value}. |
| `unknown` | Şu konularda bilmediğinizi söylediniz: {value}. | You said you did not know about: {value}. | ذكرتم أنكم لا تعرفون: {value}. | Вы сказали, что не знаете: {value}. |
| `fact` | {label}: {value}. | {label}: {value}. | {label}: {value}. | {label}: {value}. |

#### Child packs (`common_cocuk`): the patient-voice keys that name the patient

| key | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `complaint` | Çocuğunuzun şikâyetini şöyle anlattınız: {value}. | You described your child's complaint like this: {value}. | وصفتم شكوى طفلكم هكذا: {value}. | Вы описали жалобу ребёнка так: {value}. |
| `onset` | Çocuğunuzun şikâyeti {value} başladı. | Your child's complaint started {value}. | بدأت شكوى طفلكم {value}. | Жалоба у ребёнка появилась {value}. |
| `severity` | Çocuğunuzun şikâyetinin şiddetini {max} üzerinden {value} olarak verdiniz. | You rated how much it bothers your child as {value} out of {max}. | قيّمتم شدة شكوى طفلكم بـ {value} من {max}. | Вы оценили выраженность жалобы ребёнка на {value} из {max}. |
| `pain_score` | Çocuğunuzun ağrısını {max} üzerinden {value} olarak puanladınız. | You scored your child's pain {value} out of {max}. | قيّمتم ألم طفلكم بـ {value} من {max}. | Вы оценили боль ребёнка на {value} из {max}. |
| `pain_now` | Çocuğunuzun şu anda ağrısı var. | Your child has pain right now. | لدى طفلكم ألم الآن. | Сейчас у ребёнка есть боль. |
| `pain_qualities` | Çocuğunuzun ağrısını şöyle tarif ettiniz: {value}. | You described your child's pain like this: {value}. | وصفتم ألم طفلكم هكذا: {value}. | Вы описали боль ребёнка так: {value}. |
| `pain_frequency` | Çocuğunuzun ağrısı {value}. | How often your child's pain comes: {value}. | عن تكرار ألم طفلكم: {value}. | Как часто бывает боль у ребёнка: {value}. |
| `medicines` | Çocuğunuz düzenli olarak şu ilaçları kullanıyor: {value}. | Your child takes these medicines regularly: {value}. | يستخدم طفلكم هذه الأدوية بانتظام: {value}. | Ребёнок регулярно принимает эти лекарства: {value}. |
| `allergies` | Çocuğunuzun şunlara alerjisi olduğunu söylediniz: {value}. | You said your child is allergic to: {value}. | ذكرتم أن لدى طفلكم حساسية من: {value}. | Вы сказали, что у ребёнка аллергия на: {value}. |
| `chronic_list` | Çocuğunuzun uzun süreli hastalıkları olarak şunları belirttiniz: {value}. | You listed these long-term conditions of your child: {value}. | ذكرتم هذه الحالات المزمنة لدى طفلكم: {value}. | Вы назвали эти хронические заболевания ребёнка: {value}. |
| `surgery_list` | Çocuğunuzun daha önce şu ameliyatları geçirdiğini belirttiniz: {value}. | You said your child has had these operations: {value}. | ذكرتم أن طفلكم أجرى هذه العمليات: {value}. | Вы сказали, что ребёнок перенёс эти операции: {value}. |
| `age` | Çocuğunuz {value} yaşında. | Your child is {value} years old. | عمر طفلكم {value} سنة. | Возраст ребёнка: {value}. |

#### Staff voice (third person; staff view only, never signed by the patient)

| key | tr | en (tests and logs) |
| --- | --- | --- |
| `complaint` | Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: {value}. | In the patient's own words: {value}. |
| `onset` | Şikâyeti {value} başlamış. | It started {value}. |
| `severity` | Şiddetini {max} üzerinden {value} olarak veriyor. | The patient rates it {value} out of {max}. |
| `severity_peak` | En kötü anında şiddetini {max} üzerinden {value} olarak veriyor. | At its worst, the patient rates it {value} out of {max}. |
| `pain_score` | Ağrısını {max} üzerinden {value} olarak puanlıyor. | The patient scores the pain {value} out of {max}. |
| `pain_now` | Şu anda ağrısı var. | The patient has pain right now. |
| `pain_sites` | Ağrının yeri olarak şunları gösteriyor: {value}. | Pain site shown by the patient: {value}. |
| `pain_qualities` | Ağrısını şöyle tarif ediyor: {value}. | The patient describes the pain as: {value}. |
| `pain_frequency` | Ağrısı {value}. | How often the pain comes: {value}. |
| `medicines` | Düzenli olarak şu ilaçları kullanıyor: {value}. | The patient takes these medicines regularly: {value}. |
| `allergies` | Şunlara alerjisi olduğunu söylüyor: {value}. | The patient reports allergies to: {value}. |
| `chronic_list` | Uzun süreli hastalık olarak şunları belirtiyor: {value}. | Long-term conditions reported: {value}. |
| `surgery_list` | Daha önce şu ameliyatları geçirdiğini belirtiyor: {value}. | Previous operations reported: {value}. |
| `family` | Ailesinde şunlar olduğunu belirtiyor: {value}. | The patient reports in the family: {value}. |
| `age` | Hasta {value} yaşında. | The patient is {value} years old. |
| `antipyretic_yes` | Ateş düşürücü verildiğini belirtiyor. | The patient reports that a fever reducer was given. |
| `antipyretic_no` | Ateş düşürücü verilmediğini belirtiyor. | The patient reports that no fever reducer was given. |
| `contraception_yes` | Hormonlu doğum kontrolü kullandığını belirtiyor. | The patient reports using hormonal contraception. |
| `contraception_no` | Hormonlu doğum kontrolü kullanmadığını belirtiyor. | The patient reports not using hormonal contraception. |
| `chemo_yes` | Son bir ayda kemoterapi aldığını belirtiyor. | The patient reports chemotherapy in the last month. |
| `chemo_no` | Son bir ayda kemoterapi almadığını belirtiyor. | The patient reports no chemotherapy in the last month. |
| `yes` | {value} olduğunu belirtiyor. | The patient reports: {value}. |
| `yes_also` | Ayrıca {value} tarif ediyor. | The patient also reports: {value}. |
| `no` | {value} olmadığını belirtiyor. | The patient reports no: {value}. |
| `unknown` | Şu konularda bilmediğini söylüyor: {value}. | The patient does not know: {value}. |
| `fact` | {label}: {value}. | {label}: {value}. |
| `told` | Hasta ayrıca şunları anlattı (doğrulanmadı): {value}. | The patient also told (not confirmed): {value}. |
| `complaint` (child packs) | Şikâyet şöyle anlatılıyor: {value}. | The complaint as told: {value}. |


Changing any sentence above needs a new sign-off recorded here (`packages/protocols/tests/test_story.py`
checks that every template in code is written here verbatim).
