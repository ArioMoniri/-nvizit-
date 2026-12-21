**Signed** by the clinical owner in the clinician role on 2026-12-21 (owner decision 120), word for word as below; recorded by Vivax Teknoloji on the owner's instruction. Switched on (`ONVIZIT_SEVERITY_READBACK`, default on). Words hash `40e76aa05b0e5b1fd251b3569dad0727c331448a8bae9145696555f7525d66b6`.

# Sign-off draft: severity read-back line (sim review r27 N12)

**Status: draft, not signed. Nothing below is shown or spoken yet.** The owner chose option (b) on 2026-12-21:
when the patient already told how much the complaint bothers them in words ("orta", "hafif", "çok"), the 0–10
severity question is not asked cold. One line confirms the told severity and asks for the number. The told
word is filled from the told `severity_verbal` value (option code `az`, `orta` or `cok`).

The file is `content/overlays/severity_readback_tr.yaml` (a draft overlay; no signed pack or phrase changed).
It is used only when both hold: the switch `ONVIZIT_SEVERITY_READBACK` is on (default off), and the file is
signed over exactly these words (`approved: true`, a `signoff` by role, and `approved_sha256` =
`onvizit_api.severity_readback.words_sha256`; the hash of the words below is
`40e76aa05b0e5b1fd251b3569dad0727c331448a8bae9145696555f7525d66b6`). Either way the told verbal severity stays a
told fact checked at the end, and the number answers `severity`. The line has no clip: it is spoken live by
the session's speaker rule (decision 103), and it counts as signed static speech once signed.

## The line (Turkish, to sign word for word)

Template (160 characters): `Şikâyetinizin sizi {derece} rahatsız ettiğini söylemiştiniz. 0 ile 10 arasında bir sayı söyler misiniz? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek.`

| Told value | `{derece}` | Line as said | Characters |
| --- | --- | --- | --- |
| `az` | az | Şikâyetinizin sizi az rahatsız ettiğini söylemiştiniz. 0 ile 10 arasında bir sayı söyler misiniz? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek. | 154 |
| `orta` | orta derecede | Şikâyetinizin sizi orta derecede rahatsız ettiğini söylemiştiniz. 0 ile 10 arasında bir sayı söyler misiniz? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek. | 165 |
| `cok` | çok | Şikâyetinizin sizi çok rahatsız ettiğini söylemiştiniz. 0 ile 10 arasında bir sayı söyler misiniz? 0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek. | 155 |

The second and third sentences are the signed severity question's own scale wording ("0 hiç rahatsız etmiyor,
10 ise olabilecek en kötü demek."), so the line fits a painless complaint too.

## Translations (drafted, to sign with the Turkish)

| Language | Line (`{derece}`: az / orta / çok) | Characters (az / orta / çok) |
| --- | --- | --- |
| en | You told us your complaint bothers you {a little / moderately / a lot}. Could you give it a number from 0 to 10? 0 means it does not bother you at all, 10 the worst it could be. | 154 / 156 / 151 |
| ar | ذكرتم أن شكواكم تزعجكم {قليلًا / بدرجة متوسطة / كثيرًا}. هل يمكنكم إعطاؤها رقمًا من 0 إلى 10؟ 0 تعني أنها لا تزعجكم أبدًا، و10 أسوأ ما يمكن. | 114 / 120 / 114 |
| ru | Вы сказали, что жалоба беспокоит Вас {немного / умеренно / сильно}. Не могли бы Вы оценить её числом от 0 до 10? 0 — совсем не беспокоит, 10 — хуже не бывает. | 136 / 137 / 135 |

Total for the three Turkish lines: 474 characters (live speech; no clip is rendered).

## Safety

No rule reads the line. It changes only how the 0–10 question is asked. No answer is assumed: the told verbal
severity is still checked at the end, and the 0–10 value is only what the patient answers. Tests:
`services/api/tests/test_severity_readback.py` and `test_open_follow_prompts.py::test_a_told_verbal_severity_is_read_back_with_the_number_question_sim_r27_n12`.
