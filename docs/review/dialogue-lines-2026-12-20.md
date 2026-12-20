# Dialogue lines: clinical sign-off (2026-12-20)

Owner decisions 98, 99, 103, 104 and 105. Signed by the clinician role (owner decision 105: "Sign all 11", and
the confirm line for a denial that contradicts the patient's own earlier yes) and owner decision 106 (the closing
question). No person is named.

Where: `content/phrases/ui_phrases_{tr,en,ar,ru}.yaml` (the record; `content/phrases/SIGNOFF.md`),
`onvizit_protocols.dialogue.LINES_TR` and `apps/patient-web/src/i18n` (`dialogue`), which say the same words.
Speaker: Vela, the off-screen voice (decisions 103, 104), never Vida; voice only, no video. The pod's model may
vary the side lines only within their intent, through `onvizit_protocols.dialogue.check_side_reply`.

| id | Turkish | English | where used | chars |
| --- | --- | --- | --- | --- |
| `side_reply_1` | Çok yerinde bir soru; bunu doktorunuz size en doğru şekilde anlatacak, ben notunu aldım. | That is a good question; your doctor will explain it to you best, and I have noted it. | side question (doctor/medicine topic), 1st variant | 88 |
| `side_reply_2` | Bu sorunuzun en doğru cevabını doktorunuz verecek; ben not ettim. | Your doctor will give you the best answer to this question; I have noted it. | side question, 2nd variant | 65 |
| `side_reply_3` | Sorunuzu anlıyorum, doktorunuz bunu sizinle konuşacak; ben not ettim. | I understand your question; your doctor will talk it through with you, and I have noted it. | side question, 3rd variant | 69 |
| `side_reply_wait` | Sıranızla ilgili bilgiyi görevli arkadaşlarımız verecek; ben sorunuzu not aldım. | Our staff will tell you about your turn; I have noted your question. | side question about the queue or when the doctor sees them | 80 |
| `side_return` | Şimdi sorumuza dönelim. | Now let us go back to our question. | after a side reply or the off-topic redirect, before the same question again | 23 |
| `off_topic_redirect` | Sizi dinlemek güzel; şimdi sağlığınızla ilgili sorularımıza dönelim. | It is nice to listen to you; now let us go back to the questions about your health. | an off-topic reply ("Fenerbahçe maçı"), before the same question again | 68 |
| `restate_ack` | Evet, bunu not aldım; şimdi biraz daha ayrıntı soruyorum. | Yes, I have noted that; now I am asking for a little more detail. | the complaint said again with no answer ("karnım ağrıyor dedim zaten"), before the same question | 57 |
| `why_safety` | Bu soruyu, gözden kaçmaması gereken önemli bir durumu atlamamak için soruyoruz. | We ask this so that we do not miss anything important. | "why are you asking?" on a warning-sign question or red flag with no signed reason of its own | 79 |
| `why_details` | Şikâyetinizin ayrıntıları, doktorunuzun durumunuzu daha iyi anlamasına yardım eder. | The details of your complaint help your doctor understand your situation better. | "why are you asking?" on a complaint, pain or details question | 83 |
| `why_history` | Geçmiş sağlık bilgileriniz, doktorunuzun size doğru ve güvenli bakabilmesi için önemlidir. | Your past health information helps your doctor care for you correctly and safely. | "why are you asking?" on a history question (past illnesses, operations, family) | 90 |
| `why_medicines` | Kullandığınız ilaçları bilmek, doktorunuzun size güvenle bakabilmesi için önemlidir. | Knowing the medicines you use helps your doctor care for you safely. | "why are you asking?" on a medicines or allergies question | 84 |
| `premise_confirm` | Daha önce {label} olduğunu söylemiştiniz; şu an {label} yok mu? | Earlier you said you had {label}; is there no {label} now? | Vela, once, when a denial contradicts the patient's own earlier yes ({label}: the item's signed label, first letter in lower case) | 63 |
| `premise_confirm_headache` | Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu? | Earlier you said you had a headache; is there no pain now? | the same check for the headache (owner's wording) | 64 |
| `closing_question` | Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım. | Is there a question you would like to ask your doctor? If so, tell me and I will note it. | pod only, before the story read-back; signed by owner decision 106 | 76 |
