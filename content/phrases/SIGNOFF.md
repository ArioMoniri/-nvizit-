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
| 2026-12-12 | Story brief templates (`onvizit_protocols.story`: `TEMPLATES`, `CHILD_TEMPLATES`, `MED_CLAUSES`, `MED_LABELS`) | Sign-off of the story-brief sentence templates (the read-back written as an anamnez) in Turkish, English, Arabic and Russian (patient voice, child-pack overrides) and of the Turkish staff voice, as worded in "Story brief templates" below, including the story sentences for sex, smoking (with years and cigarettes a day), chest-pain trigger and character, highest fever and its duration, painkiller days and the obstetric numbers, and the medicine clauses (what a medicine is for, how often, who prescribed it) read from the medicine clarification's answers. The owner answered "Sign as before" for these templates | Clinician (clinical sign-off); recorded by `Vivax Teknoloji` (organisation), 2026-12-12, on the clinical owner's instruction |
| 2026-12-13 | Patient read-back selection (`onvizit_protocols.story.brief_text`) | Sign-off of the shorter patient read-back: a brief history of today's visit built only from the signed story-brief templates above (no new sentence), at most five sentences: today's complaint first (the department's main-symptom answers, else the pain site, else the first complaint-section choice), when it started (once), up to four other told findings (red flags first), regular medicines and allergies; never the patient's free-text story. Every answer stays a row the patient checks and edits; the staff story brief is unchanged. The owner answered "Yes, sign it" | Clinician (clinical sign-off); recorded by `Vivax Teknoloji` (organisation), 2026-12-13, on the clinical owner's instruction |
| 2026-12-14 | Story brief template `medicines_said` (patient, child and staff voices) | Pack revision 15, sign-off item 17 (`docs/review/clinical-signoff-r15-2026-12-14.md`): the medicine list is read back as "Kullandığınızı söylediğiniz ilaçlar: {value}." (staff: "Kullandığını söylediği ilaçlar: {value}.") when the regular-medicines question was not answered yes or an entry is taken only when needed; "Düzenli olarak …" stays for regular use. Turkish as approved; English, Arabic and Russian drafted by an AI and signed by `Vivax Teknoloji` on the owner's instruction, as before. The owner wrote "sign off approved" after seeing the consolidated list | Clinician (clinical sign-off); recorded by `Vivax Teknoloji` (organisation), 2026-12-14, on the clinical owner's instruction |
| 2026-12-15 | Staff story sentence `STAFF_PREGNANT_STATED` (staff voice only) | Pack revision 17, sign-off item 12 (`docs/review/clinical-signoff-r17-2026-12-15.md`, sim review r19 m8): a pregnancy the patient stated (told in her story and confirmed, or with its week answered) is written "Gebe olduğunu belirtiyor." / "The patient states she is pregnant." in place of the "Gebelik olasılığı olduğunu belirtiyor." label sentence; the patient's read-back is unchanged | The clinician and Vivax Teknoloji (roles only), on the clinical owner's instruction ("Approve all 18"), 2026-12-15 |
| 2026-12-16 | Staff label `onvizit_api.staff_view.RELATIVE_NOTE_LABEL_TR` and the composite story pre-alert (staff view only) | Pack revision 18, sign-off items 7 and 5 (`docs/review/clinical-signoff-r18-2026-12-16.md`, sim review r21 C10 and C2): the words of a story a relative wrote for the patient (`informant: proxy`) are labelled "Yakınının sözleri" in place of the signed "Hastanın sözleri"; a RED rule the told, unconfirmed facts would fire is pre-alerted as "Doğrulanmamış kırmızı bayrak (hikâyeden): " followed by the signed labels of its matched items joined by "; " (the revision-13 staff line; wired in the r21-flow code). Never shown to the patient, never triage | The clinician and Vivax Teknoloji (roles only), on the clinical owner's instruction ("Approve all 9"), 2026-12-16 |
| 2026-12-18 | Staff story sentence `STAFF_PRIOR_MI` (staff voice only) | Pack revision 19, sign-off item 9 (`docs/review/clinical-signoff-r19-2026-12-18.md`, sim review r22 minor): a heart attack in the patient's own heart history (`heart_history` `heart_attack`) is written "Geçirilmiş kalp krizi." / "Previous heart attack." in place of the "Kalp krizi olduğunu belirtiyor." label sentence, which read as a heart attack now; the other history answers are said as before; the patient's read-back is unchanged. Never shown to the patient, never triage | The clinician and Vivax Teknoloji (roles only), on the clinical owner's instruction ("Approve all 12"), 2026-12-18 |
| 2026-12-19 | `red_core_bridge`, `confirm_absent_ending`, `confirm_present_ending` | Pack revision 20, sign-off items 11 and 10 (`docs/review/clinical-signoff-r20-2026-12-19.md`, sim review r23 m10 and m6): the bridging sentence said once after the RED script and before the first RED-core question, and the two fixed endings of the read-back of a yes/no answer, said after `confirm_prefix` and the item's signed label with its first letter in lower case ("Yani bebek hareketlerinde azalma yok, doğru mu?"); other question kinds keep "Yani {answer}, doğru mu?". Turkish, English, Arabic and Russian, as worded below; the approved read-back frame is the Turkish one, and the other languages' endings are the "no" / "yes" forms of their current read-back. The Turkish phrases keep `review: pending` until their clips are rendered. The RED scripts are unchanged | The clinician and Vivax Teknoloji (roles only), on the clinical owner's instruction (all 11 items approved, each at its default recommendation), 2026-12-19 |
| 2026-12-19 | `red_script_proxy`, `red_core_bridge_proxy`, `told_confirm_absent` (template), `told_confirm_absent_opening` | Pack revision 22, sign-off items SC7 and SC8 (`docs/review/clinical-signoff-r22-2026-12-19.md`, sim review r24 m10 and F5): the RED script and the RED-core bridge in a relative's session ("Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada hastanın oturmasına yardım edin ve yanında bekleyin."; "Görevli gelene kadar hasta hakkında birkaç kısa soru soracağım. Cevaplarınız hastaya daha hızlı yardım edilmesini sağlar. İstemezseniz durabilirsiniz."; cloud flow only: the pod has no RED script and no RED core) and the check of a told "no" on an item that is no red flag ("Anlattığınıza göre {label} yok, doğru mu?", spoken on demand; its opening words "Anlattığınıza göre" are its one clip piece, the ending is the signed `confirm_absent_ending`), in Turkish, English, Arabic and Russian; the translations drafted by an AI. The three clip texts keep `review: pending` until rendered (285 characters) | `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician and Vivax Teknoloji, roles only) |
| 2026-12-19 | `family_bridge` | Pack revision 23, extra O-1 (`docs/review/clinical-signoff-r23-2026-12-19.md`, owner decisions 84 and 85): the bridge line said once before the first question of the family block, "Son olarak ailenizle ilgili birkaç kısa soru soracağım."; English, Arabic and Russian drafted by an AI and signed by Vivax Teknoloji on the clinical owner's instruction. `review: pending` stays until its clip is rendered | The clinician and Vivax Teknoloji (roles only), 2026-12-19, on the clinical owner's instruction |
| 2026-12-20 | `offscreen_asks` (template, caption only) | Owner decisions 103 and 104 (voice and character consistency; the off-screen character is Vela) under the pre-approval of new booth lines of decision 99: the caption chip shown while Vela, the off-screen character voiced on the pod, says a line ("{name} soruyor"; `{name}` is the `vela.name` setting), in Turkish, English, Arabic and Russian as worded below; the translations drafted by an AI. Shown, never spoken: a template, so never pre-rendered | The clinician (role only), on the clinical owner's instruction (decisions 99, 103, 104), 2026-12-20 |
| 2026-12-20 | `side_reply_1`, `side_reply_2`, `side_reply_3`, `side_reply_wait`, `side_return`, `off_topic_redirect`, `restate_ack`, `why_safety`, `why_details`, `why_history`, `why_medicines`, `premise_confirm`, `premise_confirm_headache` | Owner decisions 98, 99, 103-105 (`docs/review/dialogue-lines-2026-12-20.md`): the booth's replies to what is not an answer, said by Vela (the off-screen voice, never Vida): side replies that guide to the doctor or staff and never answer, the return line, the off-topic redirect, the acknowledgement of a restated complaint, the section reasons for "why are you asking?", and the one check when a denial contradicts the patient's own earlier yes (`premise_confirm` is a template: the item's signed label, first letter in lower case; `premise_confirm_headache` is the owner's own wording). Turkish, English, Arabic and Russian; the translations drafted by an AI. The clip texts keep `review: pending` until rendered | The clinician (role only), owner decision 105 ("Sign all 11" and the confirm line), 2026-12-20 |
| 2026-12-20 | `closing_question` | Owner decision 106: the closing question before the story read-back on the pod ("Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım."), its answers written at the top of the pre-visit record as "Hastanın doktora soruları"; never a clinical answer, never red. Turkish, English, Arabic and Russian; the translations drafted by an AI. Keeps `review: pending` until its clip is rendered | The clinician (role only), owner decision 106, 2026-12-20 |
| 2026-12-23 | `declined_ack`, `declined_close` | Pack revision 33, owner decision 160 (`docs/review/signoff-r33.md`, the gentle psikiyatri path, `onvizit_protocols.declined`): the line the booth says when the patient says they do not want to talk, before only the safety questions, and the line that closes the visit after them; signed with the path, as worded below (the same text as `declined.LINES`), in Turkish, English, Arabic and Russian; the translations on the AI-draft basis of decision 144 ("AI translation, to be reviewed by a native speaker"), the Arabic in the formal plural, the Russian "Вы". Added to content/phrases with their clips (no `review: pending`) | The clinician (role only), owner decision 160, 2026-12-23 |
| 2026-12-23 | `hearing_far`, `hearing_close`, `hearing_noisy`, `hearing_unclear` | Owner decision 162 (sign-off list item 2, PR 353; `docs/review/signoff-162-hearing.md`): the lines Viva says over the open question when she could not hear the patient well (the relay's verdict `distance: far` or a voice that keeps dropping out, `distance: close`, `reason: noisy`, `reason: low_confidence`; booth setting `hearing.prompts`, now on at install), as drafted, in Turkish, English, Arabic and Russian as worded below; the translations on the AI-draft basis of decision 144 ("AI translation, to be reviewed by a native speaker"), the Arabic in the formal plural. Spoken live (no clip yet): the Turkish phrases keep `review: pending` until their clips are rendered | The clinician (role only), owner decision 162, 2026-12-23 |
| 2026-12-26 | Story brief templates `from_appointment`, `severity_verbal` (patient, child and staff voices) | v1.0.1 doctor-report review of the 2026-12-24 test visits (`docs/review/signoff-v101-report-text.md`): age and sex the appointment gave are read as the appointment's in one sentence, never as told; the verbal severity (0-10 answered "Bilmiyorum") is read without the internal label "(sözle)". Worded as in "Story brief templates: v1.0.1 report text" below; English, Arabic and Russian drafted by an AI on the decision-144 basis (Russian «выраженность жалобы» left to native review). After C-MED's medical review. The owner answered "Approve" for `from_appointment` and "Approve, fix EN" for `severity_verbal`: in English the value is the adjective (mild / moderate / severe), not the option's adverbial text | The clinical owner (owner decision 225), via ON-SITE (#271), 2026-12-26 |

### 2026-12-23 wording (owner decision 162, hearing lines)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `hearing_far` | Sizi tam duyamadım, biraz daha yakından konuşur musunuz? | I could not quite hear you. Could you speak a little closer, please? | لم أسمعكم جيدًا. هل يمكنكم التحدث من مسافة أقرب قليلًا؟ | Я Вас не совсем расслышала. Не могли бы Вы говорить немного ближе? |
| `hearing_close` | Sesiniz biraz yüksek geliyor, biraz daha geriden konuşur musunuz? | Your voice is coming through a little loud. Could you speak from a little further back, please? | صوتكم يصل مرتفعًا قليلًا. هل يمكنكم التحدث من مسافة أبعد قليلًا؟ | Ваш голос звучит немного громко. Не могли бы Вы говорить чуть дальше от микрофона? |
| `hearing_noisy` | Ortam biraz gürültülü. Biraz daha yakından konuşur musunuz? | It is a little noisy here. Could you speak a little closer, please? | المكان مزعج قليلًا. هل يمكنكم التحدث من مسافة أقرب قليلًا؟ | Здесь немного шумно. Не могли бы Вы говорить немного ближе? |
| `hearing_unclear` | Sizi tam anlayamadım, bir kez daha söyler misiniz? | I did not quite understand you. Could you say that once more, please? | لم أفهمكم تمامًا. هل يمكنكم قول ذلك مرة أخرى؟ | Я Вас не совсем поняла. Не могли бы Вы повторить ещё раз? |
| 2026-12-23 | `vela_intro` (template) | Owner decision 162 (sign-off list item 3, PR 354; `docs/review/signoff-162-vela.md`): Vela's own line in the opening, said by her, voice only (her sound-wave badge, never a face), right after the host's line that introduces the colleague, else at the end; `{name}` is the `vela.name` setting. As drafted, in Turkish (formal "siz"), English, Arabic (formal plural) and Russian (formal "Вы") as worded below; the translations on the AI-draft basis of decision 144 ("AI translation, to be reviewed by a native speaker"). A template, said live by the on-prem voice, so never pre-rendered | The clinician (role only), owner decision 162, 2026-12-23 |
| 2026-12-24 | `vela_intro` (template) | Owner request 2026-12-24: the clause about questions not prepared in advance is removed from Vela's introduction in every language (tr: «önceden hazırlanmamış bir soru olduğunda onu ben sorarım»); the colon before it becomes a full stop; the rest stays as signed by owner decision 162. Still a template said live by the on-prem voice: no clip, no render. | Owner (request 2026-12-24) |

### 2026-12-23 wording (owner decision 162, Vela's introduction)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `vela_intro` | Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız: önceden hazırlanmamış bir soru olduğunda onu ben sorarım. | And I am {name}. You will not see me on the screen, only hear my voice: when a question comes up that was not prepared in advance, I am the one who asks it. | وأنا {name}. لن تروني على الشاشة، بل ستسمعون صوتي فقط: وإذا طُرح سؤال لم يُعَدّ مسبقًا فأنا من يطرحه عليكم. | А я — {name}. Вы не увидите меня на экране, только услышите мой голос: если возникнет вопрос, не подготовленный заранее, его задам я. |

### 2026-12-24 wording (owner request, Vela's introduction shortened)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `vela_intro` | Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız. | And I am {name}. You will not see me on the screen, only hear my voice. | وأنا {name}. لن تروني على الشاشة، بل ستسمعون صوتي فقط. | А я — {name}. Вы не увидите меня на экране, только услышите мой голос. |
| 2026-12-23 | Russian booth lines in which the assistant speaks of herself (`apps/patient-web/src/i18n/ru.ts`: `chat.phrases.ack_short_1`, `clarify`, `summary_intro`, `chatx.orb.idle`, `siteAsk.restateNoted`, `booth2.factsIntro`, `factsAgain`, `factsList`, `narrativeCovered`, `replyNoted`, `editRead`, `editUnclear`, `narrativeNoted`, `guide.unclear`, `guide.unclearPlain`, `listReply.carried`, `meds.checkIntro`, `voicePrompt`, `heard`, `numberCheck`) | Owner decision 175 (after decisions 164 and 172: Viva and Vela are women): the 20 lines take the feminine form, as listed below, on the AI-draft basis of decision 144 (native review pending). The patient's own words (buttons, attestations) are unchanged; their gender-neutral wording goes to the owner first. `tests/unit/ruFeminine.test.ts` keeps every assistant line feminine. | Owner (decision 175) |
| 2026-12-23 | Russian patient buttons (`apps/patient-web/src/i18n/ru.ts`: `stage.finished`, `stage.ready`, `stage.summary.tired`, `common.tired`, `child.childHint`) | Owner decision 184: the patient's own buttons take a gender-neutral wording, as drafted (below), on the AI-draft basis of decision 144 (native review pending); the chat view's tired line (`common.tired`) takes the same wording as the stage view's. `tests/unit/ruFeminine.test.ts` keeps the patient's buttons free of masculine-only past forms and these five free of any gendered form. | Owner (decision 184) |

### 2026-12-23 wording (owner decision 184)

| ru.ts key | Before | After |
| --- | --- | --- |
| `stage.finished` | Я закончил | Это всё |
| `stage.ready` | Я готов | Можно начинать |
| `stage.summary.tired` | Я устал, давайте закончим | Мне тяжело продолжать, давайте закончим |
| `common.tired` | Я устал(а), давайте закончим | Мне тяжело продолжать, давайте закончим |
| `child.childHint` | Я отвечу на вопросы сам | Я буду отвечать на вопросы |

### 2026-12-23 wording (owner decision 175)

| ru.ts key | Before | After |
| --- | --- | --- |
| `chat.phrases.ack_short_1` | Спасибо, я записал(а). | Спасибо, я записала. |
| `chat.phrases.clarify` | Извините, я не совсем понял(а). … | Извините, я не совсем поняла. … |
| `chat.phrases.summary_intro` | Я подготовил(а) для Вас сводку нашей беседы. … | Я подготовила для Вас сводку нашей беседы. … |
| `chatx.orb.idle` | Готов | Готова |
| `siteAsk.restateNoted` | Да, я записал(а): {said}. | Да, я записала: {said}. |
| `booth2.factsIntro` | Вот что я записал из вашего рассказа. … | Вот что я записала из вашего рассказа. … |
| `booth2.factsAgain` | Я обновил список. … | Я обновила список. … |
| `booth2.factsList` | Что я записал | Что я записала |
| `booth2.narrativeCovered` | Что я записал | Что я записала |
| `booth2.replyNoted` | Из вашего ответа я записал: {labels}. … | Из вашего ответа я записала: {labels}. … |
| `booth2.editRead` | Я понял так: … я записал ваши слова. / Ваши слова я тоже записал. | Я поняла так: … я записала ваши слова. / Ваши слова я тоже записала. |
| `booth2.editUnclear` | Я не понял, что вы написали для «{label}». … | Я не поняла, что вы написали для «{label}». … |
| `booth2.narrativeNoted` | Записал: {labels}. | Записала: {labels}. |
| `booth2.guide.unclear` | Я не совсем понял. Я спрашиваю: {label}; … | Я не совсем поняла. Я спрашиваю: {label}; … |
| `booth2.guide.unclearPlain` | Я не совсем понял. … | Я не совсем поняла. … |
| `listReply.carried` | Я это записал. … | Я это записала. … |
| `meds.checkIntro` | Вот что я записал. … | Вот что я записала. … |
| `meds.voicePrompt` | Некоторые названия я расслышал не полностью. … | Некоторые названия я расслышала не полностью. … |
| `meds.heard` | Я правильно расслышал? | Я правильно расслышала? |
| `meds.numberCheck` | Я правильно расслышал: {value}? | Я правильно расслышала: {value}? |

### 2026-12-23 wording (pack revision 33, owner decision 160)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `declined_ack` | Anlıyorum, konuşmak istemiyorsanız sorun değil. Güvenliğiniz için yalnızca birkaç kısa soru soracağım. | I understand, it is fine if you do not want to talk. For your safety I will ask only a few short questions. | أفهم ذلك، لا بأس إن كنتم لا ترغبون في الحديث. من أجل سلامتكم سأطرح عليكم بضعة أسئلة قصيرة فقط. | Я понимаю, ничего страшного, если Вы не хотите разговаривать. Ради Вашей безопасности я задам всего несколько коротких вопросов. |
| `declined_close` | Teşekkür ederim. Bu kadar. Doktorunuz sizinle yüz yüze görüşecek; lütfen sıranızı bekleyin. | Thank you. That is all. Your doctor will talk with you in person; please wait to be called. | شكرًا لكم. هذا كل شيء. سيتحدث معكم طبيبكم وجهًا لوجه؛ يُرجى انتظار دوركم. | Спасибо. Это всё. Врач поговорит с Вами лично; пожалуйста, подождите, пока Вас вызовут. |

### 2026-12-20 wording (owner decisions 103, 104)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `offscreen_asks` | {name} soruyor | {name} is asking | {name} تسأل | {name} спрашивает |

### 2026-12-19 wording (pack revision 23)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `family_bridge` | Son olarak ailenizle ilgili birkaç kısa soru soracağım. | Finally, I will ask you a few short questions about your family. | أخيرًا سأطرح عليكم بضعة أسئلة قصيرة عن عائلتكم. | В заключение я задам Вам несколько коротких вопросов о Вашей семье. |

### 2026-12-19 wording (pack revision 20)

| id | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `red_core_bridge` | Görevli gelene kadar size birkaç kısa soru soracağım. Cevaplarınız size daha hızlı yardım edilmesini sağlar. İstemezseniz durabilirsiniz. | Until the staff member arrives, I will ask you a few short questions. Your answers help you get help faster. You can stop if you do not want to continue. | إلى أن يصل الموظف سأطرح عليكم بضعة أسئلة قصيرة. إجاباتكم تساعد على تقديم المساعدة لكم بسرعة أكبر. يمكنكم التوقف إن لم ترغبوا في المتابعة. | Пока сотрудник идёт к Вам, я задам несколько коротких вопросов. Ваши ответы помогут быстрее оказать Вам помощь. Если не хотите, можете остановиться. |
| `confirm_absent_ending` | yok, doğru mu? | no, is that right? | لا، هل هذا صحيح؟ | нет, верно? |
| `confirm_present_ending` | var, doğru mu? | yes, is that right? | نعم، هل هذا صحيح؟ | да, верно? |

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
the scale's signed maximum; `{years}` and `{per_day}`: the smoking numbers). A medicine is read as its name (as
the patient confirmed, corrected, typed or picked it, otherwise the patient's own words) followed in brackets by
the medicine clauses filled with the clarification answers the patient tapped (`MED_LABELS`, the signed
`medClarify` labels) and the patient's own words about it ("Metpamid (mide için)", "Beloc (sabah bir tane)");
nothing is parsed from display text, and an answer that is missing leaves the patient's words as they are. No model writes any of it, and the same answers give the same text and document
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
| `medicines_said` | Kullandığınızı söylediğiniz ilaçlar: {value}. | The medicines you said you use: {value}. | الأدوية التي ذكرتم أنكم تستخدمونها: {value}. | Лекарства, которые Вы, по Вашим словам, принимаете: {value}. |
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
| `sex` | Cinsiyet olarak {value} belirttiniz. | You gave your sex as {value}. | ذكرتم أن جنسكم: {value}. | Вы указали пол: {value}. |
| `sex_declined` | Cinsiyetinizi belirtmek istemediğinizi söylediniz. | You said you prefer not to state your sex. | قلتم إنكم تفضّلون عدم ذكر الجنس. | Вы сказали, что предпочитаете не указывать пол. |
| `smoking_current` | Sigara içtiğinizi belirttiniz. | You said you smoke. | ذكرتم أنكم تدخّنون. | Вы сказали, что курите. |
| `smoking_former` | Eskiden sigara içtiğinizi belirttiniz. | You said you used to smoke. | ذكرتم أنكم كنتم تدخّنون سابقًا. | Вы сказали, что раньше курили. |
| `smoking_never` | Hiç sigara içmediğinizi belirttiniz. | You said you have never smoked. | ذكرتم أنكم لم تدخّنوا أبدًا. | Вы сказали, что никогда не курили. |
| `smoking_amount` | Toplam {years} yıl, günde yaklaşık {per_day} sigara içtiğinizi söylediniz. | You said you smoked for {years} years in total, about {per_day} cigarettes a day. | قلتم إنكم دخّنتم {years} سنة في المجموع، نحو {per_day} سيجارة في اليوم. | Вы сказали, что курили всего лет: {years}, сигарет в день: около {per_day}. |
| `smoking_years` | Toplam {value} yıl sigara içtiğinizi söylediniz. | You said you smoked for {value} years in total. | قلتم إنكم دخّنتم {value} سنة في المجموع. | Вы сказали, сколько лет курили всего: {value}. |
| `smoking_per_day` | Günde yaklaşık {value} sigara içtiğinizi söylediniz. | You gave about {value} cigarettes a day. | قلتم نحو {value} سيجارة في اليوم. | Вы сказали, сколько сигарет в день: около {value}. |
| `cp_trigger` | Göğüs ağrınızın daha çok ne zaman geldiğini şöyle belirttiniz: {value}. | You said your chest pain mostly comes: {value}. | ذكرتم متى يأتي ألم الصدر غالبًا: {value}. | Вы сказали, когда чаще всего возникает боль в груди: {value}. |
| `cp_character` | Göğüs ağrınızı şöyle tarif ettiniz: {value}. | You described your chest pain as: {value}. | وصفتم ألم الصدر هكذا: {value}. | Вы описали боль в груди так: {value}. |
| `fever_max` | Ateşinizin en yüksek {value} derece olduğunu söylediniz. | You said your highest temperature was {value} degrees. | قلتم إن أعلى حرارة كانت {value} درجة. | Вы указали самую высокую температуру (в градусах): {value}. |
| `fever_days` | Ateşinizin {value} gündür sürdüğünü söylediniz. | You said your fever has lasted {value} days. | قلتم إن الحمّى مستمرة منذ {value} يوم. | Вы указали, сколько дней держится температура: {value}. |
| `analgesic_days` | Ayda {value} gün ağrı kesici aldığınızı söylediniz. | You said you take painkillers on {value} days a month. | قلتم إنكم تتناولون مسكّنًا للألم {value} يومًا في الشهر. | Вы указали, сколько дней в месяц принимаете обезболивающие: {value}. |
| `obstetric` | Gebelik öykünüzü şöyle verdiniz: {value}. | Your pregnancy history: {value}. | تاريخ الحمل لديكم: {value}. | Беременности и роды: {value}. |
| `ob_gravida` | gebelik {value} | pregnancies {value} | الحمل {value} | беременностей {value} |
| `ob_parite` | doğum {value} | births {value} | الولادات {value} | родов {value} |
| `ob_abortus` | düşük {value} | miscarriages {value} | الإجهاض {value} | выкидышей {value} |
| `ob_dc` | küretaj {value} | D&C {value} | الكحت {value} | выскабливаний {value} |
| `ob_ectopic` | dış gebelik {value} | ectopic pregnancies {value} | الحمل خارج الرحم {value} | внематочных беременностей {value} |
| `ob_living` | yaşayan çocuk {value} | living children {value} | الأطفال الأحياء {value} | живых детей {value} |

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
| `medicines_said` | Çocuğunuzun kullandığını söylediğiniz ilaçlar: {value}. | The medicines you said your child uses: {value}. | الأدوية التي ذكرتم أن طفلكم يستخدمها: {value}. | Лекарства, которые, по Вашим словам, принимает ребёнок: {value}. |
| `allergies` | Çocuğunuzun şunlara alerjisi olduğunu söylediniz: {value}. | You said your child is allergic to: {value}. | ذكرتم أن لدى طفلكم حساسية من: {value}. | Вы сказали, что у ребёнка аллергия на: {value}. |
| `chronic_list` | Çocuğunuzun uzun süreli hastalıkları olarak şunları belirttiniz: {value}. | You listed these long-term conditions of your child: {value}. | ذكرتم هذه الحالات المزمنة لدى طفلكم: {value}. | Вы назвали эти хронические заболевания ребёнка: {value}. |
| `surgery_list` | Çocuğunuzun daha önce şu ameliyatları geçirdiğini belirttiniz: {value}. | You said your child has had these operations: {value}. | ذكرتم أن طفلكم أجرى هذه العمليات: {value}. | Вы сказали, что ребёнок перенёс эти операции: {value}. |
| `age` | Çocuğunuz {value} yaşında. | Your child is {value} years old. | عمر طفلكم {value} سنة. | Возраст ребёнка: {value}. |
| `sex` | Çocuğunuzun cinsiyeti olarak {value} belirttiniz. | You gave your child's sex as {value}. | ذكرتم أن جنس طفلكم: {value}. | Вы указали пол ребёнка: {value}. |
| `sex_declined` | Çocuğunuzun cinsiyetini belirtmek istemediğinizi söylediniz. | You said you prefer not to state your child's sex. | قلتم إنكم تفضّلون عدم ذكر جنس طفلكم. | Вы сказали, что предпочитаете не указывать пол ребёнка. |
| `fever_max` | Çocuğunuzun ateşinin en yüksek {value} derece olduğunu söylediniz. | You said your child's highest temperature was {value} degrees. | قلتم إن أعلى حرارة لطفلكم كانت {value} درجة. | Вы указали самую высокую температуру ребёнка (в градусах): {value}. |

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
| `medicines_said` | Kullandığını söylediği ilaçlar: {value}. | Medicines the patient said they use: {value}. |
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
| `sex` | Cinsiyet olarak {value} belirtiyor. | The patient gives their sex as {value}. |
| `sex_declined` | Cinsiyetini belirtmek istemediğini söylüyor. | The patient prefers not to state their sex. |
| `smoking_current` | Sigara içtiğini belirtiyor. | The patient says they smoke. |
| `smoking_former` | Eskiden sigara içtiğini belirtiyor. | The patient says they used to smoke. |
| `smoking_never` | Hiç sigara içmediğini belirtiyor. | The patient says they have never smoked. |
| `smoking_amount` | Toplam {years} yıl, günde yaklaşık {per_day} sigara içtiğini söylüyor. | The patient smoked {years} years in total, about {per_day} cigarettes a day. |
| `smoking_years` | Toplam {value} yıl sigara içtiğini söylüyor. | The patient says they smoked for {value} years in total. |
| `smoking_per_day` | Günde yaklaşık {value} sigara içtiğini söylüyor. | The patient gives about {value} cigarettes a day. |
| `cp_trigger` | Göğüs ağrısının daha çok ne zaman geldiğini şöyle belirtiyor: {value}. | The patient says the chest pain mostly comes: {value}. |
| `cp_character` | Göğüs ağrısını şöyle tarif ediyor: {value}. | The patient describes the chest pain as: {value}. |
| `fever_max` | Ateşinin en yüksek {value} derece olduğunu söylüyor. | The patient says the highest temperature was {value} degrees. |
| `fever_days` | Ateşinin {value} gündür sürdüğünü söylüyor. | The patient says the fever has lasted {value} days. |
| `analgesic_days` | Ayda {value} gün ağrı kesici aldığını söylüyor. | The patient says they take painkillers on {value} days a month. |
| `obstetric` | Gebelik öyküsü: {value}. | Pregnancy history: {value}. |
| `ob_gravida` | gebelik {value} | pregnancies {value} |
| `ob_parite` | doğum {value} | births {value} |
| `ob_abortus` | düşük {value} | miscarriages {value} |
| `ob_dc` | küretaj {value} | D&C {value} |
| `ob_ectopic` | dış gebelik {value} | ectopic pregnancies {value} |
| `ob_living` | yaşayan çocuk {value} | living children {value} |
| `complaint` (child packs) | Şikâyet şöyle anlatılıyor: {value}. | The complaint as told: {value}. |
| `sex` (child packs) | Çocuğun cinsiyeti olarak {value} belirtiliyor. | The child's sex is given as {value}. |
| `sex_declined` (child packs) | Çocuğun cinsiyetinin belirtilmesi istenmiyor. | The parent prefers not to state the child's sex. |
| `fever_max` (child packs) | Çocuğun ateşinin en yüksek {value} derece olduğu söyleniyor. | The child's highest temperature is given as {value} degrees. |
| `STAFF_PREGNANT_STATED` (pack revision 17, item 12) | Gebe olduğunu belirtiyor. | The patient states she is pregnant. |

#### Medicine clauses (`MED_CLAUSES`, both voices): read in brackets after a medicine's name

| key | tr | en | ar | ru |
| --- | --- | --- | --- | --- |
| `purpose` | {value} için | for {value} | من أجل {value} | назначение: {value} |
| `prescriber` | {value} yazdı | prescribed by {value} | وصفه: {value} | назначил(а): {value} |

#### Medicine clarification answers (`MED_LABELS`, both voices): the signed `medClarify` labels the patient tapped, first letter lower case

| field | code | tr | en | ar | ru |
| --- | --- | --- | --- | --- | --- |
| `indication` | `blood_pressure` | tansiyon | blood pressure | ضغط الدم | давление |
| `indication` | `diabetes` | şeker | diabetes | السكري | диабет |
| `indication` | `heart` | kalp | heart | القلب | сердце |
| `indication` | `cholesterol` | kolesterol | cholesterol | الكوليسترول | холестерин |
| `indication` | `stomach` | mide | stomach | المعدة | желудок |
| `indication` | `pain` | ağrı | pain | الألم | боль |
| `indication` | `thyroid` | tiroit | thyroid | الغدة الدرقية | щитовидная железа |
| `indication` | `blood_thinner` | kan sulandırıcı | blood thinner | مميّع للدم | разжижение крови |
| `indication` | `breathing` | nefes, astım | breathing, asthma | التنفس، الربو | дыхание, астма |
| `indication` | `mood_sleep` | sinir, uyku | nerves, sleep | الأعصاب، النوم | нервы, сон |
| `prescriber` | `family` | aile hekimi | family doctor | طبيب الأسرة | семейный врач |
| `prescriber` | `internal` | dahiliye | internal medicine | الأمراض الباطنية | терапия |
| `prescriber` | `cardiology` | kardiyoloji | cardiology | أمراض القلب | кардиология |
| `prescriber` | `endocrinology` | endokrinoloji | endocrinology | الغدد الصماء | эндокринология |
| `prescriber` | `psychiatry` | psikiyatri | psychiatry | الطب النفسي | психиатрия |
| `prescriber` | `neurology` | nöroloji | neurology | الأعصاب | неврология |
| `prescriber` | `chest` | göğüs hastalıkları | chest diseases | الأمراض الصدرية | пульмонология |
| `times` | `1` | günde 1 | once a day | مرة في اليوم | 1 раз в день |
| `times` | `2` | günde 2 | twice a day | مرتان في اليوم | 2 раза в день |
| `times` | `3` | günde 3 | 3 times a day | 3 مرات في اليوم | 3 раза в день |
| `times` | `4` | günde 4 ya da daha fazla | 4 or more times a day | 4 مرات أو أكثر في اليوم | 4 раза в день или чаще |
| `times` | `as_needed` | sadece gerektiğinde | only when needed | عند الحاجة فقط | только при необходимости |

Changing any sentence above needs a new sign-off recorded here (`packages/protocols/tests/test_story.py`
checks that every template in code is written here verbatim).

## Story brief templates: plain read-back (2026-12-24, owner request)

Signed off by the owner 2026-12-24, via ON-SITE (#271), after C-MED's medical review (no objection; #271). Covers every row in this section: the plain lines, the value lines, «{value} var.» and both closing lines.

Owner request 2026-12-24: the patient's read-back lists the facts plainly, without «… belirttiniz» on every line, and closes once with «Bunları belirttiniz. Doğru mu?» (a line with no facts). Patient voice only; the staff voice is unchanged. These rows replace the matching 2026-12-12 rows.

| key | tr | en | ar | ru |
|---|---|---|---|---|
| yes | {value}. | {value}. | {value}. | {value}. |
| yes_also | Ayrıca {value}. | Also: {value}. | وأيضًا: {value}. | Также: {value}. |
| no | {value} yok. | Not present: {value}. | لا يوجد: {value}. | Нет: {value}. |
| chronic_list | Uzun süreli hastalıklar: {value}. | Long-term conditions: {value}. | الحالات المزمنة: {value}. | Хронические заболевания: {value}. |
| surgery_list | Geçirilmiş ameliyatlar: {value}. | Past operations: {value}. | العمليات السابقة: {value}. | Перенесённые операции: {value}. |
| family | Ailede: {value}. | In your family: {value}. | في العائلة: {value}. | В семье: {value}. |
| antipyretic_yes | Ateş düşürücü verildi. | A fever reducer was given. | أُعطي خافض للحرارة. | Жаропонижающее давали. |
| antipyretic_no | Ateş düşürücü verilmedi. | No fever reducer was given. | لم يُعطَ خافض للحرارة. | Жаропонижающее не давали. |
| contraception_yes | Hormonlu doğum kontrolü kullanıyorsunuz. | You use hormonal contraception. | تستخدمون وسيلة منع حمل هرمونية. | Вы используете гормональную контрацепцию. |
| contraception_no | Hormonlu doğum kontrolü kullanmıyorsunuz. | You do not use hormonal contraception. | لا تستخدمون وسيلة منع حمل هرمونية. | Вы не используете гормональную контрацепцию. |
| chemo_yes | Son bir ayda kemoterapi aldınız. | Chemotherapy in the last month. | تلقيتم علاجًا كيميائيًا خلال الشهر الماضي. | В последний месяц была химиотерапия. |
| chemo_no | Son bir ayda kemoterapi almadınız. | No chemotherapy in the last month. | لم تتلقوا علاجًا كيميائيًا خلال الشهر الماضي. | В последний месяц химиотерапии не было. |
| sex | Cinsiyet: {value}. | Sex: {value}. | الجنس: {value}. | Пол: {value}. |
| smoking_current | Sigara içiyorsunuz. | You smoke. | تدخّنون. | Вы курите. |
| smoking_former | Eskiden sigara içiyordunuz. | You used to smoke. | كنتم تدخّنون سابقًا. | Раньше вы курили. |
| smoking_never | Hiç sigara içmediniz. | You have never smoked. | لم تدخّنوا أبدًا. | Вы никогда не курили. |
| cp_trigger | Göğüs ağrınızın daha çok geldiği zaman: {value}. | When your chest pain mostly comes: {value}. | متى يأتي ألم الصدر غالبًا: {value}. | Когда чаще всего возникает боль в груди: {value}. |
| allergies | Alerjileriniz: {value}. | Your allergies: {value}. | الحساسية لديكم: {value}. | Ваши аллергии: {value}. |
| fever_max | En yüksek ateşiniz: {value} derece. | Your highest temperature: {value} degrees. | أعلى حرارة: {value} درجة. | Самая высокая температура (в градусах): {value}. |
| child allergies | Çocuğunuzun alerjileri: {value}. | Your child's allergies: {value}. | الحساسية لدى طفلكم: {value}. | Аллергии ребёнка: {value}. |
| child chronic_list | Çocuğunuzun uzun süreli hastalıkları: {value}. | Your child's long-term conditions: {value}. | الحالات المزمنة لدى طفلكم: {value}. | Хронические заболевания ребёнка: {value}. |
| child surgery_list | Çocuğunuzun geçirdiği ameliyatlar: {value}. | Your child's past operations: {value}. | العمليات التي أجراها طفلكم: {value}. | Операции, перенесённые ребёнком: {value}. |
| child sex | Çocuğunuzun cinsiyeti: {value}. | Your child's sex: {value}. | جنس طفلكم: {value}. | Пол ребёнка: {value}. |
| child fever_max | Çocuğunuzun en yüksek ateşi: {value} derece. | Your child's highest temperature: {value} degrees. | أعلى حرارة لطفلكم: {value} درجة. | Самая высокая температура ребёнка (в градусах): {value}. |
| closing | Bunları belirttiniz. Doğru mu? | You stated these. Is that correct? | هذا ما ذكرتموه. هل هو صحيح؟ | Это то, что вы указали. Всё верно? |

Value lines (orchestrator, same day): the «… söylediniz» value lines, plain in the same style.

| key | tr | en | ar | ru |
|---|---|---|---|---|
| pain_sites | Ağrının yeri: {value}. | Where the pain is: {value}. | مكان الألم: {value}. | Где болит: {value}. |
| medicines_said | Kullandığınız ilaçlar: {value}. | Your medicines: {value}. | الأدوية التي تستخدمونها: {value}. | Ваши лекарства: {value}. |
| unknown | Bilmiyorum: {value}. | Not known: {value}. | غير معروف: {value}. | Не знаю: {value}. |
| sex_declined | Cinsiyet: belirtilmedi. | Sex: not stated. | الجنس: لم يُذكر. | Пол: не указан. |
| smoking_amount | Toplam {years} yıl, günde yaklaşık {per_day} sigara. | {years} years of smoking in total, about {per_day} cigarettes a day. | التدخين {years} سنة في المجموع، نحو {per_day} سيجارة في اليوم. | Курение всего лет: {years}, сигарет в день: около {per_day}. |
| smoking_years | Toplam {value} yıl sigara. | {value} years of smoking in total. | التدخين {value} سنة في المجموع. | Курение всего лет: {value}. |
| smoking_per_day | Günde yaklaşık {value} sigara. | About {value} cigarettes a day. | نحو {value} سيجارة في اليوم. | Сигарет в день: около {value}. |
| fever_days | {value} gündür ateş. | Fever for {value} days. | حمّى منذ {value} يوم. | Температура держится дней: {value}. |
| analgesic_days | Ayda {value} gün ağrı kesici. | Painkillers on {value} days a month. | مسكّن للألم {value} يومًا في الشهر. | Обезболивающие дней в месяц: {value}. |
| child medicines_said | Çocuğunuzun kullandığı ilaçlar: {value}. | Your child's medicines: {value}. | الأدوية التي يستخدمها طفلكم: {value}. | Лекарства ребёнка: {value}. |
| child sex_declined | Çocuğunuzun cinsiyeti: belirtilmedi. | Your child's sex: not stated. | جنس طفلكم: لم يُذكر. | Пол ребёнка: не указан. |

C-MED fixes (#271, same day): «{value} var.» for a told symptom; the closing for a relative answering for an adult.

| key | tr | en | ar | ru |
|---|---|---|---|---|
| yes | {value} var. | Present: {value}. | يوجد: {value}. | Есть: {value}. |
| yes_also | Ayrıca {value} var. | Also present: {value}. | ويوجد أيضًا: {value}. | Также есть: {value}. |
| closing (relative) | Hasta için bunları belirttiniz. Doğru mu? | You stated these for the patient. Is that correct? | هذا ما ذكرتموه عن المريض. هل هو صحيح؟ | Это то, что вы указали о пациенте. Всё верно? |

## End summary: the patient's questions for the doctor (2026-12-24, owner decision)

Signed off by the owner 2026-12-24, via ON-SITE (#271). The patient's end summary (the printed-style report on the story screen) lists the questions the doctor gets (C-MED gate: the same list as `_onvizit.patient_questions`), in the patient's stored words, under this heading. A relative typing for the patient (`informant: proxy`, `_onvizit.respondent.kind` `relative`) gets the proxy form. C-MED's «Hasta için doktora sorularınız» was not approved.

| key | tr | en | ar | ru |
|---|---|---|---|---|
| summary.yourQuestions | Doktorunuza sorularınız | Your questions for the doctor | أسئلتكم للطبيب | Ваши вопросы врачу |
| summary.yourQuestionsProxy | Doktora sorularınız | Questions for the doctor | الأسئلة للطبيب | Вопросы врачу |

## Story brief templates: v1.0.1 report text (2026-12-26, owner sign-off)

Signed off by the owner 2026-12-26 (owner decision 225), via ON-SITE (#271), after C-MED's medical review: `from_appointment` "Approve",
`severity_verbal` "Approve, fix EN". `from_appointment` is used only for answers whose source is the appointment; its
`{value}` is the age and/or sex in the booth language joined by ", " (Arabic "، "): Turkish "61 yaş, erkek"; English,
Arabic and Russian say the age as below. `severity_verbal`'s `{value}` is the option's text in lower case; in English
the adjective below.

| key | tr | en | ar | ru |
|---|---|---|---|---|
| from_appointment | Randevu bilginize göre: {value}. | From your appointment: {value}. | حسب بيانات موعدكم: {value}. | По данным Вашей записи: {value}. |
| severity_verbal | Şikâyetinizin şiddetini sözle şöyle anlattınız: {value}. | In words, you described the severity as: {value}. | وصفتم شدة الشكوى بالكلمات: {value}. | Словами Вы описали силу жалобы так: {value}. |
| child from_appointment | Randevu bilgisine göre çocuğunuz: {value}. | From the appointment, your child: {value}. | حسب بيانات الموعد، طفلكم: {value}. | По данным записи, ребёнок: {value}. |
| child severity_verbal | Çocuğunuzun şikâyetinin şiddetini sözle şöyle anlattınız: {value}. | In words, you described the severity of your child's complaint as: {value}. | وصفتم شدة شكوى طفلكم بالكلمات: {value}. | Словами Вы описали силу жалобы ребёнка так: {value}. |
| age from the appointment (in `{value}`) | {n} yaş (pack unit) | age {n} | العمر {n} | возраст {n} |
| verbal severity in English (in `{value}`) | | mild / moderate / severe | | |

Staff voice (the doctor's note):

| key | tr | en |
|---|---|---|
| from_appointment | Randevu bilgisine göre: {value}. | From the appointment: {value}. |
| severity_verbal | Şikâyetinin şiddetini sözle şöyle anlatıyor: {value}. | In words, the patient describes the severity as: {value}. |
| child from_appointment | Randevu bilgisine göre çocuk: {value}. | From the appointment, the child: {value}. |
