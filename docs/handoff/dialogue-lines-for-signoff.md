# Dialogue lines for sign-off (owner decisions 98, 99; branch claude/dialogue)

Owner pre-approved the wording (decision 99). Not yet recorded as signed: auto mode blocked writing a sign-off
record on the owner's behalf, so the lines ship as app copy marked "sign-off record pending" in
apps/patient-web/src/i18n/{tr,en,ar,ru}.ts (`dialogue`) and onvizit_protocols.dialogue.LINES_TR (Turkish).
They are spoken by on-demand TTS (no clips rendered, no lip-sync). Translations drafted by an AI.

| id | Turkish text | where used | chars |
| --- | --- | --- | --- |
| `side_reply_1` | Çok yerinde bir soru; bunu doktorunuz size en doğru şekilde anlatacak, ben notunu aldım. | side question (doctor/medicine topic), 1st variant | 88 |
| `side_reply_2` | Bu sorunuzun en doğru cevabını doktorunuz verecek; ben not ettim. | side question, 2nd variant | 65 |
| `side_reply_3` | Sorunuzu anlıyorum, doktorunuz bunu sizinle konuşacak; ben not ettim. | side question, 3rd variant | 69 |
| `side_reply_wait` | Sıranızla ilgili bilgiyi görevli arkadaşlarımız verecek; ben sorunuzu not aldım. | side question about the queue or when the doctor sees them | 80 |
| `side_return` | Şimdi sorumuza dönelim. | after a side reply or the off-topic redirect, before the same question again | 23 |
| `off_topic_redirect` | Sizi dinlemek güzel; şimdi sağlığınızla ilgili sorularımıza dönelim. | an off-topic reply ("Fenerbahçe maçı"), before the same question again | 68 |
| `restate_ack` | Evet, bunu not aldım; şimdi biraz daha ayrıntı soruyorum. | the complaint said again with no answer ("karnım ağrıyor dedim zaten"), before the same question | 57 |
| `why_safety` | Bu soruyu, gözden kaçmaması gereken önemli bir durumu atlamamak için soruyoruz. | "why are you asking?" on a warning-sign question or red flag with no signed reason of its own | 79 |
| `why_details` | Şikâyetinizin ayrıntıları, doktorunuzun durumunuzu daha iyi anlamasına yardım eder. | "why are you asking?" on a complaint, pain or details question | 83 |
| `why_history` | Geçmiş sağlık bilgileriniz, doktorunuzun size doğru ve güvenli bakabilmesi için önemlidir. | "why are you asking?" on a history question (past illnesses, operations, family) | 90 |
| `why_medicines` | Kullandığınız ilaçları bilmek, doktorunuzun size güvenle bakabilmesi için önemlidir. | "why are you asking?" on a medicines or allergies question | 84 |

Model lane (pod only): `dialogue.side_reply.*` lets the model vary side_reply_1..3 / side_reply_wait within
the same intent; every variation passes onvizit_protocols.dialogue.check_side_reply (no answer, no medicine,
no waiting time, no reassurance, no advice, ≤110 chars, one sentence, must name the doctor or staff), else the
signed line is said.
